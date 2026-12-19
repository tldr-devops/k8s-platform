"""Offline structural/contract checks; these are not a substitute for Helm or an API server."""
import importlib
import json
import pathlib
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml
from jsonschema import Draft7Validator, ValidationError

R = pathlib.Path(__file__).resolve().parents[1]
C = R / "charts"
sys.path.insert(0, str(R / "scripts"))
from chart_paths import build_index, resolve_chart

co = importlib.import_module("chart-order")
PATHS = build_index(C)


def y(path):
    return yaml.safe_load(path.read_text())


def j(path):
    return json.loads(path.read_text())


def _versions(root):
    return {
        name: y(chart_root / "Chart.yaml")["version"]
        for name, chart_root in build_index(root / "charts").items()
    }


def _next_patch(version):
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def _replace_yaml_scalar(line, key, value):
    marker = key + ":"
    before, found, after = line.partition(marker)
    if not found:
        return line, None
    whitespace = after[: len(after) - len(after.lstrip(" \t"))]
    scalar = after[len(whitespace) :]
    if scalar.startswith(("'", '"')):
        quote = scalar[0]
        end = scalar.find(quote, 1)
        if end < 0:
            return line, None
        old = scalar[1:end]
        suffix = scalar[end + 1 :]
        return before + marker + whitespace + quote + value + quote + suffix, old
    parts = scalar.split(None, 1)
    if not parts:
        return line, None
    old = parts[0]
    suffix = scalar[len(old) :]
    return before + marker + whitespace + value + suffix, old


