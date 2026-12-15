#!/usr/bin/env python3
"""Bounded chart-name index for the approved versioned source roots."""
import argparse
import re
from pathlib import Path, PurePosixPath
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHARTS_ROOT = ROOT / "charts"

# Only these source roots are packages. In particular, never recurse into
# packaged dependency caches or vendor trees while resolving chart identities.
# Adding a package requires an explicit role-map entry and matching tests.
ROLE_GROUPS = {
    ("capabilities",): (
        "access", "applications", "autoscaling", "backup",
        "databases", "delivery", "networking",
        "object-storage", "observability", "secrets", "security", "storage",
        "tenants",
    ),
    ("operators",): ("rabbitmq-operator",),
    ("instances",): ("postgresql", "kafka", "rabbitmq"),
    ("agents",): ("telemetry-agent", "telemetry-agent-standalone"),
    ("integrations",): ("cloudflared",),
    ("crds",): ("gateway-crds",),
    ("libraries",): ("helpers",),
    ("compositions",): ("platform-apps",),
    ("generators",): ("gitops-repo",),
}


EXPECTED_NAMES = {
    directory_name
    for directory_names in ROLE_GROUPS.values()
    for directory_name in directory_names
}
EXPECTED_TOP_LEVEL = {group[0] for group in ROLE_GROUPS}

# These exact roots were retired from source-only capability packages. They are
# accepted only when present in an older Git release baseline, never as current
# chart identities or discovery aliases.
RETIRED_BASELINE_CHART_ROOTS = frozenset({
    "charts/capabilities/cache/v9",
    "charts/capabilities/messaging/v0",
    "charts/capabilities/connectivity/v0",
})


def _require_directory(path):
    if path.is_symlink():
        raise ValueError(f"Symlink is not allowed in chart roots: {path}")
    if not path.is_dir():
        raise ValueError(f"Missing chart directory: {path}")


def _directories(path):
    _require_directory(path)
    entries = list(path.iterdir())
    for entry in entries:
        if entry.is_symlink():
            raise ValueError(f"Symlink is not allowed in chart roots: {entry}")
    return {entry.name for entry in entries if entry.is_dir()}


NUMBER = r"(?:0|[1-9][0-9]*)"
STABLE = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def platform_lines(package):
    result = {}
    for major in sorted(_directories(package)):
        if not re.fullmatch(NUMBER, major) or (package / major / 'Chart.yaml').exists():
            raise ValueError(f"Invalid major directory: {package / major}")
        minors = _directories(package / major)
        if not minors:
            raise ValueError(f"Empty major directory: {package / major}")
        for minor in sorted(minors):
            path = package / major / minor
            manifest = path / 'Chart.yaml'
            if not re.fullmatch(NUMBER, minor) or manifest.is_symlink() or not manifest.is_file():
                raise ValueError(f"Invalid platform-apps line: {path}")
            doc = yaml.safe_load(manifest.read_text())
            if (not isinstance(doc, dict) or doc.get('name') != 'platform-apps'
                    or not isinstance(doc.get('version'), str)
                    or not re.fullmatch(rf'{major}\.{minor}\.{NUMBER}', doc['version'])):
                raise ValueError(f"Chart version or name does not match line: {manifest}")
            result[int(major), int(minor)] = path
    if not result or (package / 'Chart.yaml').exists():
        raise ValueError(f"Expected versioned platform-apps lines under {package}")
    return result


