import importlib.util
import copy
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ci_scope", ROOT / "scripts/ci-scope.py")
ci_scope = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci_scope)
CHART_TEST_SPEC = importlib.util.spec_from_file_location("ci_chart_tests", ROOT / "scripts/ci-chart-tests.py")
ci_chart_tests = importlib.util.module_from_spec(CHART_TEST_SPEC)
CHART_TEST_SPEC.loader.exec_module(ci_chart_tests)


class ChangedChartScope(unittest.TestCase):
    def test_broker_workflow_matrix_uses_validated_scope_membership(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yaml").read_text())
        matrix = workflow["jobs"]["brokers"]["strategy"]["matrix"]
        self.assertEqual(matrix, "${{ fromJSON(needs.scope.outputs.broker_matrix) }}")
        self.assertNotIn("include", matrix)

    def test_docs_only_scope_is_empty_noop(self):
        roots = ci_scope.root_index()
        self.assertEqual(ci_scope.matching_roots(["docs/operations.md", "README.md"], roots), set())
        self.assertFalse(ci_scope.infrastructure_changed(["docs/operations.md", "README.md"]))

    def test_infrastructure_only_scope_does_not_promote_all_chart_suites(self):
        self.assertTrue(ci_scope.infrastructure_changed([".github/workflows/ci.yaml"]))
        runtime = ci_scope._runtime_for([], full=False)
        self.assertFalse(any(value for key, value in runtime.items() if key != "brokers"))
        self.assertEqual(runtime["brokers"], [])

    def test_each_platform_apps_line_is_an_independent_root(self):
        roots = {
            "charts/compositions/platform-apps/0/1": {
                "name": "platform-apps", "line": "0/1", "path": "charts/compositions/platform-apps/0/1",
            },
            "charts/compositions/platform-apps/0/2": {
                "name": "platform-apps", "line": "0/2", "path": "charts/compositions/platform-apps/0/2",
            },
        }
        self.assertEqual(
            ci_scope.matching_roots(["charts/compositions/platform-apps/0/2/values.yaml"], roots),
            {"charts/compositions/platform-apps/0/2"},
        )

    def test_security_chart_includes_broker_runtime_dependents(self):
        runtime = ci_scope._runtime_for(
            [{"name": "security", "line": "", "path": "charts/capabilities/security/v0"}],
            full=False,
        )
        self.assertEqual(runtime["brokers"], ["kafka", "rabbitmq"])

    def test_file_dependencies_expand_transitively_to_all_parents(self):
        roots = ci_scope.root_index()
        parents = ci_scope.dependency_parents(roots)
        helper = "charts/libraries/helpers/v0"
        affected = ci_scope.expand_dependents({helper}, parents)
        self.assertTrue(
            {
                "helpers", "cloudflared", "kafka", "networking", "postgresql", "rabbitmq", "tenants",
            } <= {roots[path]["name"] for path in affected}
        )
        self.assertEqual(
            ci_scope.expand_dependents({"library"}, {
                "library": {"intermediate"}, "intermediate": {"composition"},
            }),
            {"library", "intermediate", "composition"},
        )

    def test_targeted_chart_build_orders_local_dependency_before_parent(self):
        roots = ci_scope.root_index()
        target = next(item for item in roots.values() if item["name"] == "postgresql")
        ordered = [path.relative_to(ROOT).as_posix() for path in ci_chart_tests.dependency_build_paths([target])]
        self.assertEqual(ordered, ["charts/libraries/helpers/v0", target["path"]])

    def test_developer_build_requires_nonempty_locks_without_head_gate(self):
        roots = ci_scope.root_index()
        targets = list(roots.values())
        paths = ci_chart_tests.dependency_build_paths(targets)
        with mock.patch.object(ci_chart_tests, "run") as run, \
             mock.patch.object(ci_chart_tests, "dependency_build_paths", return_value=paths):
            ci_chart_tests.build_dependencies(targets, developer_mode=True)
        self.assertFalse(any(call.args[0][:3] == ["bash", "scripts/check-locks.sh"] for call in run.call_args_list))
        for path in paths:
            if (path / "Chart.yaml").read_text() and ci_chart_tests.yaml.safe_load((path / "Chart.yaml").read_text()).get("dependencies"):
                self.assertIn(["helm", "dependency", "build", path], [call.args[0] for call in run.call_args_list])

    def test_developer_build_rejects_empty_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory)
            (path / "Chart.yaml").write_text("apiVersion: v2\ndependencies:\n  - name: child\n")
            (path / "Chart.lock").write_text("")
            with self.assertRaisesRegex(ValueError, "Missing or empty dependency lock"):
                ci_chart_tests.require_present_locks([path])

    def test_default_build_still_runs_strict_lock_gate(self):
        targets = [next(iter(ci_scope.root_index().values()))]
        with mock.patch.object(ci_chart_tests, "run") as run, \
             mock.patch.object(ci_chart_tests, "dependency_build_paths", return_value=[]):
            ci_chart_tests.build_dependencies(targets)
        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [["bash", "scripts/check-locks.sh"], ["bash", "scripts/check-locks.sh"]],
        )

    def test_dependency_repository_allowlist_accepts_only_reviewed_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory)
            chart = path / "Chart.yaml"
            chart.write_text(
                "apiVersion: v2\ndependencies:\n"
                "  - name: ext\n    repository: https://clickhouse.github.io/ClickStack-helm-charts\n"
                "  - name: oci\n    repository: oci://docker.io/envoyproxy\n"
            )
            self.assertEqual(
                ci_chart_tests.validate_dependency_repositories([path]),
                {
                    "https://clickhouse.github.io/ClickStack-helm-charts",
                    "oci://docker.io/envoyproxy",
                },
            )
            chart.write_text(
                "apiVersion: v2\ndependencies:\n"
                "  - name: ext\n    repository: https://unapproved.invalid/charts\n"
            )
            with self.assertRaisesRegex(ValueError, "not allowlisted"):
                ci_chart_tests.validate_dependency_repositories([path])

    def test_every_indexed_chart_excludes_temporary_chart_caches_from_packages(self):
        for root in ci_scope.root_index():
            ignore = ROOT / root / ".helmignore"
            self.assertIn("tmpcharts-*/", ignore.read_text().splitlines(), str(ignore))

    def test_make_build_delegates_to_shared_all_roots_mode(self):
        makefile = (ROOT / "Makefile").read_text()
        build = makefile.split("\nbuild:\n", 1)[1].split("\nlock:\n", 1)[0]
        self.assertIn("python3 scripts/ci-chart-tests.py --all-roots-developer", build)
        self.assertNotIn("helm dependency", build)
        self.assertNotIn("helm lint", build)

    def test_shared_all_roots_mode_preserves_build_and_lint_parity(self):
        targets = list(ci_scope.root_index().values())
        with mock.patch.object(ci_chart_tests, "run") as run, \
             mock.patch.object(ci_chart_tests, "validate_render"):
            ci_chart_tests.test_targets(targets, developer_mode=True)
        commands = [call.args[0] for call in run.call_args_list]
        lint_commands = [command for command in commands if command[:2] == ["helm", "lint"]]
        dependency_commands = [command for command in commands if command[:3] == ["helm", "dependency", "build"]]
        self.assertEqual(len(lint_commands), len(targets))
        self.assertEqual(
            [command[-3:] for command in lint_commands],
            [["--strict", "--kube-version", "1.35.0"] for _ in targets],
        )
        self.assertTrue(dependency_commands)

    def test_library_root_is_linted_but_not_directly_rendered(self):
        roots = ci_scope.root_index()
        target = next(item for item in roots.values() if item["path"] == "charts/libraries/helpers/v0")
        with mock.patch.object(ci_chart_tests, "run") as run, \
             mock.patch.object(ci_chart_tests, "build_dependencies"), \
             mock.patch.object(ci_chart_tests, "validate_render") as validate_render:
            ci_chart_tests.test_targets([target])
        commands = [call.args[0] for call in run.call_args_list]
        self.assertTrue(any(command[:2] == ["helm", "lint"] for command in commands))
        validate_render.assert_not_called()

    def test_application_root_keeps_direct_render(self):
        target = next(item for item in ci_scope.root_index().values() if item["name"] == "applications")
        with mock.patch.object(ci_chart_tests, "run"), \
             mock.patch.object(ci_chart_tests, "build_dependencies"), \
             mock.patch.object(ci_chart_tests, "validate_render") as validate_render:
            ci_chart_tests.test_targets([target])
        validate_render.assert_called_once_with(ROOT / target["path"])

    def test_only_new_chart_versions_are_publish_eligible(self):
        path = "charts/capabilities/access/v0"
        chart = {"name": "access", "line": "", "path": path}
        candidates = ci_scope.version_targets(
            [chart], {path: "0.1.1"}, {path: "0.1.2"}, baseline_available=True,
        )
        self.assertEqual(candidates, [{**chart, "version": "0.1.2"}])
        self.assertEqual(
            ci_scope.version_targets([chart], {path: "0.1.2"}, {path: "0.1.2"}, baseline_available=True),
            [],
        )
        self.assertEqual(
            ci_scope.version_targets([chart], {}, {path: "0.1.2"}, baseline_available=False),
            [],
        )

    def test_unmatched_chart_paths_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "not a current indexed root"):
            ci_scope.matching_roots(["charts/unapproved/chart/Chart.yaml"], ci_scope.root_index())

    def test_publish_requires_exact_eligible_name_and_line(self):
        scope = {
            "publish_targets": [{
                "name": "platform-apps", "line": "0/2",
                "path": "charts/compositions/platform-apps/0/2", "version": "0.2.0",
            }],
        }
        self.assertEqual(
            ci_scope.require_publish_target(scope, "platform-apps", "0/2")["version"],
            "0.2.0",
        )
        with self.assertRaisesRegex(ValueError, "not a new version coordinate"):
            ci_scope.require_publish_target(scope, "platform-apps", "0/1")
        with self.assertRaisesRegex(ValueError, "not a new version coordinate"):
            ci_scope.require_publish_target(scope, "access", "")
        unchanged = {
            "publish_targets": ci_scope.version_targets(
                [{"name": "access", "line": "", "path": "charts/capabilities/access/v0"}],
                {"charts/capabilities/access/v0": "0.1.2"},
                {"charts/capabilities/access/v0": "0.1.2"},
                baseline_available=True,
            ),
        }
        with self.assertRaisesRegex(ValueError, "not a new version coordinate"):
            ci_scope.require_publish_target(unchanged, "access", "")

    def test_identical_push_endpoints_produce_no_chart_scope(self):
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True,
        ).stdout.strip()
        scope = ci_scope.detect_scope(head, head, "push")
        self.assertEqual(scope["chart_targets"], [])
        self.assertEqual(scope["publish_targets"], [])
        self.assertFalse(scope["infrastructure"])
        self.assertFalse(scope["runtime"]["kubernetes"])
        self.assertEqual(scope["runtime"]["brokers"], [])

    def test_exact_push_evidence_rejects_missing_or_mismatched_target(self):
        evidence = {
            "schema": 1,
            "event": "push",
            "base_sha": "1" * 40,
            "head_sha": "2" * 40,
            "publish_targets": [],
        }
        with self.assertRaisesRegex(ValueError, "head does not match"):
            ci_scope.verify_evidence(
                self._write_evidence(evidence), "3" * 40, "access", "",
            )
        with self.assertRaisesRegex(ValueError, "not for a supported main push"):
            ci_scope.verify_evidence(
                self._write_evidence({**evidence, "event": "pull_request"}),
                "2" * 40, "access", "",
            )

    def test_exact_push_evidence_cannot_publish_an_unchanged_coordinate(self):
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True,
        ).stdout.strip()
        evidence = ci_scope.detect_scope(head, head, "push")
        with self.assertRaisesRegex(ValueError, "not a new version coordinate"):
            ci_scope.verify_evidence(self._write_evidence(evidence), head, "access", "")

    def test_gate_accepts_exact_noop_scope_before_skipped_jobs(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        statuses = {
            "scope": "success",
            "chart-checks": "skipped",
            "infrastructure-checks": "skipped",
            "kubernetes": "skipped",
            "brokers": "skipped",
            "platform-release": "skipped",
            "gitops-generator": "skipped",
            "observability": "skipped",
        }
        self.assertTrue(ci_scope.validate_gate(
            scope, ci_scope.scope_output_values(scope), statuses, "push", head, head,
        ))

    def test_gate_accepts_producer_outputs_after_sorted_artifact_round_trip(self):
        head = self._head()
        produced_scope = ci_scope.detect_scope(head, head, "push")
        artifact_payload = json.dumps(produced_scope, sort_keys=True, indent=2) + "\n"
        replayed_scope = json.loads(artifact_payload)
        outputs = ci_scope.scope_output_values(produced_scope)
        statuses = {
            "scope": "success",
            "chart-checks": "skipped",
            "infrastructure-checks": "skipped",
            "kubernetes": "skipped",
            "brokers": "skipped",
            "platform-release": "skipped",
            "gitops-generator": "skipped",
            "observability": "skipped",
        }
        self.assertTrue(ci_scope.validate_gate(
            replayed_scope, outputs, statuses, "push", head, head,
        ))

    def test_gate_rejects_non_boolean_scope_before_skips(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        scope["full"] = 0
        with self.assertRaisesRegex(ValueError, "must be a boolean"):
            ci_scope.validate_gate(scope, {}, {}, "push", head, head)

    def test_gate_rejects_full_scope_without_infrastructure(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        scope["full"] = True
        with self.assertRaisesRegex(ValueError, "must include infrastructure"):
            ci_scope.validate_gate(scope, {}, {}, "push", head, head)

    def test_gate_rejects_inconsistent_runtime_and_build_scope(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        scope["runtime"]["kubernetes"] = True
        with self.assertRaisesRegex(ValueError, "inconsistent with exact revision diff"):
            ci_scope.validate_gate(scope, {}, {}, "push", head, head)

    def test_gate_rejects_chart_targets_outside_the_root_index(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        scope["chart_targets"] = [{
            "name": "unapproved", "line": "", "path": "charts/unapproved/chart/v0",
        }]
        with self.assertRaisesRegex(ValueError, "non-member"):
            ci_scope.validate_gate(scope, {}, {}, "push", head, head)

    def test_gate_rejects_scope_matrix_membership_changes_before_skips(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        outputs = ci_scope.scope_output_values(scope)
        outputs["kubernetes_matrix"] = '{"include":[]}'
        with self.assertRaisesRegex(ValueError, r"mismatched fields: kubernetes_matrix"):
            ci_scope.validate_gate(scope, outputs, {}, "push", head, head)

    def test_gate_mismatch_diagnostic_names_fields_without_echoing_values(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        outputs = ci_scope.scope_output_values(scope)
        outputs["head_sha"] = "sensitive-untrusted-value"
        with self.assertRaises(ValueError) as raised:
            ci_scope.validate_gate(scope, outputs, {}, "push", head, head)
        self.assertIn("mismatched fields: head_sha", str(raised.exception))
        self.assertNotIn("sensitive-untrusted-value", str(raised.exception))

    def test_gate_rejects_unknown_broker_or_publish_matrix_members(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        for key in ("broker_matrix", "publish_matrix"):
            outputs = ci_scope.scope_output_values(scope)
            outputs[key] = '{"include":[{"name":"unapproved"}]}'
            with self.subTest(matrix=key), self.assertRaisesRegex(ValueError, "matrix membership"):
                ci_scope.validate_gate(scope, outputs, {}, "push", head, head)

    def test_kubernetes_matrix_requires_all_approved_pinned_minors(self):
        matrix = json.loads((ROOT / "ci/matrix.json").read_text())
        self.assertEqual(
            ci_scope.validate_kubernetes_matrix(matrix)["include"],
            matrix["include"],
        )
        with self.assertRaisesRegex(ValueError, "missing or reorders"):
            ci_scope.validate_kubernetes_matrix({"include": matrix["include"][:-1]})
        with self.assertRaisesRegex(ValueError, "pinned to its minor"):
            bad = copy.deepcopy(matrix)
            bad["include"][0]["image"] = "kindest/node:v9.9.9"
            ci_scope.validate_kubernetes_matrix(bad)

    def test_gate_rejects_unexpected_skipped_or_run_jobs(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        outputs = ci_scope.scope_output_values(scope)
        statuses = {
            "scope": "success",
            "chart-checks": "success",
            "infrastructure-checks": "skipped",
            "kubernetes": "skipped",
            "brokers": "skipped",
            "platform-release": "skipped",
            "gitops-generator": "skipped",
            "observability": "skipped",
        }
        with self.assertRaisesRegex(ValueError, "chart-checks must be skipped"):
            ci_scope.validate_gate(scope, outputs, statuses, "push", head, head)

    def test_gate_rejects_wrong_event_revision_before_skips(self):
        head = self._head()
        scope = ci_scope.detect_scope(head, head, "push")
        with self.assertRaisesRegex(ValueError, "workflow event"):
            ci_scope.validate_gate(scope, {}, {}, "pull_request", head, head)

    def _head(self):
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True,
        ).stdout.strip()

    def _write_evidence(self, evidence):
        temporary = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        path = pathlib.Path(temporary.name)
        with temporary:
            json.dump(evidence, temporary)
        self.addCleanup(path.unlink, missing_ok=True)
        return path


if __name__ == "__main__":
    unittest.main()
