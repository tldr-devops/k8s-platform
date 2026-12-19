import importlib.util
import json
import pathlib
import shutil
import tempfile
import unittest
from types import SimpleNamespace

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("kind_api_compatibility", ROOT / "scripts/run-kind-api-compatibility.py")
kind_api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kind_api)


RELEASES = [
    {"minor": "1.38", "version": "1.38.0"},
    {"minor": "1.37", "version": "1.37.4"},
    {"minor": "1.36", "version": "1.36.8"},
    {"minor": "1.35", "version": "1.35.12"},
]


class KindAPICompatibility(unittest.TestCase):
    def test_selects_exact_or_newest_available_same_minor_only(self):
        pins = kind_api.load_image_pins()
        selected = [kind_api.resolve_image(release, pins) for release in RELEASES]
        self.assertIsNone(selected[0])
        self.assertEqual([pin["version"] for pin in selected[1:]], ["1.37.0", "1.36.4", "1.35.8"])
        self.assertEqual(
            selected[1]["image"],
            "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5",
        )
        self.assertEqual(
            selected[2]["image"],
            "kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed",
        )
        self.assertEqual(
            selected[3]["image"],
            "kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0",
        )

    def test_missing_image_is_explicit_not_run_and_has_no_actual_version(self):
        rows = kind_api.build_plan(RELEASES, kind_api.load_image_pins())
        latest = rows[0]
        self.assertEqual(latest["status"], "NOT RUN")
        self.assertEqual(latest["reason"], "no_verified_same_minor_image")
        self.assertIsNone(latest["image"])
        self.assertIsNone(latest["actual_api_version"])
        self.assertTrue(all(row["status"] == "PENDING" for row in rows[1:]))
        self.assertEqual(kind_api.load_kubectl_version(), "1.36.0")

    def test_never_uses_another_minor_or_a_newer_patch_as_fallback(self):
        pins = kind_api.load_image_pins()
        image_136_only = [pin for pin in pins if pin["minor"] == "1.36"]
        self.assertIsNone(kind_api.resolve_image({"minor": "1.37", "version": "1.37.4"}, image_136_only))
        image_newer = [{"minor": "1.38", "version": "1.38.1", "image": "unused"}]
        self.assertIsNone(kind_api.resolve_image({"minor": "1.38", "version": "1.38.0"}, image_newer))

    def test_out_of_skew_kubectl_client_marks_matching_image_not_run(self):
        rows = kind_api.build_plan(
            [{"minor": "1.38", "version": "1.38.0"}],
            [{"minor": "1.38", "version": "1.38.0", "image": "kindest/node:v1.38.0@sha256:" + "a" * 64}],
            kubectl_version="1.36.0",
        )
        self.assertEqual(rows[0]["status"], "NOT RUN")
        self.assertEqual(rows[0]["reason"], "kubectl_client_out_of_skew")
        self.assertEqual(rows[0]["image_version"], "1.38.0")

    def test_rejects_mutable_or_mismatched_new_image_pin(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            (root / "ci").mkdir()
            shutil.copyfile(ROOT / "ci/matrix.json", root / "ci/matrix.json")
            document = json.loads((ROOT / "ci/kind-compatibility-images.json").read_text())
            document["include"][0]["image"] = "kindest/node:v1.37.0"
            (root / "ci/kind-compatibility-images.json").write_text(json.dumps(document))
            with self.assertRaisesRegex(ValueError, "digest-pinned"):
                kind_api.load_image_pins(root)

    def test_child_environment_drops_ambient_cluster_and_docker_targets(self):
        runner_temp = pathlib.Path("/tmp/runner")
        child = kind_api._child_environment(
            {
                "PATH": "/tools/bin", "HOME": "/tmp/home", "KUBECONFIG": "/unsafe/kubeconfig",
                "DOCKER_HOST": "tcp://unexpected.invalid", "DOCKER_CONTEXT": "other-runtime",
            },
            runner_temp,
            pathlib.Path("/tmp/runner/docker-config"),
            pathlib.Path("/tmp/runner/session"),
        )
        self.assertNotIn("KUBECONFIG", child)
        self.assertNotIn("DOCKER_HOST", child)
        self.assertNotIn("DOCKER_CONTEXT", child)
        self.assertEqual(child["DOCKER_CONFIG"], "/tmp/runner/docker-config")
        self.assertEqual(child["HOME"], "/tmp/runner/session/home")
        self.assertEqual(child["HELM_CONFIG_HOME"], "/tmp/runner/session/helm-config")

    def test_partial_status_is_not_reported_as_complete(self):
        rows = kind_api.build_plan(RELEASES, kind_api.load_image_pins())
        rows[0]["status"] = "NOT RUN"
        rows[1]["status"] = "PARTIAL"
        rows[2]["status"] = "PASS"
        rows[3]["status"] = "PASS"
        report = kind_api._report(rows, "1.36.0")
        self.assertEqual(report["overall_status"], "partial")
        self.assertEqual(report["counts"], {"pass": 2, "partial": 1, "not_run": 1, "fail": 0, "pending": 0})

    def test_all_missing_images_produce_report_without_invoking_kind(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            calls = []

            def unexpected_command(*args, **kwargs):
                calls.append(args)
                raise AssertionError("NOT RUN must not invoke a runtime command")

            report_path = root / "kind-api-report.json"
            result = kind_api.run_matrix(
                [{"minor": "1.39", "version": "1.39.0"}],
                kind_api.load_image_pins(),
                report_path=report_path,
                render_root=root / "render",
                source={"RUNNER_TEMP": str(root)},
                runner=unexpected_command,
            )
            report = json.loads(report_path.read_text())
            smoke_report = json.loads((root / "kind-http-smoke-report.json").read_text())
        self.assertEqual(result, 1)
        self.assertEqual(calls, [])
        self.assertEqual(report["results"][0]["status"], "NOT RUN")
        self.assertIsNone(report["results"][0]["actual_api_version"])
        self.assertEqual(smoke_report["overall_status"], "not-run")
        self.assertEqual(smoke_report["results"][0]["status"], "NOT RUN")

    def test_api_run_uses_verified_cluster_and_reports_actual_partial_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            runner_temp = root / "runner"
            runner_temp.mkdir()
            render_root = runner_temp / "render"
            render_root.mkdir()
            private_home = runner_temp / "private"
            private_home.mkdir()
            docker_config = private_home / "docker"
            docker_config.mkdir()
            state = {"clusters": set(), "commands": [], "calls": [], "verifications": []}
            source = {
                "GITHUB_ACTIONS": "true", "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
                "RUNNER_TEMP": str(runner_temp), "PATH": "/tools/bin", "HOME": "/unsafe/home",
            }
            verification_count = []
            names = {"target_id": "123-1-1-37", "kind_cluster": "platform-ci-123-1-1-37"}

            def fake_run(command, **kwargs):
                state["commands"].append(command)
                state["calls"].append((command, kwargs["env"]))
                stdout = ""
                if command[:3] == ["kind", "get", "clusters"]:
                    stdout = "\n".join(sorted(state["clusters"]))
                elif command[:3] == ["kind", "create", "cluster"]:
                    state["clusters"].add(names["kind_cluster"])
                    kubeconfig = pathlib.Path(command[command.index("--kubeconfig") + 1])
                    kubeconfig.write_text("ephemeral test config")
                    kubeconfig.chmod(0o600)
                elif command[:3] == ["kind", "delete", "cluster"]:
                    state["clusters"].discard(names["kind_cluster"])
                elif command[:2] == ["bash", "tests/envtest/run.sh"]:
                    stdout = "[envtest] result=partial actual_api_version=v1.37.0 strict_dry_runs=12 rejected=0 unvalidated_objects=2 unvalidated_kinds=1\n"
                elif command[:2] == ["bash", "tests/e2e-kind.sh"]:
                    self.assertEqual(kwargs["env"]["HTTP_TEST_IMAGE"], "registry.example.invalid/team/app@sha256:" + "c" * 64)
                    self.assertEqual(kwargs["env"]["KIND_EXPERIMENTAL_PROVIDER"], "podman")
                    stdout = "HTTP GET / -> 200\n"
                return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

            def verifier(**kwargs):
                state["verifications"].append(kwargs)
                self.assertEqual(kwargs["environ"].get("KIND_EXPERIMENTAL_PROVIDER"), "podman")
                marker = pathlib.Path(kwargs["owner_marker"])
                self.assertEqual(marker.exists(), len(state["verifications"]) == 2)

            row = kind_api.build_plan(
                [{"minor": "1.37", "version": "1.37.4"}],
                kind_api.load_image_pins(),
            )[0]
            helper = {"identifiers": lambda run_id, matrix_id: names}
            kind_api.run_one(
                row, runner_temp=runner_temp, render_root=render_root,
                docker_config=docker_config, private_home=private_home,
                source=source, helper=helper,
                smoke_image="registry.example.invalid/team/app@sha256:" + "c" * 64,
                smoke_ready=True, kubectl_asset=private_home / "assets/envtest/kubectl",
                kubectl_version="1.36.0", runner=fake_run, verifier=verifier,
            )

        self.assertEqual(row["status"], "PARTIAL")
        self.assertEqual(row["actual_api_version"], "v1.37.0")
        self.assertEqual(row["cleanup"], "deleted-and-verified")
        self.assertEqual(row["http_smoke"]["status"], "PASS")
        self.assertEqual(row["http_smoke"]["http_status"], 200)
        self.assertEqual(row["http_smoke"]["runtime_digest_comparison"], "not_performed")
        self.assertEqual(len(state["verifications"]), 2)
        self.assertEqual(state["clusters"], set())
        kind_calls = [(command, env) for command, env in state["calls"] if command and command[0] == "kind"]
        self.assertTrue(kind_calls)
        self.assertTrue(all(env.get("KIND_EXPERIMENTAL_PROVIDER") == "podman" for _, env in kind_calls))
        create = next(command for command in state["commands"] if command[:3] == ["kind", "create", "cluster"])
        self.assertIn("--kubeconfig", create)
        api_run = next(command for command in state["commands"] if command[:2] == ["bash", "tests/envtest/run.sh"])
        smoke_run = next(command for command in state["commands"] if command[:2] == ["bash", "tests/e2e-kind.sh"])
        self.assertLess(state["commands"].index(api_run), state["commands"].index(smoke_run))
        self.assertIn("--server-kubeconfig", api_run)
        self.assertIn("--server-context", api_run)
        self.assertIn("--expected-server-version", api_run)
        self.assertIn("--server-kubectl", api_run)

    def test_rootless_preflight_failure_skips_only_http_and_keeps_api_lane(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            runner_temp = root / "runner"
            runner_temp.mkdir()
            state = {"clusters": set(), "commands": []}
            source = {
                "GITHUB_ACTIONS": "true", "GITHUB_RUN_ID": "321", "GITHUB_RUN_ATTEMPT": "2",
                "GITHUB_EVENT_NAME": "workflow_dispatch", "HTTP_TEST_IMAGE": "registry.invalid/team/app@sha256:" + "d" * 64,
                "RUNNER_TEMP": str(runner_temp), "PATH": "/tools/bin", "HOME": "/unsafe/home",
            }
            verification_count = []

            def fake_run(command, **kwargs):
                state["commands"].append((command, kwargs["env"]))
                stdout = ""
                returncode = 0
                if command[:3] == ["bash", "tests/e2e-kind.sh", "--preflight-only"]:
                    returncode = 2
                elif command[:3] == ["kind", "get", "clusters"]:
                    stdout = "\n".join(sorted(state["clusters"]))
                elif command[:3] == ["kind", "create", "cluster"]:
                    cluster = command[command.index("--name") + 1]
                    state["clusters"].add(cluster)
                    kubeconfig = pathlib.Path(command[command.index("--kubeconfig") + 1])
                    kubeconfig.write_text("ephemeral test config")
                    kubeconfig.chmod(0o600)
                elif command[:2] == ["bash", "tests/envtest/run.sh"]:
                    stdout = "[envtest] result=complete actual_api_version=v1.37.0 strict_dry_runs=12 rejected=0 unvalidated_objects=0 unvalidated_kinds=0\n"
                elif command[:3] == ["kind", "delete", "cluster"]:
                    state["clusters"].discard(command[command.index("--name") + 1])
                stderr = "rootless Podman unavailable" if returncode else ""
                return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

            def verifier(**kwargs):
                verification_count.append(kwargs)
                marker = pathlib.Path(kwargs["owner_marker"])
                if len(verification_count) == 1:
                    self.assertFalse(marker.exists())
                else:
                    self.assertEqual(marker.read_text().splitlines()[-1], "owned")

            report_path = runner_temp / "kind-api-report.json"
            smoke_path = runner_temp / "kind-http-smoke-report.json"
            result = kind_api.run_matrix(
                [{"minor": "1.37", "version": "1.37.4"}],
                kind_api.load_image_pins(), report_path=report_path,
                render_root=runner_temp / "render", smoke_report_path=smoke_path,
                source=source, runner=fake_run, verifier=verifier,
            )
            api_report = json.loads(report_path.read_text())
            smoke_report = json.loads(smoke_path.read_text())

        self.assertEqual(result, 1)
        self.assertEqual(api_report["results"][0]["status"], "PASS")
        self.assertEqual(smoke_report["results"][0]["status"], "NOT RUN")
        self.assertEqual(smoke_report["results"][0]["reason"], "rootless_provider_preflight_failed")
        self.assertFalse(any(command[:3] == ["bash", "tests/e2e-kind.sh", "--existing-run-owned-cluster"] for command, _ in state["commands"]))
        self.assertEqual(len(verification_count), 2)
        create_env = next(env for command, env in state["commands"] if command[:3] == ["kind", "create", "cluster"])
        self.assertNotIn("KIND_EXPERIMENTAL_PROVIDER", create_env)
        self.assertEqual(state["clusters"], set())

    def test_api_lane_is_separate_scheduled_and_manual(self):
        workflow = yaml.load((ROOT / ".github/workflows/kubernetes-rolling-api.yaml").read_text(), Loader=yaml.BaseLoader)
        self.assertIn("workflow_dispatch", workflow["on"])
        self.assertIn("schedule", workflow["on"])
        inputs = workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["http_image"]["required"], "false")
        self.assertEqual(workflow["jobs"]["rolling-kind-api"]["timeout-minutes"], "359")
        steps = workflow["jobs"]["rolling-kind-api"]["steps"]
        run = next(step for step in steps if step.get("name") == "Run rolling real-API compatibility lane")
        self.assertIn("scripts/run-kind-api-compatibility.py", run["run"])
        self.assertEqual(run["env"]["HTTP_TEST_IMAGE"], "${{ inputs.http_image }}")
        artifact_names = {step.get("with", {}).get("name") for step in steps}
        self.assertIn("rolling-kind-http-smoke-report", artifact_names)
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        fixed_matrix = json.loads((ROOT / "ci/matrix.json").read_text())
        self.assertEqual([entry["kubernetes"] for entry in fixed_matrix["include"]], ["1.34", "1.35", "1.36"])

    def test_http_image_is_manual_only_and_digest_shaped(self):
        image = "registry.example.invalid/team/app@sha256:" + "a" * 64
        self.assertEqual(kind_api.classify_smoke_request("", "schedule"), (None, "no_caller_approved_image", False))
        self.assertEqual(kind_api.classify_smoke_request("", "workflow_dispatch"), (None, "no_caller_approved_image", False))
        self.assertEqual(kind_api.classify_smoke_request(image, "workflow_dispatch"), (image, "manual_digest_supplied", True))
        self.assertEqual(kind_api.classify_smoke_request(image, "schedule"), (None, "manual_dispatch_required", True))
        self.assertEqual(kind_api.classify_smoke_request("registry/app:latest", "workflow_dispatch"), (None, "invalid_caller_approved_digest", True))

    def test_serial_timeout_budget_covers_four_targets_and_smoke_cleanup(self):
        self.assertEqual(kind_api.PER_TARGET_BUDGET_SECONDS, 4720)
        self.assertTrue(kind_api.workflow_budget_fits())
        total_budget = (
            kind_api.MAX_TARGETS * kind_api.PER_TARGET_BUDGET_SECONDS
            + kind_api.SETUP_BUDGET_SECONDS + kind_api.REPORT_BUDGET_SECONDS
        )
        self.assertLessEqual(total_budget, kind_api.WORKFLOW_TIMEOUT_MINUTES * 60)


if __name__ == "__main__":
    unittest.main()
