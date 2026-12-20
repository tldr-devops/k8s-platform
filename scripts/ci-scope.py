#!/usr/bin/env python3
"""Compute exact chart, runtime, and release scope for CI revisions."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHARTS_ROOT = ROOT / "charts"
sys.path.insert(0, str(ROOT / "scripts"))
from chart_paths import build_index, platform_lines  # noqa: E402

SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
STABLE = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\Z")
ZERO_SHA = "0" * 40
# Keep this policy set aligned with ci/matrix.json during Kubernetes lifecycle updates.
KUBERNETES_MINORS = ("1.34", "1.35", "1.36")

INFRASTRUCTURE_PATHS = (
    ".github/",
    "ci/",
    "scripts/",
    "tests/",
    "provisioning/",
)
INFRASTRUCTURE_FILES = {
    "Makefile",
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    ".gitignore",
}


def git(*args, check=True):
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, check=False
    )
    if check and result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"git {' '.join(args[:2])} failed: {detail}")
    return result


def validate_sha(value, label):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise ValueError(f"{label} must be a full lowercase Git commit SHA")
    resolved = git("rev-parse", "--verify", "--end-of-options", f"{value}^{{commit}}", check=False)
    if resolved.returncode:
        raise ValueError(f"{label} is not an available Git commit")
    return value


def root_index():
    """Return every package root, including every platform-apps source line."""
    paths = build_index(CHARTS_ROOT)
    result = {}
    for name, chart_path in paths.items():
        if name == "platform-apps":
            package = chart_path.parent.parent
            for line, line_path in platform_lines(package).items():
                result[line_path.relative_to(ROOT).as_posix()] = {
                    "name": name,
                    "line": f"{line[0]}/{line[1]}",
                    "path": line_path.relative_to(ROOT).as_posix(),
                }
        else:
            result[chart_path.relative_to(ROOT).as_posix()] = {
                "name": name,
                "line": "",
                "path": chart_path.relative_to(ROOT).as_posix(),
            }
    return result


def _resolve_local_dependency(source, repository, roots_by_absolute):
    if not repository.startswith("file://"):
        raise ValueError(f"Invalid local dependency repository in {source}: {repository!r}")
    relative = repository[len("file://"):]
    if not relative or relative.startswith("/") or "\\" in relative:
        raise ValueError(f"Invalid local dependency path in {source}: {repository!r}")
    candidate = ROOT / source
    for part in relative.split("/"):
        if part in ("", "."):
            raise ValueError(f"Invalid local dependency path in {source}: {repository!r}")
        candidate = candidate.parent if part == ".." else candidate / part
        if candidate.is_symlink():
            raise ValueError(f"Symlink in local dependency path: {candidate}")
        try:
            candidate.relative_to(CHARTS_ROOT)
        except ValueError as exc:
            raise ValueError(f"Local dependency escapes charts/: {repository!r}") from exc
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Missing local dependency for {source}: {repository!r}") from exc
    target = roots_by_absolute.get(resolved)
    if target is None:
        raise ValueError(f"Local dependency is not an indexed chart root: {repository!r}")
    return target


def dependency_parents(roots):
    """Map each local dependency root to all roots that depend on it."""
    roots_by_absolute = {
        (ROOT / path).resolve(strict=True): path for path in roots
    }
    parents = {path: set() for path in roots}
    for source in roots:
        manifest_path = ROOT / source / "Chart.yaml"
        document = yaml.safe_load(manifest_path.read_text())
        dependencies = document.get("dependencies", []) or []
        if not isinstance(dependencies, list):
            raise ValueError(f"Invalid dependencies in {manifest_path}")
        for dependency in dependencies:
            if not isinstance(dependency, dict):
                raise ValueError(f"Invalid dependency in {manifest_path}")
            repository = dependency.get("repository", "")
            if not isinstance(repository, str) or not repository.startswith("file://"):
                continue
            target_path = _resolve_local_dependency(source, repository, roots_by_absolute)
            target_chart = yaml.safe_load((ROOT / target_path / "Chart.yaml").read_text())
            if dependency.get("name") != target_chart.get("name"):
                raise ValueError(f"Local dependency name mismatch in {manifest_path}")
            if dependency.get("version") != target_chart.get("version"):
                raise ValueError(f"Local dependency version mismatch in {manifest_path}")
            parents[target_path].add(source)
    return parents


def expand_dependents(seeds, parents):
    affected = set(seeds)
    pending = list(seeds)
    while pending:
        child = pending.pop()
        for parent in parents.get(child, ()):
            if parent not in affected:
                affected.add(parent)
                pending.append(parent)
    return affected


def matching_roots(changed_paths, roots):
    """Resolve changed chart files to their owning roots, including line roots."""
    found = set()
    root_names = sorted(roots, key=lambda value: (-len(value), value))
    for changed in changed_paths:
        for root in root_names:
            if changed == root or changed.startswith(root + "/"):
                found.add(root)
                break
        else:
            if changed.startswith("charts/"):
                raise ValueError(f"Changed chart path is not a current indexed root: {changed}")
    return found


def infrastructure_changed(changed_paths):
    return any(
        path in INFRASTRUCTURE_FILES
        or path.startswith(INFRASTRUCTURE_PATHS)
        for path in changed_paths
    )


def _read_chart_version(commit, path, expected_name):
    result = git("show", f"{commit}:{path}/Chart.yaml", check=False)
    if result.returncode:
        return None
    try:
        document = yaml.safe_load(result.stdout)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid Chart.yaml at {commit}:{path}") from exc
    if not isinstance(document, dict):
        raise ValueError(f"Invalid Chart.yaml at {commit}:{path}/Chart.yaml")
    version = document.get("version")
    if document.get("name") != expected_name or not isinstance(version, str) or not STABLE.fullmatch(version):
        raise ValueError(f"Invalid chart identity or version at {commit}:{path}/Chart.yaml")
    return version


def version_targets(chart_targets, base_versions, head_versions, *, baseline_available):
    """Select only chart roots with a new Chart.yaml version coordinate."""
    if not baseline_available:
        return []
    targets = []
    for chart in chart_targets:
        path = chart["path"]
        version = head_versions.get(path)
        if version is None:
            raise ValueError(f"Missing head chart version for {path}")
        if base_versions.get(path) == version:
            continue
        targets.append({**chart, "version": version})
    return sorted(targets, key=lambda item: (item["name"], item["line"], item["path"]))


def require_publish_target(scope, chart_name, line):
    if not chart_name or not isinstance(line, str):
        raise ValueError("A chart name and explicit line value are required")
    matches = [
        item for item in scope["publish_targets"]
        if item["name"] == chart_name and item["line"] == line
    ]
    if len(matches) != 1:
        raise ValueError(
            f"{chart_name}{' ' + line if line else ''} is not a new version coordinate "
            "in the exact eligible push"
        )
    return matches[0]


def _all_runtime():
    return {
        "kubernetes": True,
        "security": True,
        "secrets": True,
        "databases": True,
        "brokers": ["kafka", "rabbitmq"],
        "platform_apps": True,
        "gitops_generator": True,
        "observability": True,
    }


def _runtime_for(chart_targets, *, full):
    if full:
        return _all_runtime()
    names = {chart["name"] for chart in chart_targets}
    security = bool(names & {
        "security", "tenants", "networking", "gateway-crds", "platform-apps",
    })
    secrets = bool(names & {"secrets", "platform-apps"})
    databases = bool(names & {"databases", "postgresql", "platform-apps"})
    return {
        "kubernetes": security or secrets or databases,
        "security": security,
        "secrets": secrets,
        "databases": databases,
        "brokers": sorted(
            ({"kafka"} if "kafka" in names else set())
            | ({"rabbitmq"} if names & {"rabbitmq", "rabbitmq-operator"} else set())
            | ({"kafka", "rabbitmq"} if names & {"platform-apps", "security"} else set())
        ),
        "platform_apps": "platform-apps" in names,
        "gitops_generator": "gitops-repo" in names,
        "observability": bool(names & {
            "observability", "telemetry-agent", "telemetry-agent-standalone", "platform-apps",
        }),
    }


def _runtime_build_targets(roots, chart_targets, runtime):
    paths = {item["path"] for item in chart_targets}
    paths_by_name = {}
    for path, target in roots.items():
        paths_by_name.setdefault(target["name"], []).append(path)

    required = set()
    if runtime["security"]:
        required.update({"security", "tenants", "gateway-crds"})
    if runtime["secrets"]:
        required.add("secrets")
    if runtime["databases"]:
        required.update({"databases", "postgresql"})
    if "rabbitmq" in runtime["brokers"]:
        required.update({"rabbitmq", "rabbitmq-operator", "security"})
    if "kafka" in runtime["brokers"]:
        required.update({"kafka", "security"})
    if runtime["observability"]:
        required.update({"observability", "telemetry-agent", "telemetry-agent-standalone"})

    selected_platform = [
        item["path"] for item in chart_targets if item["name"] == "platform-apps"
    ]
    for name in required:
        candidates = paths_by_name.get(name, [])
        if name == "platform-apps" and selected_platform:
            paths.update(selected_platform)
        elif candidates:
            paths.add(max(candidates))
    return [roots[path] for path in sorted(paths)]


def _validate_scope_types(scope):
    expected_keys = {
        "schema", "event", "base_sha", "head_sha", "changed_paths", "infrastructure",
        "full", "chart_targets", "publish_targets", "runtime", "build_targets",
    }
    if type(scope) is not dict or set(scope) != expected_keys:
        raise ValueError("Scope evidence has an invalid shape")
    if type(scope["schema"]) is not int or scope["schema"] != 1:
        raise ValueError("Scope evidence schema is invalid")
    if type(scope["event"]) is not str or scope["event"] not in {"pull_request", "push", "workflow_dispatch", "schedule"}:
        raise ValueError("Scope evidence event is invalid")
    for key in ("base_sha", "head_sha"):
        if type(scope[key]) is not str:
            raise ValueError(f"Scope evidence {key} must be a string")
    if not SHA.fullmatch(scope["head_sha"]):
        raise ValueError("Scope evidence head is not a full commit SHA")
    if scope["event"] in {"pull_request", "push"} and scope["base_sha"] != ZERO_SHA and not SHA.fullmatch(scope["base_sha"]):
        raise ValueError("Scope evidence base is not a full commit SHA")
    if scope["event"] in {"workflow_dispatch", "schedule"} and scope["base_sha"] != "":
        raise ValueError("Full manual scope must not claim a diff base")
    for key in ("infrastructure", "full"):
        if type(scope[key]) is not bool:
            raise ValueError(f"Scope evidence {key} must be a boolean")
    if scope["full"] and not scope["infrastructure"]:
        raise ValueError("A full scope must include infrastructure checks")
    if type(scope["changed_paths"]) is not list or any(type(path) is not str for path in scope["changed_paths"]):
        raise ValueError("Scope changed_paths must be a string array")

    roots = root_index()
    for key in ("chart_targets", "build_targets"):
        targets = scope[key]
        if type(targets) is not list:
            raise ValueError(f"Scope {key} must be an array")
        seen = set()
        for target in targets:
            if type(target) is not dict or set(target) != {"name", "line", "path"}:
                raise ValueError(f"Scope {key} contains an invalid chart target")
            if any(type(target[field]) is not str for field in ("name", "line", "path")):
                raise ValueError(f"Scope {key} chart target fields must be strings")
            if roots.get(target["path"]) != target or target["path"] in seen:
                raise ValueError(f"Scope {key} contains a non-member or duplicate chart target")
            seen.add(target["path"])

    runtime = scope["runtime"]
    runtime_keys = {
        "kubernetes", "security", "secrets", "databases", "brokers",
        "platform_apps", "gitops_generator", "observability",
    }
    if type(runtime) is not dict or set(runtime) != runtime_keys:
        raise ValueError("Scope runtime flags have an invalid shape")
    for key in runtime_keys - {"brokers"}:
        if type(runtime[key]) is not bool:
            raise ValueError(f"Scope runtime flag {key} must be a boolean")
    brokers = runtime["brokers"]
    if type(brokers) is not list or any(type(item) is not str for item in brokers):
        raise ValueError("Scope broker matrix membership must be a string array")
    if len(set(brokers)) != len(brokers) or brokers != sorted(brokers) or not set(brokers) <= {"kafka", "rabbitmq"}:
        raise ValueError("Scope broker matrix membership is invalid")

    publish_targets = scope["publish_targets"]
    if type(publish_targets) is not list:
        raise ValueError("Scope publish_targets must be an array")
    seen_coordinates = set()
    for target in publish_targets:
        if type(target) is not dict or set(target) != {"name", "line", "path", "version"}:
            raise ValueError("Scope publish target has an invalid shape")
        if any(type(target[field]) is not str for field in ("name", "line", "path", "version")):
            raise ValueError("Scope publish target fields must be strings")
        coordinate = (target["name"], target["line"], target["path"], target["version"])
        if coordinate in seen_coordinates or not STABLE.fullmatch(target["version"]):
            raise ValueError("Scope publish target has an invalid or duplicate version coordinate")
        if {key: target[key] for key in ("name", "line", "path")} not in scope["chart_targets"]:
            raise ValueError("Scope publish target is not an affected chart root")
        seen_coordinates.add(coordinate)


def validate_kubernetes_matrix(kubernetes_matrix):
    if type(kubernetes_matrix) is not dict or set(kubernetes_matrix) != {"include"}:
        raise ValueError("Kubernetes validation matrix must contain only include")
    entries = kubernetes_matrix["include"]
    if type(entries) is not list or not entries:
        raise ValueError("Kubernetes validation matrix is empty or invalid")
    seen_minors = []
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"kubernetes", "image"}:
            raise ValueError("Kubernetes matrix entry has an invalid shape")
        minor, image = entry["kubernetes"], entry["image"]
        if type(minor) is not str or not re.fullmatch(r"\d+\.\d+", minor):
            raise ValueError("Kubernetes matrix minor is invalid")
        if type(image) is not str or not re.fullmatch(rf"kindest/node:v{re.escape(minor)}\.\d+@sha256:[a-f0-9]{{64}}", image):
            raise ValueError("Kubernetes matrix image must be pinned to its minor and digest")
        if minor in seen_minors:
            raise ValueError("Kubernetes matrix contains a duplicate minor")
        seen_minors.append(minor)
    if tuple(seen_minors) != KUBERNETES_MINORS:
        raise ValueError("Kubernetes matrix is missing or reorders an approved minor")
    return kubernetes_matrix


def scope_output_values(scope):
    broker_targets = {
        "rabbitmq": {
            "service": "rabbitmq",
            "crd": "rabbitmqclusters.rabbitmq.com",
            "operator_source": "rabbitmq-operator",
        },
        "kafka": {
            "service": "kafka",
            "crd": "kafkas.kafka.strimzi.io",
            "operator_source": "strimzi-kafka-operator",
        },
    }
    broker_entries = [broker_targets[name] for name in scope["runtime"]["brokers"]]
    if not broker_entries:
        # A non-empty matrix keeps Actions' strategy valid when the job is skipped.
        broker_entries = [broker_targets["rabbitmq"]]
    publish_entries = scope["publish_targets"] or [{"name": "", "line": "", "path": "", "version": ""}]
    with open(ROOT / "ci/matrix.json", encoding="utf-8") as matrix_file:
        kubernetes_matrix = validate_kubernetes_matrix(json.load(matrix_file))
    platform_paths = (
        [root for root, item in root_index().items() if item["name"] == "platform-apps"]
        if scope["full"]
        else [item["path"] for item in scope["chart_targets"] if item["name"] == "platform-apps"]
    )
    return {
        "event": scope["event"],
        "base_sha": scope["base_sha"],
        "head_sha": scope["head_sha"],
        "full": str(scope["full"]).lower(),
        "infrastructure": str(scope["infrastructure"]).lower(),
        "chart_targets": json.dumps(scope["chart_targets"], separators=(",", ":"), sort_keys=True),
        "build_targets": json.dumps(scope["build_targets"], separators=(",", ":"), sort_keys=True),
        "publish_targets": json.dumps(scope["publish_targets"], separators=(",", ":"), sort_keys=True),
        "publish_matrix": json.dumps({"include": publish_entries}, separators=(",", ":"), sort_keys=True),
        "platform_lines": json.dumps(sorted(platform_paths), separators=(",", ":"), sort_keys=True),
        "runtime": json.dumps(scope["runtime"], separators=(",", ":"), sort_keys=True),
        "run_brokers": str(bool(scope["runtime"]["brokers"])).lower(),
        "kubernetes_matrix": json.dumps(kubernetes_matrix, separators=(",", ":"), sort_keys=True),
        "broker_matrix": json.dumps({"include": broker_entries}, separators=(",", ":"), sort_keys=True),
    }


def validate_scope_record(scope, expected_event=None, expected_base=None, expected_head=None):
    _validate_scope_types(scope)
    if expected_event is not None and scope["event"] != expected_event:
        raise ValueError("Scope event does not match the workflow event")
    if expected_base is not None and scope["base_sha"] != expected_base:
        raise ValueError("Scope base does not match the workflow event revision")
    if expected_head is not None and scope["head_sha"] != expected_head:
        raise ValueError("Scope head does not match the exact validation revision")
    if scope["event"] in {"workflow_dispatch", "schedule"}:
        recomputed = detect_scope(scope["base_sha"], scope["head_sha"], scope["event"], force_full=True)
    else:
        recomputed = detect_scope(scope["base_sha"], scope["head_sha"], scope["event"])
    if scope != recomputed:
        raise ValueError("Scope evidence is inconsistent with exact revision diff and chart graph")
    return scope


def validate_gate(scope, outputs, statuses, expected_event, expected_base, expected_head):
    """Validate complete scope and all matrix outputs before interpreting skipped jobs."""
    validate_scope_record(scope, expected_event, expected_base, expected_head)
    if type(outputs) is not dict or set(outputs) != set(scope_output_values(scope)):
        raise ValueError("Scope workflow outputs have an invalid shape")
    if any(type(value) is not str for value in outputs.values()):
        raise ValueError("Scope workflow outputs must be strings")
    expected_outputs = scope_output_values(scope)
    mismatched_fields = sorted(
        key for key in expected_outputs
        if outputs.get(key) != expected_outputs[key]
    )
    if mismatched_fields:
        raise ValueError(
            "Scope outputs or matrix membership differ from validated scope evidence; "
            f"mismatched fields: {', '.join(mismatched_fields)}"
        )

    expected_jobs = {
        "scope": "success",
        "chart-checks": "success" if scope["full"] or scope["chart_targets"] else "skipped",
        "infrastructure-checks": "success" if scope["infrastructure"] else "skipped",
        "kubernetes": "success" if scope["runtime"]["kubernetes"] else "skipped",
        "brokers": "success" if scope["runtime"]["brokers"] else "skipped",
        "platform-release": "success" if scope["full"] or scope["runtime"]["platform_apps"] else "skipped",
        "gitops-generator": "success" if scope["full"] or scope["runtime"]["gitops_generator"] else "skipped",
        "observability": "success" if scope["full"] or scope["runtime"]["observability"] else "skipped",
    }
    if type(statuses) is not dict or set(statuses) != set(expected_jobs):
        raise ValueError("Validation job statuses have an invalid shape")
    for name, expected in expected_jobs.items():
        if type(statuses[name]) is not str or statuses[name] != expected:
            raise ValueError(f"Job {name} must be {expected}, got {statuses[name]!r}")
    return True


def detect_scope(base, head, event, *, force_full=False):
    roots = root_index()
    parents = dependency_parents(roots)
    if force_full or event in {"workflow_dispatch", "schedule"}:
        chart_targets = [roots[path] for path in sorted(roots)]
        return {
            "schema": 1,
            "event": event,
            "base_sha": base or "",
            "head_sha": head or "",
            "changed_paths": [],
            "infrastructure": True,
            "full": True,
            "chart_targets": chart_targets,
            "publish_targets": [],
            "runtime": _runtime_for(chart_targets, full=True),
            "build_targets": _runtime_build_targets(roots, chart_targets, _runtime_for(chart_targets, full=True)),
        }

    if event not in {"pull_request", "push"}:
        raise ValueError(f"Unsupported scope event: {event}")
    head = validate_sha(head, "head SHA")
    if event == "push" and base == ZERO_SHA:
        chart_targets = [roots[path] for path in sorted(roots)]
        return {
            "schema": 1,
            "event": event,
            "base_sha": base,
            "head_sha": head,
            "changed_paths": [],
            "infrastructure": True,
            "full": True,
            "chart_targets": chart_targets,
            "publish_targets": [],
            "runtime": _runtime_for(chart_targets, full=True),
            "build_targets": _runtime_build_targets(roots, chart_targets, _runtime_for(chart_targets, full=True)),
        }
    base = validate_sha(base, "base SHA")
    changed_result = git("diff", "--no-renames", "--name-only", "-z", base, head, "--")
    changed_paths = [
        path.decode("utf-8", "surrogateescape")
        for path in changed_result.stdout.split(b"\0") if path
    ]
    direct_roots = matching_roots(changed_paths, roots)
    if any(path == "CHANGELOG.md" or path.startswith("release-notes/platform-apps/")
           for path in changed_paths):
        direct_roots.update(path for path, target in roots.items() if target["name"] == "platform-apps")
    affected = expand_dependents(direct_roots, parents)
    chart_targets = [roots[path] for path in sorted(affected)]
    infrastructure = infrastructure_changed(changed_paths)

    base_versions = {}
    head_versions = {}
    if event == "push" and base != ZERO_SHA:
        for chart in chart_targets:
            base_versions[chart["path"]] = _read_chart_version(base, chart["path"], chart["name"])
            head_version = _read_chart_version(head, chart["path"], chart["name"])
            if head_version is None:
                raise ValueError(f"Missing head Chart.yaml for {chart['path']}")
            head_versions[chart["path"]] = head_version
    publish_targets = version_targets(
        chart_targets,
        base_versions,
        head_versions,
        baseline_available=(event == "push" and base != ZERO_SHA),
    )
    runtime = _runtime_for(chart_targets, full=False)
    return {
        "schema": 1,
        "event": event,
        "base_sha": base,
        "head_sha": head,
        "changed_paths": changed_paths,
        "infrastructure": infrastructure,
        "full": False,
        "chart_targets": chart_targets,
        "publish_targets": publish_targets,
        "runtime": runtime,
        "build_targets": _runtime_build_targets(roots, chart_targets, runtime),
    }


def verify_evidence(path, expected_head, chart_name, line):
    try:
        evidence = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Missing or invalid exact-push scope evidence") from exc
    if (
        type(evidence) is not dict
        or type(evidence.get("schema")) is not int
        or evidence.get("schema") != 1
        or type(evidence.get("event")) is not str
        or evidence.get("event") != "push"
    ):
        raise ValueError("Scope evidence is not for a supported main push")
    if evidence.get("head_sha") != expected_head:
        raise ValueError("Scope evidence head does not match the requested source SHA")
    _validate_scope_types(evidence)
    if evidence.get("base_sha") == ZERO_SHA:
        raise ValueError("Initial branch pushes are not eligible for manual recovery")
    recomputed = detect_scope(evidence["base_sha"], evidence["head_sha"], "push")
    for key in ("base_sha", "head_sha", "changed_paths", "infrastructure", "full",
                "chart_targets", "publish_targets", "runtime", "build_targets"):
        if evidence.get(key) != recomputed[key]:
            raise ValueError(f"Exact-push scope evidence does not match recomputed {key}")
    target = require_publish_target(recomputed, chart_name, line)
    return recomputed, target


def _write_outputs(path, scope, target=None):
    values = scope_output_values(scope)
    if target is not None:
        values.update({
            "chart": target["name"],
            "line": target["line"],
            "target_path": target["path"],
            "target_version": target["version"],
        })
    if path:
        with open(path, "a", encoding="utf-8") as output:
            for key, value in values.items():
                if "\n" in value or "\r" in value:
                    raise ValueError(f"Invalid newline in output {key}")
                output.write(f"{key}={value}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, choices=("pull_request", "push", "workflow_dispatch", "schedule"))
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="")
    parser.add_argument("--force-full", action="store_true")
    parser.add_argument("--output", help="Write the complete scope evidence JSON to this path")
    parser.add_argument("--github-output", help="Append scope and target values to GITHUB_OUTPUT")
    parser.add_argument("--chart", help="Require this exact new chart version coordinate")
    parser.add_argument("--line", default="", help="Platform-apps X/Y line, or empty for other charts")
    parser.add_argument("--evidence", help="Verify an uploaded exact-push scope evidence JSON")
    args = parser.parse_args(argv)

    target = None
    if args.evidence:
        if args.event != "push":
            parser.error("--evidence is only valid for an exact push recovery")
        if not args.chart:
            parser.error("--evidence requires --chart")
        scope, target = verify_evidence(args.evidence, args.head, args.chart, args.line)
    else:
        scope = detect_scope(args.base, args.head, args.event, force_full=args.force_full)
        if args.chart:
            if args.event != "push":
                raise ValueError("Only exact main push scopes can publish chart coordinates")
            target = require_publish_target(scope, args.chart, args.line)

    if args.output:
        Path(args.output).write_text(json.dumps(scope, sort_keys=True, indent=2) + "\n")
    _write_outputs(args.github_output, scope, target)
    if target is not None:
        print(json.dumps(target, sort_keys=True))
    else:
        print(json.dumps(scope, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
