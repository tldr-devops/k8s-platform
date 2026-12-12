#!/usr/bin/env python3
"""Prepare one platform-apps release from a Renovate SemVer pin update."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

from chart_paths import NUMBER, ROOT, platform_lines


PACKAGE = ROOT / 'charts/compositions/platform-apps'
BASE = 'origin/main'
PIN_FILE = re.compile(
    rf'^charts/compositions/platform-apps/(?P<major>{NUMBER})/'
    rf'(?P<minor>{NUMBER})/production/.+\.ya?ml$'
)
STABLE_VERSION = re.compile(r'^(?:v)?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')
SAFE_DEP_NAME = re.compile(r'^[A-Za-z0-9@._/:+-]{1,160}$')
UPDATE_TYPES = {'patch', 'minor', 'major'}


@dataclass(frozen=True)
class ReleasePlan:
    kind: str
    line: tuple
    package_file: str
    dependency: str
    current_value: str
    new_value: str

    @property
    def summary(self):
        return (f'Renovate updated {self.dependency} from '
                f'{self.current_value} to {self.new_value}')


def stable_version(value):
    if not isinstance(value, str):
        raise ValueError('Renovate did not provide a stable SemVer pin')
    match = STABLE_VERSION.fullmatch(value)
    if not match:
        raise ValueError('Renovate pin values must be exact stable SemVer versions')
    return tuple(map(int, match.groups()))


def make_plan(upgrades):
    if not isinstance(upgrades, list):
        raise ValueError('Renovate update data must be a JSON array')
    relevant = []
    for update in upgrades:
        if not isinstance(update, dict):
            raise ValueError('Renovate update data contains a non-object entry')
        package_file = update.get('packageFile')
        if isinstance(package_file, str):
            match = PIN_FILE.fullmatch(package_file)
            if match:
                relevant.append((update, match))
    if not relevant:
        return None
    if len(upgrades) != 1 or len(relevant) != 1:
        raise ValueError('Prepare platform-apps from one Renovate pin update per branch')

    update, match = relevant[0]
    kind = update.get('updateType')
    if not isinstance(kind, str) or kind not in UPDATE_TYPES:
        # Digests, replacements, pins and non-SemVer updates need the manual
        # release decision documented in release-and-security-updates.md.
        return None
    current_value = update.get('currentValue')
    new_value = update.get('newValue')
    current = stable_version(current_value)
    new = stable_version(new_value)
    if new <= current:
        raise ValueError('Renovate update is not an increasing SemVer version')
    actual_type = ('major' if new[0] != current[0] else
                   'minor' if new[1] != current[1] else 'patch')
    if actual_type != kind:
        raise ValueError('Renovate updateType does not match the exact SemVer change')

    dependency = update.get('depName')
    if not isinstance(dependency, str) or not SAFE_DEP_NAME.fullmatch(dependency):
        raise ValueError('Renovate dependency name is not suitable for a release summary')
    return ReleasePlan(
        kind=kind,
        line=(int(match['major']), int(match['minor'])),
        package_file=update['packageFile'],
        dependency=dependency,
        current_value=current_value,
        new_value=new_value,
    )


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def safe_package_file(package_file):
    relative = PurePosixPath(package_file)
    if relative.is_absolute() or '..' in relative.parts or '\\' in package_file:
        raise ValueError('Unsafe Renovate package file path')
    target = ROOT.joinpath(*relative.parts)
    current = ROOT
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink in Renovate package file path')
    if not target.is_file():
        raise ValueError('Renovate package file is missing from the working tree')
    return target


def verify_pin_change(before, after, plan):
    old = plan.current_value.encode()
    new = plan.new_value.encode()
    if before.count(old) != 1 or after != before.replace(old, new, 1):
        raise ValueError('Expected exactly one Renovate version replacement in the pin file')


def prepare(plan):
    base = git('rev-parse', '--verify', '--end-of-options', f'{BASE}^{{commit}}').decode().strip()
    target = safe_package_file(plan.package_file)
    before = git('show', f'{base}:{plan.package_file}')
    updated = target.read_bytes()
    verify_pin_change(before, updated, plan)

    existing_lines = platform_lines(PACKAGE)
    if plan.line not in existing_lines:
        raise ValueError('Renovate pin does not belong to an existing platform-apps line')
    if plan.kind == 'minor':
        latest_in_major = max(key for key in existing_lines if key[0] == plan.line[0])
        if plan.line != latest_in_major:
            raise ValueError('Minor preparation requires the latest line of that major')
    elif plan.kind == 'major' and plan.line != max(existing_lines):
        raise ValueError('Major preparation requires a pin in the latest platform-apps line')

    command = [
        sys.executable,
        str(ROOT / 'scripts/platform-release.py'),
        '--base', BASE,
        '--prepare', plan.kind,
        '--summary', plan.summary,
    ]
    if plan.kind == 'patch':
        command.extend(['--line', f'{plan.line[0]}/{plan.line[1]}'])
    elif plan.kind == 'minor':
        command.extend(['--line', str(plan.line[0])])

    destination = target
    if plan.kind in {'minor', 'major'}:
        # The source line remains unchanged for a new minor/major line. Prepare
        # from its baseline copy, then move Renovate's exact pin edit to the new
        # line; no dependency value is synthesized here.
        target.write_bytes(before)
        try:
            subprocess.run(command, cwd=ROOT, check=True)
            new_lines = platform_lines(PACKAGE)
            added = set(new_lines) - set(existing_lines)
            if len(added) != 1:
                raise ValueError('Release preparation did not add exactly one source line')
            new_line = added.pop()
            relative = PurePosixPath(plan.package_file).relative_to(
                PurePosixPath('charts/compositions/platform-apps') /
                str(plan.line[0]) / str(plan.line[1])
            )
            destination = new_lines[new_line].joinpath(*relative.parts)
            if destination.is_symlink() or not destination.is_file():
                raise ValueError('Prepared source line does not contain the Renovate pin file')
            destination.write_bytes(updated)
        except Exception:
            target.write_bytes(updated)
            raise
    else:
        subprocess.run(command, cwd=ROOT, check=True)

    subprocess.run([sys.executable, str(ROOT / 'scripts/sync-catalog.py')], cwd=ROOT, check=True)
    subprocess.run([
        sys.executable,
        str(ROOT / 'scripts/platform-release.py'),
        '--check', '--base', BASE,
    ], cwd=ROOT, check=True)
    subprocess.run([
        sys.executable, str(ROOT / 'scripts/sync-catalog.py'), '--check',
    ], cwd=ROOT, check=True)
    print(f'Prepared platform-apps {plan.kind} candidate from Renovate pin update')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-file', required=True, help='Renovate post-upgrade JSON data file')
    args = parser.parse_args()
    updates = json.loads(Path(args.data_file).read_text())
    plan = make_plan(updates)
    if plan is None:
        print('No supported platform-apps SemVer pin update; no release candidate prepared')
        return
    prepare(plan)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        sys.exit(str(exc))
