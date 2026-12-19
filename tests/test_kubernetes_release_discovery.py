import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("release_discovery", ROOT / "scripts/discover-kubernetes-releases.py")
release_discovery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_discovery)
RUNNER_SPEC = importlib.util.spec_from_file_location("compatibility_runner", ROOT / "scripts/run-kubernetes-compatibility.py")
compatibility_runner = importlib.util.module_from_spec(RUNNER_SPEC)
RUNNER_SPEC.loader.exec_module(compatibility_runner)


class KubernetesReleaseDiscovery(unittest.TestCase):
    def test_selects_four_latest_stable_minor_patch_versions(self):
        html = (ROOT / "tests/fixtures/kubernetes-releases.html").read_text()
        self.assertEqual(release_discovery.parse_releases(html), [
            {"minor": "1.38", "version": "1.38.0"},
            {"minor": "1.37", "version": "1.37.4"},
            {"minor": "1.36", "version": "1.36.8"},
            {"minor": "1.35", "version": "1.35.12"},
        ])

    def test_fails_if_upstream_page_does_not_expose_four_stable_lines(self):
        with self.assertRaisesRegex(ValueError, "fewer than 4"):
            release_discovery.parse_releases("<h3>1.38</h3><p>Latest Release:</p><p>1.38.0</p>")

    def test_compatibility_runner_attempts_every_release_then_reports_failures(self):
        releases = [
            {"minor": f"1.{minor}", "version": f"1.{minor}.{patch}"}
            for minor, patch in ((38, 0), (37, 4), (36, 8), (35, 12))
        ]
        calls = []

        def fake_run(command, check):
            calls.append(command)
            class Result:
                returncode = 1 if "1.37.4" in command else 0
            return Result()

        self.assertEqual(compatibility_runner.run_releases(releases, "/tmp/out", fake_run), 1)
        self.assertEqual(len(calls), 4)
        self.assertEqual(
            calls,
            [[compatibility_runner.sys.executable, "tests/render.py", "--minor", version,
              "--output-root", "/tmp/out"]
             for version in ("1.38.0", "1.37.4", "1.36.8", "1.35.12")],
        )

    def test_release_payload_requires_four_well_formed_exact_versions(self):
        payload = '{"include":[{"minor":"1.38","version":"1.38.0"}]}'
        with self.assertRaisesRegex(ValueError, "exactly four"):
            compatibility_runner.validate_releases(payload)

    def test_release_payload_rejects_duplicate_or_misordered_minors(self):
        duplicate = '{"include":[' \
            '{"minor":"1.38","version":"1.38.0"},' \
            '{"minor":"1.37","version":"1.37.4"},' \
            '{"minor":"1.37","version":"1.37.3"},' \
            '{"minor":"1.35","version":"1.35.12"}]}'
        with self.assertRaisesRegex(ValueError, "unique and newest-minor-first"):
            compatibility_runner.validate_releases(duplicate)
        misordered = '{"include":[' \
            '{"minor":"1.37","version":"1.37.4"},' \
            '{"minor":"1.38","version":"1.38.0"},' \
            '{"minor":"1.36","version":"1.36.8"},' \
            '{"minor":"1.35","version":"1.35.12"}]}'
        with self.assertRaisesRegex(ValueError, "unique and newest-minor-first"):
            compatibility_runner.validate_releases(misordered)


if __name__ == "__main__":
    unittest.main()