def _make_versioning_repo(temporary):
    repo = pathlib.Path(temporary) / "repo"
    repo.mkdir()
    shutil.copytree(
        R / "scripts",
        repo / "scripts",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copytree(C, repo / "charts", ignore=shutil.ignore_patterns("charts"))

    def git(*args):
        return subprocess.run(args, cwd=repo, text=True, capture_output=True, check=True)

    git("git", "init", "-q")
    git("git", "add", ".")
    git(
        "git",
        "-c",
        "user.name=CI",
        "-c",
        "user.email=ci@example.invalid",
        "commit",
        "-qm",
        "current chart baseline",
    )
    git("git", "branch", "chart-baseline")

    git("git", "checkout", "-q", "-b", "make-missing-baseline")
    shutil.rmtree(repo / "charts" / "instances" / "postgresql" / "v18")
    git("git", "add", "-A")
    git("git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid", "commit", "-qm", "missing baseline chart")
    git("git", "branch", "chart-baseline-missing")
    git("git", "checkout", "-q", "chart-baseline")

    git("git", "checkout", "-q", "-b", "make-unknown-baseline")
    unknown = repo / "charts" / "unknown" / "v0"
    unknown.mkdir(parents=True)
    (unknown / "Chart.yaml").write_text("name: unknown\nversion: 0.1.0\n")
    git("git", "add", ".")
    git("git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid", "commit", "-qm", "unknown baseline root")
    git("git", "branch", "chart-baseline-unknown")

    git("git", "checkout", "-q", "chart-baseline")
    return repo


def _add_retired_roots_to_baseline(repo):
    roots = {
        "cache": repo / "charts" / "capabilities" / "cache" / "v9",
        "messaging": repo / "charts" / "capabilities" / "messaging" / "v0",
    }
    for name, root in roots.items():
        root.mkdir(parents=True)
        version = "9.0.0" if name == "cache" else "0.1.0"
        (root / "Chart.yaml").write_text(f"name: {name}\nversion: {version}\n")
    subprocess.run(
        ["git", "add", "charts/capabilities/cache", "charts/capabilities/messaging"],
        cwd=repo,
        check=True,
    )
    subprocess.run(
        ["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid", "commit", "-qm", "pre-retirement baseline"],
        cwd=repo,
        check=True,
    )
    return roots


def _make_empty_baseline_repo(temporary, chart_marker=False):
    repo = pathlib.Path(temporary) / "repo"
    repo.mkdir()
    shutil.copytree(
        R / "scripts",
        repo / "scripts",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    if chart_marker:
        (repo / "charts").mkdir()
        (repo / "charts" / "README.md").write_text("Not a chart baseline.\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    paths = ["scripts"]
    if chart_marker:
        paths.append("charts/README.md")
    subprocess.run(["git", "add", *paths], cwd=repo, check=True)
    subprocess.run(
        [
            "git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
            "commit", "-qm", "empty chart baseline",
        ],
        cwd=repo,
        check=True,
    )
    return repo


class Contract(unittest.TestCase):
    def test_canonical_contract_projections_are_synchronized(self):
        result = subprocess.run(
            [sys.executable, str(R / "scripts/sync-common.py"), "--check"],
            cwd=R,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_common_sync_targets_full_consumer_and_sparse_projections(self):
        sync = runpy.run_path(str(R / "scripts/sync-common.py"))
        outputs = sync["outputs"]()
        targets = {path.relative_to(R).as_posix() for path in outputs}
        expected = {
            "charts/compositions/platform-apps/0/1/values.yaml",
            "charts/compositions/platform-apps/0/1/values.schema.json",
        }
        for chart_name in sync["GLOBAL_PATHS"]:
            chart = PATHS[chart_name]
            expected.update({
                (chart / "values.yaml").relative_to(R).as_posix(),
                (chart / "values.schema.json").relative_to(R).as_posix(),
            })
        for chart_name in sync["GLOBAL_SCHEMA_ONLY"]:
            chart = PATHS[chart_name]
            expected.add((chart / "values.schema.json").relative_to(R).as_posix())
        self.assertEqual(targets, expected)

    def test_canonical_global_contract_is_projected_only_to_explicit_consumers(self):
        sync = runpy.run_path(str(R / "scripts/sync-common.py"))
        canonical = y(C / "generators/gitops-repo/v0/values.yaml")["global"]
        platform_apps = y(C / "compositions/platform-apps/0/1/values.yaml")
        gitops_repo = y(C / "generators/gitops-repo/v0/values.yaml")

        self.assertEqual(platform_apps["global"], canonical)
        self.assertEqual(gitops_repo["global"], canonical)
        for chart_name, paths in sync["GLOBAL_PATHS"].items():
            values = y(PATHS[chart_name] / "values.yaml")
            schema = j(PATHS[chart_name] / "values.schema.json")
            with self.subTest(chart=chart_name):
                self.assertEqual(values["global"], sync["project_values"](canonical, paths))
                self.assertEqual(
                    schema["properties"]["global"],
                    sync["projection_schema"](
                        j(C / "generators/gitops-repo/v0/values.schema.json")["definitions"]["globalContract"],
                        paths,
                    ),
                )
                self.assertNotEqual(values["global"], canonical)
        for chart_name, paths in sync["GLOBAL_SCHEMA_ONLY"].items():
            values = y(PATHS[chart_name] / "values.yaml")
            schema = j(PATHS[chart_name] / "values.schema.json")
            self.assertNotIn("global", values)
            self.assertEqual(
                schema["properties"]["global"],
                sync["projection_schema"](
                    j(C / "generators/gitops-repo/v0/values.schema.json")["definitions"]["globalContract"],
                    paths,
                ),
            )
        self.assertEqual(platform_apps["namespaceDefaults"], {})
        self.assertEqual(platform_apps["unitDefaults"], {})

    def test_canonical_global_schema_accepts_sparse_and_empty_scheduling_overlays(self):
        canonical_chart = C / "generators/gitops-repo/v0"
        schema = j(canonical_chart / "values.schema.json")["definitions"]["globalContract"]
        validator = Draft7Validator(schema)
        validator.validate(y(canonical_chart / "values.yaml")["global"])
        validator.validate({
            "platform": {
                "scheduling": {
                    "nodeSelector": {"workload": "telemetry"},
                    "tolerations": [{"key": "dedicated", "operator": "Exists"}],
                }
            }
        })
        validator.validate({
            "platform": {"scheduling": {"nodeSelector": {}, "tolerations": []}}
        })
        for invalid in (
            {"platform": {"scheduling": {"nodeSelector": "none"}}},
            {"platform": {"scheduling": {"tolerations": {}}}},
            {"platform": {"scheduling": {"unknown": True}}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                validator.validate(invalid)

    def test_defaults_are_opt_in(self):
        for name in ["postgresql", "kafka", "rabbitmq"]:
            self.assertTrue(y(resolve_chart(name, PATHS) / "values.yaml")["retainOnDelete"])

    def test_publish_recovery_requires_exact_evidence_before_reusable_publish(self):
        workflow = yaml.load(
            (R / ".github" / "workflows" / "publish.yaml").read_text(),
            Loader=yaml.BaseLoader,
        )
        inputs = workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"chart", "line", "source_sha", "source_run_id"})
        verify = workflow["jobs"]["verify-evidence"]
        verify_steps = verify["steps"]
        eligibility = next(i for i, step in enumerate(verify_steps)
                           if step.get("name") == "Verify the exact eligible coordinate before loading source code")
        source_checkout = next(i for i, step in enumerate(verify_steps)
                               if step.get("name") == "Check out the exact source push after eligibility verification")
        self.assertLess(eligibility, source_checkout)
        self.assertEqual(verify["outputs"]["chart"], "${{ steps.evidence.outputs.chart }}")
        self.assertIn("--chart", "\n".join(step.get("run", "") for step in verify_steps))
        publish = workflow["jobs"]["publish"]
        self.assertEqual(publish["needs"], "verify-evidence")
        self.assertEqual(publish["uses"], "./.github/workflows/chart-publish.yaml")
        self.assertEqual(publish["with"]["chart"], "${{ needs.verify-evidence.outputs.chart }}")
        self.assertEqual(publish["with"]["recovery"], "true")

    def test_topological_order(self):
        charts = co.metadata()
        order = co.order(charts)
        self.assertEqual(set(order), set(charts))
        for name, chart in charts.items():
            for dep in chart.get("dependencies", []):
                if dep["repository"].startswith("file://"):
                    self.assertLess(order.index(dep["name"]), order.index(name))

    def test_bad_dependency_cycle_fails(self):
        with self.assertRaises(ValueError):
            co.order({
                "a": {"dependencies": [{"repository": "file://../b", "name": "b"}]},
                "b": {"dependencies": [{"repository": "file://../a", "name": "a"}]},
            })

    def test_bundle_fixtures_enable_chart_components(self):
        for name in ["standalone", "management", "workload"]:
            values = y(R / "tests/fixtures/bundles" / f"{name}.yaml")
            self.assertTrue(any(
                feature.get("enabled")
                for value in values.values() if isinstance(value, dict)
                for feature in value.get("features", {}).values()
            ))

    def test_global_contract_negative(self):
        schema = j(C / "generators/gitops-repo/v0/values.schema.json")["definitions"]["globalContract"]
        for values in [
            {"global": {"platform": {"availability": {"replicas": 0}}}},
            {"global": {"platform": {"security": {"tenantPolicy": "privileged"}}}},
        ]:
            with self.assertRaises(ValidationError):
                Draft7Validator(schema).validate(values["global"])

    def test_standalone_projection_accepts_unknown_global_fields_but_rejects_bad_consumed_types(self):
        schema = j(resolve_chart("applications", PATHS) / "values.schema.json")
        global_schema = schema["properties"]["global"]
        validator = Draft7Validator(global_schema)
        validator.validate({
            "legacyTopLevel": {"preserved": True},
            "platform": {
                "unconsumedFeature": {"enabled": "legacy"},
                "scheduling": {"nodeSelector": {"pool": "workers"}},
            },
        })
        for invalid in (
            {"platform": {"scheduling": {"runtimeClassName": []}}},
            {"platform": {"security": {"userNamespaces": {"enabled": "yes"}}}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                validator.validate(invalid)

    def test_no_live_legacy_contract_files_or_references(self):
        legacy_directory = R / "scripts" / "contracts"
        for filename in ("global" + ".values.yaml", "global" + ".schema.json"):
            self.assertFalse((legacy_directory / filename).exists())
        legacy_reference = "scripts/" + "contracts/global."
        suffixes = {".yaml", ".yml", ".json", ".py", ".sh", ".tpl", ".md"}
        for path in R.rglob("*"):
            if not path.is_file() or path.suffix not in suffixes:
                continue
            if any(part in {".git", ".kilo"} or part.startswith("tmpcharts-") for part in path.parts):
                continue
            with self.subTest(path=path.relative_to(R)):
                self.assertNotIn(legacy_reference, path.read_text(encoding="utf-8"))

    def test_lock_audit_rejects_untracked_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            shutil.copytree(R / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(C, root / "charts", ignore=shutil.ignore_patterns("charts"))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            result = subprocess.run(["bash", "scripts/check-locks.sh"], cwd=root, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Uncommitted lock", result.stderr)

    def test_versioning_allows_only_declared_first_versions_for_a_truly_empty_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_empty_baseline_repo(temporary)
            shutil.copytree(C, root / "charts", ignore=shutil.ignore_patterns("charts"))
            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "HEAD", "--check"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Chart version graph consistent", result.stdout)

            access = build_index(root / "charts")["access"] / "Chart.yaml"
            current = y(access)["version"]
            next_version = _next_patch(current)
            access.write_text(access.read_text().replace(f"version: {current}", f"version: {next_version}", 1))
            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "HEAD", "--check"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(
                f"First-release version mismatch for access: expected {current}, found {next_version}",
                result.stderr,
            )

    def test_versioning_accepts_explicitly_retired_source_roots_in_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_versioning_repo(temporary)
            retired_roots = _add_retired_roots_to_baseline(root)
            for chart_root in retired_roots.values():
                shutil.rmtree(chart_root)
                chart_root.parent.rmdir()
            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "HEAD", "--check"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Chart version graph consistent", result.stdout)

    def test_versioning_rejects_a_nonempty_unrecognized_chart_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_empty_baseline_repo(temporary, chart_marker=True)
            shutil.copytree(C, root / "charts", dirs_exist_ok=True, ignore=shutil.ignore_patterns("charts"))
            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "HEAD", "--check"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Baseline has charts/ content but no current chart roots", result.stderr)

    def test_versioning_readme_and_template_changes_bump_parents(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_versioning_repo(temporary)
            baseline_versions = _versions(root)
            postgresql = build_index(root / "charts")["postgresql"]
            readme = postgresql / "README.md"
            readme.write_text(readme.read_text() + "\nChange for fixture.\n")
            template = postgresql / "templates" / "postgresql.yaml"
            template.write_text(template.read_text() + "\n# Change for fixture.\n")

            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "chart-baseline"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            updated = build_index(root / "charts")
            affected = {"postgresql"}
            for name, chart_root in updated.items():
                expected = _next_patch(baseline_versions[name]) if name in affected else baseline_versions[name]
                self.assertEqual(y(chart_root / "Chart.yaml")["version"], expected, name)

    def test_versioning_does_not_hide_chart_lock_source_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_versioning_repo(temporary)
            baseline_versions = _versions(root)
            networking = build_index(root / "charts")["networking"]
            lock_path = networking / "Chart.lock"
            lock = y(lock_path)
            external = next(dep for dep in lock["dependencies"] if dep["repository"].startswith("oci://"))
            old_source = external["repository"]
            lines = []
            for line in lock_path.read_text().splitlines(keepends=True):
                if "repository:" in line:
                    updated, old = _replace_yaml_scalar(
                        line, "repository", "oci://example.invalid/changed-source"
                    )
                    if old == old_source:
                        line = updated
                lines.append(line)
            lock_path.write_text("".join(lines))

            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "chart-baseline"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            updated = build_index(root / "charts")
            for name in ("networking",):
                self.assertEqual(y(updated[name] / "Chart.yaml")["version"], _next_patch(baseline_versions[name]), name)
            self.assertEqual(y(updated["postgresql"] / "Chart.yaml")["version"], baseline_versions["postgresql"])

    def test_versioning_does_not_hide_chart_lock_dependency_version_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = _make_versioning_repo(temporary)
            baseline_versions = _versions(root)
            networking = build_index(root / "charts")["networking"]
            lock_path = networking / "Chart.lock"
            lines = []
            in_target_dependency = False
            changed = False
            for line in lock_path.read_text().splitlines(keepends=True):
                if line.startswith("- name:"):
                    in_target_dependency = line.strip() == "- name: gateway-helm"
                if in_target_dependency and line.lstrip().startswith("version:"):
                    line, old = _replace_yaml_scalar(line, "version", "1.10.1")
                    changed = old == "1.10.0"
                lines.append(line)
            self.assertTrue(changed, "fixture should change one external Chart.lock dependency version")
            lock_path.write_text("".join(lines))

            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "chart-baseline"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            updated = build_index(root / "charts")
            for name in ("networking",):
                self.assertEqual(y(updated[name] / "Chart.yaml")["version"], _next_patch(baseline_versions[name]), name)
            self.assertEqual(y(updated["postgresql"] / "Chart.yaml")["version"], baseline_versions["postgresql"])

    def test_versioning_external_chart_yaml_repository_or_version_changes_bump(self):
        for field in ("repository", "version"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary:
                root = _make_versioning_repo(temporary)
                baseline_versions = _versions(root)
                networking = build_index(root / "charts")["networking"]
                chart_path = networking / "Chart.yaml"
                lines = []
                in_target_dependency = False
                changed = False
                for line in chart_path.read_text().splitlines(keepends=True):
                    if line.lstrip().startswith("- name:"):
                        in_target_dependency = line.strip() == "- name: gateway-helm"
                    if in_target_dependency and line.lstrip().startswith(field + ":"):
                        value = "oci://example.invalid/changed-source" if field == "repository" else "1.10.1"
                        line, old = _replace_yaml_scalar(line, field, value)
                        changed = old is not None
                    lines.append(line)
                self.assertTrue(changed, f"fixture should change gateway-helm {field}")
                chart_path.write_text("".join(lines))

                result = subprocess.run(
                    [sys.executable, "scripts/version-charts.py", "--base", "chart-baseline"],
                    cwd=root,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                updated = build_index(root / "charts")
                for name in ("networking",):
                    self.assertEqual(y(updated[name] / "Chart.yaml")["version"], _next_patch(baseline_versions[name]), name)
                self.assertEqual(y(updated["postgresql"] / "Chart.yaml")["version"], baseline_versions["postgresql"])

    def test_versioning_rejects_noncurrent_or_incomplete_baseline_roots(self):
        for baseline, expected in (
            ("chart-baseline-unknown", "Unrecognized baseline chart root: charts/unknown/v0/Chart.yaml"),
            ("chart-baseline-missing", "Missing current chart identities from selected baseline: postgresql"),
        ):
            with self.subTest(baseline=baseline), tempfile.TemporaryDirectory() as temporary:
                root = _make_versioning_repo(temporary)
                result = subprocess.run(
                    [sys.executable, "scripts/version-charts.py", "--base", baseline, "--check"],
                    cwd=root,
                    text=True,
                    capture_output=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_versioning_missing_baseline_reports_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            shutil.copytree(
                R / "scripts",
                root / "scripts",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            result = subprocess.run(
                [sys.executable, "scripts/version-charts.py", "--base", "missing-baseline"],
                cwd=root,
                text=True,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing baseline Git commit: missing-baseline", result.stderr)


if __name__ == "__main__":
    unittest.main()