def build_index(charts_root=CHARTS_ROOT):
    """Return Chart.yaml name -> package root, validating the bounded layout."""
    charts_root = Path(charts_root)
    _require_directory(charts_root)
    charts_root = charts_root.resolve(strict=True)
    if _directories(charts_root) != EXPECTED_TOP_LEVEL:
        raise ValueError("Unexpected charts/ role roots")

    index = {}
    expected_roots = set()
    for group, names in ROLE_GROUPS.items():
        parent = charts_root.joinpath(*group)
        actual = _directories(parent)
        if actual != set(names):
            raise ValueError(f"Unexpected chart roots under {parent}")
        for directory_name in names:
            package = parent / directory_name
            if directory_name == 'platform-apps':
                lines = platform_lines(package)
                index[directory_name] = lines[max(lines)]
                expected_roots.add(directory_name)
                continue
            streams = _directories(package)
            if len(streams) != 1 or any(not re.fullmatch(r"v(?:0|[1-9][0-9]*)", stream) for stream in streams):
                raise ValueError(f"Expected exactly one major stream under {package}")
            chart_root = package / next(iter(streams))
            if (package / "Chart.yaml").exists():
                raise ValueError(f"Unexpected unversioned chart at {package}")
            _require_directory(chart_root)
            manifest = chart_root / "Chart.yaml"
            if manifest.is_symlink():
                raise ValueError(f"Symlink Chart.yaml is not allowed: {manifest}")
            if not manifest.is_file():
                raise ValueError(f"Missing Chart.yaml: {manifest}")
            document = yaml.safe_load(manifest.read_text())
            if not isinstance(document, dict) or not isinstance(document.get("name"), str):
                raise ValueError(f"Chart.yaml has no valid name: {manifest}")
            name = document["name"]
            if name in index:
                raise ValueError(f"Duplicate chart name: {name}")
            if name not in EXPECTED_NAMES:
                raise ValueError(f"Unknown chart name: {name}")
            version = document.get("version")
            if not isinstance(version, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version) or f"v{version.split('.')[0]}" != chart_root.name:
                raise ValueError(f"Chart version does not match major stream: {manifest}")
            if package.name != name:
                raise ValueError(f"Chart directory basename does not match Chart.yaml name: {manifest}")
            index[name] = chart_root
            expected_roots.add(name)

    if expected_roots != EXPECTED_NAMES:
        raise ValueError("The bounded chart index does not contain exactly the approved chart names")
    return index


def resolve_chart(name, index=None, charts_root=CHARTS_ROOT):
    """Resolve a package by its Chart.yaml name; paths are never accepted as input."""
    if not isinstance(name, str) or name not in EXPECTED_NAMES:
        raise ValueError(f"Unknown chart name: {name!r}")
    index = build_index(charts_root) if index is None else index
    try:
        return index[name]
    except KeyError as exc:
        raise ValueError(f"Unknown chart name: {name!r}") from exc


def resolve_dependency(source_name, repository, dependency_name, index=None, charts_root=CHARTS_ROOT):
    """Resolve one relative file:// edge and require its target's indexed identity."""
    if not isinstance(repository, str) or not repository.startswith("file://"):
        raise ValueError(f"Not a local chart dependency: {repository!r}")
    index = build_index(charts_root) if index is None else index
    source = resolve_chart(source_name, index)
    expected = resolve_chart(dependency_name, index)
    relative = repository[len("file://"):]
    if not relative or relative.startswith("/") or "\\" in relative:
        raise ValueError(f"Invalid relative chart dependency path: {repository!r}")

    root = Path(charts_root).resolve(strict=True)
    candidate = source
    for part in relative.split("/"):
        if part in ("", "."):
            raise ValueError(f"Invalid relative chart dependency path: {repository!r}")
        candidate = candidate.parent if part == ".." else candidate / part
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Chart dependency escapes charts/: {repository!r}") from exc
        if candidate.is_symlink():
            raise ValueError(f"Symlink is not allowed in chart dependency path: {candidate}")

    candidate = candidate.resolve(strict=True)
    if candidate != expected.resolve(strict=True):
        raise ValueError(
            f"Chart dependency {source_name} -> {dependency_name} resolves outside its indexed root"
        )
    return candidate


