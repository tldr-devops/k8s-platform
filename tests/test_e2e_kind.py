import json
import os
import pathlib
import subprocess
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tests/e2e-kind.sh"
VALID_FORMAT_ONLY = "registry.example.invalid/team/http@sha256:" + ("a" * 64)
RUNTIME_DIGEST = "sha256:" + ("b" * 64)
RUNTIME_CHECK = ROOT / "tests/check-runtime-image-id.py"


class E2EKindPreflight(unittest.TestCase):
    def test_manual_github_fallback_is_narrow_and_uses_existing_harness(self):
        workflow = yaml.load((ROOT / ".github/workflows/http-smoke.yaml").read_text(), Loader=yaml.BaseLoader)
        self.assertIn("workflow_dispatch", workflow["on"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        inputs = workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertTrue(inputs["image"]["required"])
        self.assertNotIn("provider", inputs)
        job = workflow["jobs"]["http-smoke"]
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        self.assertEqual(job["permissions"], {"contents": "read"})
        steps = job["steps"]
        checkout = next(step for step in steps if "actions/checkout@" in step.get("uses", ""))
        self.assertEqual(checkout["with"]["persist-credentials"], "false")
        run = next(step for step in steps if step.get("name") == "Run existing isolated HTTP harness")
        self.assertEqual(run["env"]["HTTP_TEST_IMAGE"], "${{ inputs.image }}")
        self.assertEqual(run["env"]["KIND_EXPERIMENTAL_PROVIDER"], "podman")
        self.assertEqual(run["run"], "make test-e2e")
        self.assertFalse(any("publish" in str(step).lower() for step in steps))

    def run_harness(self, image, provider="auto"):
        env = os.environ.copy()
        env["HTTP_TEST_IMAGE"] = image
        env["KIND_EXPERIMENTAL_PROVIDER"] = provider
        return subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def check_runtime_image_id(self, image_id, expected):
        return subprocess.run(
            ["python3", str(RUNTIME_CHECK), image_id, expected],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def test_requires_caller_image_before_any_cluster_preflight(self):
        result = self.run_harness("")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Set HTTP_TEST_IMAGE", result.stderr)
        self.assertNotIn("creating disposable kind cluster", result.stdout)

    def test_rejects_mutable_tag_or_malformed_digest(self):
        for image in (
            "registry.example.invalid/team/http:latest",
            "registry.example.invalid/team/http@sha256:abc",
            "registry.example.invalid/team/http@sha256:" + ("A" * 64),
        ):
            with self.subTest(image=image):
                result = self.run_harness(image)
                self.assertEqual(result.returncode, 2)
                self.assertIn("64 lowercase hex", result.stderr)
                self.assertNotIn("creating disposable kind cluster", result.stdout)

    def test_valid_digest_shape_rejects_non_podman_provider(self):
        result = self.run_harness(VALID_FORMAT_ONLY, provider="docker")
        self.assertEqual(result.returncode, 2)
        self.assertIn("supports only Podman", result.stderr)
        self.assertNotIn("creating disposable kind cluster", result.stdout)

    def run_with_mocked_runtime(self, rootless, cgroup_version="v2", remote=False, caller_uid="1000", arguments=()):
        with tempfile.TemporaryDirectory() as temporary:
            podman_log = pathlib.Path(temporary) / "podman-calls.log"
            kind_log = pathlib.Path(temporary) / "kind-calls.log"
            runtime_info = json.dumps(
                {
                    "host": {
                        "security": {"rootless": rootless},
                        "cgroupVersion": cgroup_version,
                        "serviceIsRemote": remote,
                    }
                }
            )
            env = os.environ.copy()
            env.update({
                "HTTP_TEST_IMAGE": VALID_FORMAT_ONLY,
                "KIND_EXPERIMENTAL_PROVIDER": "podman",
                "MOCK_PODMAN_INFO": runtime_info,
                "MOCK_CALLER_UID": caller_uid,
                "PODMAN_CALL_LOG": str(podman_log),
                "KIND_CALL_LOG": str(kind_log),
                "BASH_FUNC_podman%%": """() {
  printf '%s\\n' "$*" >> "$PODMAN_CALL_LOG"
  if [[ "$1" == info && "$2" == --format && "$3" == json ]]; then
    printf '%s\\n' "$MOCK_PODMAN_INFO"
    return 0
  fi
  return 90
}""",
                "BASH_FUNC_kind%%": """() {
  printf '%s\\n' "$*" >> "$KIND_CALL_LOG"
  case "$1" in
    version) printf 'kind v0.33.0\\n' ;;
    get) return 0 ;;
    create) return 99 ;;
    *) return 90 ;;
  esac
}""",
                "BASH_FUNC_helm%%": """() {
  if [[ "$1" == version ]]; then printf 'v3.22.1\\n'; else return 90; fi
}""",
                "BASH_FUNC_kubectl%%": """() {
  if [[ "$1" == version ]]; then
    printf '{"clientVersion":{"gitVersion":"v1.35.10"}}\\n'
  else
    return 90
  fi
}""",
                "BASH_FUNC_id%%": """() {
  if [[ "$1" == -u ]]; then printf '%s\\n' "$MOCK_CALLER_UID"; else return 90; fi
}""",
            })
            result = subprocess.run(
                ["bash", str(SCRIPT), *arguments],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            podman_calls = podman_log.read_text().splitlines() if podman_log.exists() else []
            kind_calls = kind_log.read_text().splitlines() if kind_log.exists() else []
            return result, podman_calls, kind_calls

    def test_rootful_podman_is_rejected_before_any_kind_command(self):
        result, podman_calls, kind_calls = self.run_with_mocked_runtime(False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("must report security.rootless=true", result.stderr)
        self.assertEqual(podman_calls, ["info --format json"])
        self.assertEqual(kind_calls, [])
        self.assertNotIn("creating disposable kind cluster", result.stdout)

    def test_rootless_podman_requires_cgroup_v2_before_kind_commands(self):
        result, _, kind_calls = self.run_with_mocked_runtime(True, cgroup_version="v1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cgroupVersion=v2", result.stderr)
        self.assertEqual(kind_calls, [])

    def test_rootless_podman_requires_local_service_and_nonroot_caller(self):
        for kwargs in ({"remote": True}, {"remote": None}, {"caller_uid": "0"}, {"caller_uid": "000"}):
            with self.subTest(kwargs=kwargs):
                result, _, kind_calls = self.run_with_mocked_runtime(True, **kwargs)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(kind_calls, [])

    def test_verified_rootless_podman_reaches_only_mocked_kind_creation(self):
        result, podman_calls, kind_calls = self.run_with_mocked_runtime(True)
        self.assertIn("verified non-root caller and local rootless Podman with cgroup v2", result.stdout)
        self.assertEqual(podman_calls, ["info --format json"])
        self.assertTrue(any(call.startswith("create cluster ") for call in kind_calls))
        self.assertEqual(result.returncode, 99)  # The kind mock intentionally refuses to create a cluster.

    def test_preflight_only_never_lists_or_creates_a_cluster(self):
        result, podman_calls, kind_calls = self.run_with_mocked_runtime(True, arguments=("--preflight-only",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no cluster was contacted", result.stdout)
        self.assertEqual(podman_calls, ["info --format json"])
        self.assertEqual(kind_calls, ["version"])

    def test_existing_cluster_mode_requires_run_owned_target_before_cluster_access(self):
        result, _, kind_calls = self.run_with_mocked_runtime(True, arguments=("--existing-run-owned-cluster",))
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires the run-owned kubeconfig", result.stderr)
        self.assertEqual(kind_calls, ["version"])

    def test_runtime_image_id_mismatch_fails_offline(self):
        result = self.check_runtime_image_id("containerd://registry.example.invalid/team/http@" + RUNTIME_DIGEST, "sha256:" + ("c" * 64))
        self.assertEqual(result.returncode, 1)
        self.assertIn("differs", result.stderr)

    def test_runtime_image_id_matches_only_explicit_expected_digest(self):
        result = self.check_runtime_image_id("containerd://registry.example.invalid/team/http@" + RUNTIME_DIGEST, RUNTIME_DIGEST)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
