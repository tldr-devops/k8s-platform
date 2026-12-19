#!/usr/bin/env python3
"""Prepare or verify platform-apps release candidates without publishing."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml
from chart_paths import NUMBER, ROOT, STABLE, platform_lines

PACKAGE = Path('charts/compositions/platform-apps')
NOTES = Path('release-notes/platform-apps')
INITIAL = (0, 1, 0)
HEADING = re.compile(rf'^## platform-apps ({STABLE})$', re.M)


def text(version):
    return '.'.join(map(str, version))


def candidate(versions, kind, line=None):
    if kind == 'patch' and line in versions:
        return (*line, versions[line][2] + 1), line
    if kind == 'minor' and line is not None and len(line) == 1:
        source = max(key for key in versions if key[0] == line[0])
        return (source[0], source[1] + 1, 0), source
    if kind == 'major' and line is None:
        source = max(versions)
        return (source[0] + 1, 0, 0), source
    raise ValueError('Use patch --line X/Y, minor --line X, or major without --line')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def manifest_version(raw):
    doc = yaml.safe_load(raw)
    version = doc.get('version')
    if doc.get('name') != 'platform-apps' or not isinstance(version, str) or not re.fullmatch(STABLE, version):
        raise ValueError('Invalid platform-apps manifest')
    return tuple(map(int, version.split('.')))


def snapshot(base):
    files = {}
    for record in git('ls-tree', '-r', '-z', base, '--', str(PACKAGE)).split(b'\0'):
        if not record:
            continue
        header, path = record.decode().split('\t', 1)
        relative = Path(path).relative_to(PACKAGE)
        if header.split()[0] not in ('100644', '100755'):
            raise ValueError(f'Unsupported baseline tree entry: {path}')
        if len(relative.parts) < 3 or any(not re.fullmatch(NUMBER, x) for x in relative.parts[:2]):
            raise ValueError(f'Unexpected baseline line: {path}')
        key = tuple(map(int, relative.parts[:2]))
        files.setdefault(key, {})[Path(*relative.parts[2:]).as_posix()] = git('show', f'{base}:{path}')
    versions = {key: manifest_version(contents['Chart.yaml']) for key, contents in files.items()}
    if any(key != version[:2] for key, version in versions.items()):
        raise ValueError('Baseline line/version mismatch')
    return versions, files


def source_files(path):
    files = {}
    for item in path.rglob('*'):
        if item.is_symlink():
            raise ValueError(f'Symlink in chart source: {item}')
        relative = item.relative_to(path)
        if item.is_file() and relative.parts[0] != 'charts':
            files[relative.as_posix()] = item.read_bytes()
    return files


def release_notes(changelog, version):
    label = text(version)
    matches = [m for m in HEADING.finditer(changelog) if m[1] == label]
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one CHANGELOG section for platform-apps {label}')
    body = re.split(r'^## ', changelog[matches[0].end():], maxsplit=1, flags=re.M)[0].strip()
    if not body:
        raise ValueError(f'Empty CHANGELOG section for platform-apps {label}')
    return f'# platform-apps {label}\n\n{body}\n'


def check_transition(old, new, changed):
    if old.keys() - new.keys():
        raise ValueError('Supported source lines cannot be removed by promotion')
    if not old:
        if list(new.values()) != [INITIAL]:
            raise ValueError(f'First platform-apps release must be {text(INITIAL)}')
        return
    added = new.keys() - old.keys()
    if len(added) > 1:
        raise ValueError('Prepare at most one new line per PR')
    for key in sorted(added):
        expected, _ = candidate(old, 'minor', key[:1]) if any(k[0] == key[0] for k in old) else candidate(old, 'major')
        if new[key] != expected:
            raise ValueError(f'New line must start at {text(expected)}')
    for key in sorted(old):
        expected = candidate(old, 'patch', key)[0] if key in changed else old[key]
        if new[key] != expected:
            raise ValueError(f'Line {key} must have version {text(expected)}')


def check_inputs(path, files, *, committed=False):
    chart = yaml.safe_load(files['Chart.yaml'])
    for dep in chart.get('dependencies', []):
        if not isinstance(dep.get('version'), str) or not re.fullmatch(STABLE, dep['version']):
            raise ValueError(f'{path}: dependencies must use exact stable versions')
    if chart.get('dependencies'):
        raise ValueError(f'{path}: native dependencies require explicit multi-line build and lock support before adoption')
    bundled = any(name.startswith('charts/') for name in files) if committed else any((path / 'charts').glob('*'))
    if bundled:
        raise ValueError(f'{path}: unexpected bundled dependencies')


def preserve_history(history, previous):
    for label in HEADING.findall(previous):
        version = tuple(map(int, label.split('.')))
        if release_notes(history, version) != release_notes(previous, version):
            raise ValueError(f'Cannot rewrite release history for platform-apps {label}')


def bootstrap_baseline(base):
    """Replay committed initial-line history; never infer releases from notes alone."""
    head, *parents = git('rev-list', '--parents', '-1', 'HEAD').decode().split()
    # CI can check a PR merge tree. Use its topic parent only when the merge
    # itself did not change any of the release evidence relative to that parent.
    if len(parents) == 2 and parents[0] == base and not git(
        'diff', '--name-only', parents[1], head, '--', str(PACKAGE), str(NOTES), 'CHANGELOG.md'
    ):
        head = parents[1]
    commits = []
    while head != base:
        commit, *parents = git('rev-list', '--parents', '-1', head).decode().split()
        if len(parents) != 1:
            raise ValueError('Initial platform-apps history must be linear from the target base')
        commits.append(commit)
        head = parents[0]

    old, baseline, previous = {}, {}, ''
    released = set()
    for commit in reversed(commits):
        versions, sources = snapshot(commit)
        if not old and not versions:
            continue
        if versions.keys() - {INITIAL[:2]}:
            raise ValueError('Initial platform-apps history must contain only the initial line')
        changed = {key for key in sources if sources[key] != baseline.get(key)}
        if old and versions == old:
            # Historical commits may prepare the next source version while the
            # chart coordinate stays unchanged. Keep those changes pending
            # against the last released snapshot; the final candidate check
            # must still consume them with the exact next version.
            check_transition(old, versions, set())
        else:
            check_transition(old, versions, changed)
            old, baseline = versions, sources
        for key, files in sources.items():
            check_inputs(f'{commit}:{PACKAGE}/{key[0]}/{key[1]}', files, committed=True)
        history = git('show', f'{commit}:CHANGELOG.md').decode()
        preserve_history(history, previous)
        released.update(versions.values())
        if set(HEADING.findall(history)) != {text(version) for version in released}:
            raise ValueError(f'{commit}: changelog does not match verified initial releases')
        for version in released:
            note = NOTES / f'{text(version)}.md'
            entry = git('ls-tree', '-r', commit, '--', str(note)).split()
            if not entry or entry[0] not in (b'100644', b'100755') or git(
                'show', f'{commit}:{note}'
            ) != release_notes(history, version).encode():
                raise ValueError(f'{commit}: missing or stale committed release note: {note}')
        previous = history
    return old, baseline, previous, released


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--check', action='store_true')
    modes.add_argument('--prepare', choices=['patch', 'minor', 'major'])
    modes.add_argument('--generate-notes', action='store_true')
    parser.add_argument('--base', help='Current target branch commit (required for preparation and PR validation)')
    parser.add_argument('--line', help='X/Y for patch, X for minor; omit for major')
    parser.add_argument('--summary', help='Reviewed single-line change summary for the changelog')
    args = parser.parse_args()
    package = ROOT / PACKAGE
    paths = platform_lines(package)
    sources = {key: source_files(path) for key, path in paths.items()}
    versions = {key: manifest_version(files['Chart.yaml']) for key, files in sources.items()}
    for key, files in sources.items():
        check_inputs(paths[key], files)
    changelog = ROOT / 'CHANGELOG.md'
    history = changelog.read_text()
    generated = {}
    documented = {tuple(map(int, label.split('.'))) for label in HEADING.findall(history)}
    for version in sorted(documented | set(versions.values())):
        note = ROOT / NOTES / f'{text(version)}.md'
        generated[note] = release_notes(history, version)
    if any(path.is_symlink() for path in (ROOT / 'release-notes', ROOT / NOTES, *generated)):
        raise ValueError('Symlinks are not allowed in platform-apps release notes')
    if args.generate_notes:
        for note, contents in generated.items():
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(contents)
        return
    for note, contents in generated.items():
        if not note.is_file() or note.read_text() != contents:
            raise ValueError(f'Missing or stale generated release notes: {note}')

    if args.base:
        base = git('rev-parse', '--verify', '--end-of-options', f'{args.base}^{{commit}}').decode().strip()
        old, baseline = snapshot(base)
        if old:
            previous_history = git('show', f'{base}:CHANGELOG.md').decode()
            preserve_history(history, previous_history)
        elif args.check:
            old, baseline, previous_history, released = bootstrap_baseline(base)
            preserve_history(history, previous_history)
            if documented != released | set(versions.values()):
                raise ValueError('Changelog does not match verified initial releases and current candidates')
    if args.check:
        if args.base:
            changed = {key for key in sources if sources[key] != baseline.get(key)}
            check_transition(old, versions, changed)
        return

    if not args.base or not args.summary or not args.summary.strip() or len(args.summary.splitlines()) != 1:
        parser.error('preparation requires --base and a nonempty one-line --summary')
    if args.line and not re.fullmatch(rf'{NUMBER}(?:/{NUMBER})?', args.line):
        parser.error('line must be X or X/Y')
    if old != versions:
        raise ValueError('Source coordinates differ from the target baseline; rebase or finish the pending candidate')
    line = tuple(map(int, args.line.split('/'))) if args.line else None
    new, source = candidate(old, args.prepare, line)
    label = text(new)
    dest = package / str(new[0]) / str(new[1])
    note = ROOT / NOTES / f'{label}.md'
    if note.exists() or note.is_symlink() or label in HEADING.findall(history) or (dest.exists() and dest != paths[source]):
        raise ValueError(f'Release candidate collision: {label}')
    if args.prepare != 'patch':
        if sources[source] != baseline[source]:
            raise ValueError('Prepare the new line from an unchanged latest source; edit the new line afterward')
        shutil.copytree(paths[source], dest)
    document = yaml.safe_load(sources[source]['Chart.yaml'])
    document['version'] = label
    (dest / 'Chart.yaml').write_text(yaml.safe_dump(document, sort_keys=False))
    history = history.rstrip() + f'\n\n## platform-apps {label}\n\n- {args.summary.strip()}\n'
    changelog.write_text(history)
    note.write_text(release_notes(history, new))
    print(f'Prepared platform-apps {label}; review the chart, changelog, and release-note diff')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        sys.exit(str(exc))
