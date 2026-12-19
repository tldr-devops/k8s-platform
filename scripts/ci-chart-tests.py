#!/usr/bin/env python3
"""Build and test only the chart roots selected by ci-scope.py."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
REMOTE_REPOSITORY_ALIASES = {
    "https://clickhouse.github.io/ClickStack-helm-charts": "k8s-platform-clickstack",
    "https://open-telemetry.github.io/opentelemetry-helm-charts": "k8s-platform-opentelemetry",
}
ALLOWED_OCI_REPOSITORIES = frozenset({
    "oci://docker.io/envoyproxy",
    "oci://quay.io/jetstack/charts",
})
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("ci_scope", ROOT / "scripts/ci-scope.py")
ci_scope = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci_scope)


def run(command, *, cwd=ROOT):
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], cwd=cwd, check=True)


def selected_targets(value):
    try:
        targets = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("Chart targets are not valid JSON") from exc
    if not isinstance(targets, list) or not targets:
        raise ValueError("At least one chart target is required")
    roots = ci_scope.root_index()
    checked = []
    for target in targets:
        if not isinstance(target, dict) or set(target) != {"name", "line", "path"}:
            raise ValueError("Invalid chart target object")
        indexed = roots.get(target["path"])
        if indexed != target:
            raise ValueError(f"Chart target does not match the current bounded index: {target!r}")
        checked.append(target)
    return checked


def dependency_build_paths(targets):
    roots = ci_scope.root_index()
    parents = ci_scope.dependency_parents(roots)
    dependencies = {path: set() for path in roots}
    for dependency, dependents in parents.items():
        for parent in dependents:
            dependencies[parent].add(dependency)

    order = []
    state = {}

    def visit(path):
        if state.get(path) == 1:
            raise ValueError(f"Local chart dependency cycle at {path}")
        if state.get(path) == 2:
            return
        if path not in roots:
            raise ValueError(f"Unknown local dependency chart root: {path}")
        state[path] = 1
        for dependency in sorted(dependencies[path]):
            visit(dependency)
        state[path] = 2
        order.append(path)

    for target in targets:
        visit(target["path"])
    return [ROOT / path for path in order]


def require_present_locks(paths):
    for path in paths:
        manifest = yaml.safe_load((path / "Chart.yaml").read_text())
        if manifest.get("dependencies"):
            lock = path / "Chart.lock"
            if not lock.is_file() or lock.stat().st_size == 0:
                raise ValueError(f"Missing or empty dependency lock: {lock}")


def validate_dependency_repositories(paths):
    repositories = set()
    for path in paths:
        manifest = yaml.safe_load((path / "Chart.yaml").read_text())
        for dependency in manifest.get("dependencies", []) or []:
            repository = dependency.get("repository")
            if not isinstance(repository, str):
                raise ValueError(f"Dependency repository must be a string in {path / 'Chart.yaml'}")
            if repository.startswith("file://"):
                continue  # Local edges are separately constrained by ci-scope's indexed graph.
            if repository not in REMOTE_REPOSITORY_ALIASES and repository not in ALLOWED_OCI_REPOSITORIES:
                raise ValueError(f"Dependency repository is not allowlisted: {repository!r}")
            repositories.add(repository)
    return repositories


def build_dependencies(targets, *, developer_mode=False):
    if developer_mode:
        require_present_locks(dependency_build_paths(targets))
    else:
        run(["bash", "scripts/check-locks.sh"])
    paths = dependency_build_paths(targets)
    repositories = validate_dependency_repositories(paths)
    for repository, alias in REMOTE_REPOSITORY_ALIASES.items():
        if repository in repositories:
            run(["helm", "repo", "add", alias, repository, "--force-update"])
    for path in paths:
        manifest = yaml.safe_load((path / "Chart.yaml").read_text())
        if manifest.get("dependencies"):
            if not (path / "Chart.lock").is_file() or (developer_mode and (path / "Chart.lock").stat().st_size == 0):
                raise ValueError(f"Missing preserved dependency lock: {path / 'Chart.lock'}")
            run(["helm", "dependency", "build", path])
    if developer_mode:
        require_present_locks(paths)
    else:
        run(["bash", "scripts/check-locks.sh"])
    return paths


def validate_render(chart_path):
    command = [
        "helm", "template", "ci-scope", chart_path,
        "--namespace", "catalog-test", "--kube-version", "1.35.0", "--include-crds",
    ]
    print("+", " ".join(str(part) for part in command), flush=True)
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"helm template failed for {chart_path}:\n{result.stderr}")
    try:
        for document in yaml.safe_load_all(result.stdout):
            if document is not None and (
                not isinstance(document, dict) or "apiVersion" not in document or "kind" not in document
            ):
                raise ValueError(f"Invalid rendered object from {chart_path}")
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid rendered YAML from {chart_path}: {exc}") from exc


def is_library_chart(chart_path):
    manifest = yaml.safe_load((chart_path / "Chart.yaml").read_text())
    return manifest.get("type") == "library"


def test_targets(targets, *, build_only=False, developer_mode=False):
    build_dependencies(targets, developer_mode=developer_mode)
    if build_only:
        return

    for target in targets:
        chart_path = ROOT / target["path"]
        run(["helm", "lint", chart_path, "--strict", "--kube-version", "1.35.0"])
        if not is_library_chart(chart_path):
            validate_render(chart_path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets-json", help="JSON array from ci-scope.py")
    parser.add_argument("--build-only", action="store_true", help="Build locked dependencies without chart tests")
    parser.add_argument(
        "--all-roots-developer", action="store_true",
        help="Build and lint every indexed chart root; permit working-tree lock edits",
    )
    args = parser.parse_args(argv)
    if args.all_roots_developer:
        if args.targets_json is not None or args.build_only:
            parser.error("--all-roots-developer cannot be combined with --targets-json or --build-only")
        targets = list(ci_scope.root_index().values())
    else:
        if args.targets_json is None:
            parser.error("--targets-json is required unless --all-roots-developer is used")
        targets = selected_targets(args.targets_json)
    test_targets(targets, build_only=args.build_only, developer_mode=args.all_roots_developer)
    print("Targeted chart dependency, lint, and render checks passed")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