def baseline_chart_index(entries, read_chart):
    """Index a Git baseline using only the current bounded chart layout.

    Old flat paths and alternate role layouts are not migration aliases. Only
    explicitly retired roots are omitted from the baseline identity map;
    dependency archives below a chart's `charts/` directory are ignored.
    """
    # platform-apps is validated per minor line by platform-release.py.
    entries = [(mode, path) for mode, path in entries
               if not path.startswith('charts/compositions/platform-apps/')]
    package_names = {
        PurePosixPath("charts", *group, name).as_posix(): name
        for group, names in ROLE_GROUPS.items()
        for name in names
    }
    candidates = {}
    for mode, path in entries:
        if mode == "120000" and path.startswith("charts/"):
            raise ValueError(f"Symlink is not allowed in baseline chart tree: {path}")
        if not path.startswith("charts/") or not path.endswith("/Chart.yaml"):
            continue
        manifest = PurePosixPath(path)
        chart_root = manifest.parent
        version_stream = chart_root.name
        package_root = chart_root.parent.as_posix()
        if package_root not in package_names or not re.fullmatch(r"v(?:0|[1-9][0-9]*)", version_stream):
            continue
        candidates[path] = (package_names[package_root], chart_root.as_posix(), version_stream)

    roots = [chart_root for _, chart_root, _ in candidates.values()]
    retired_manifests = {f"{root}/Chart.yaml" for root in RETIRED_BASELINE_CHART_ROOTS}
    retired_dependency_roots = tuple(f"{root}/charts/" for root in RETIRED_BASELINE_CHART_ROOTS)
    result = {}
    for _, path in entries:
        if not path.startswith("charts/") or not path.endswith("/Chart.yaml"):
            continue
        identity = candidates.get(path)
        if identity is None:
            if path in retired_manifests or any(path.startswith(root) for root in retired_dependency_roots):
                continue
            if any(path.startswith(f"{root}/charts/") for root in roots):
                continue
            raise ValueError(f"Unrecognized baseline chart root: {path}")
        expected_name, chart_root, version_stream = identity
        document = read_chart(path)
        name = document.get("name") if isinstance(document, dict) else None
        version = document.get("version") if isinstance(document, dict) else None
        if not isinstance(name, str):
            raise ValueError(f"Chart.yaml has no valid name in baseline: {path}")
        if name != expected_name:
            raise ValueError(f"Chart directory basename does not match Chart.yaml name in baseline: {path}")
        if name in result:
            raise ValueError(f"Duplicate baseline chart name: {name}")
        if (
            not isinstance(version, str)
            or not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version)
            or f"v{version.split('.')[0]}" != version_stream
        ):
            raise ValueError(f"Chart version does not match baseline major stream: {path}")
        result[name] = chart_root
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", help="Chart.yaml name, not a path")
    parser.add_argument("--list", action="store_true", help="List indexed chart names and paths")
    parser.add_argument("--line", help="Explicit platform-apps source line (X/Y)")
    parser.add_argument("--platform-lines", action="store_true", help="List every supported platform-apps path")
    args = parser.parse_args(argv)
    index = build_index()
    if args.platform_lines or args.line is not None:
        lines = platform_lines(index['platform-apps'].parent.parent)
        if args.platform_lines and not (args.name or args.list or args.line is not None):
            for key in sorted(lines):
                print(lines[key].relative_to(ROOT).as_posix())
            return 0
        if args.name == 'platform-apps' and not (args.platform_lines or args.list) and re.fullmatch(rf'{NUMBER}/{NUMBER}', args.line or ''):
            key = tuple(map(int, args.line.split('/')))
            if key in lines:
                print(lines[key].relative_to(ROOT).as_posix())
                return 0
        parser.error('Select a supported platform-apps line or use --platform-lines alone')
    if args.list:
        if args.name:
            parser.error("--list cannot be combined with a chart name")
        for name in sorted(index):
            print(f"{name}\t{index[name].relative_to(ROOT).as_posix()}")
        return 0
    if not args.name:
        parser.error("provide a Chart.yaml name or --list")
    print(resolve_chart(args.name, index).relative_to(ROOT).as_posix())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
