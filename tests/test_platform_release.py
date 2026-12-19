import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
release = importlib.import_module('platform-release')
renovate_release = importlib.import_module('renovate_platform_release')


class PlatformReleaseTests(unittest.TestCase):
    versions = {(0, 1): (0, 1, 7), (0, 9): (0, 9, 3), (0, 10): (0, 10, 4), (1, 0): (1, 0, 2)}

    def test_promote_latest_numerically_and_patch_any_line(self):
        for line, current in self.versions.items():
            self.assertEqual(release.candidate(self.versions, 'patch', line), ((*line, current[2] + 1), line))
        self.assertEqual(release.candidate(self.versions, 'minor', (0,)), ((0, 11, 0), (0, 10)))
        self.assertEqual(release.candidate(self.versions, 'major'), ((2, 0, 0), (1, 0)))

    def test_ci_rejects_stale_candidate_and_dropped_line(self):
        patch = {**self.versions, (0, 1): (0, 1, 8)}
        release.check_transition(self.versions, patch, {(0, 1)})
        with self.assertRaisesRegex(ValueError, '0.1.9'):
            release.check_transition(patch, patch, {(0, 1)})
        with self.assertRaisesRegex(ValueError, 'cannot be removed'):
            release.check_transition(self.versions, {(1, 0): (1, 0, 2)}, set())
        with self.assertRaisesRegex(ValueError, '0.11.0'):
            release.check_transition(self.versions, {**self.versions, (0, 12): (0, 12, 0)}, set())

    def test_release_notes_are_deterministic_and_fail_closed(self):
        section = '## platform-apps 0.1.8\n\n- Synthetic fix\n'
        self.assertEqual(release.release_notes(section + '\n## Other\nOther', (0, 1, 8)),
                         '# platform-apps 0.1.8\n\n- Synthetic fix\n')
        for bad in ('', '## platform-apps 0.1.8\n', section + section):
            with self.assertRaises(ValueError):
                release.release_notes(bad, (0, 1, 8))

    def replay_initial_history(self, patches=(0, 1), *, parents='c2 c1', merge_diff=b'',
                               stale_note=False, rewrite=False):
        line = (0, 1)
        initial = '## platform-apps 0.1.0\n\n- Initial release\n'
        latest = f'## platform-apps 0.1.{patches[1]}\n\n- Patch release\n'
        notes = {
            'c1': initial,
            'c2': (initial.replace('Initial release', 'Rewritten release') if rewrite else initial)
            + '\n' + latest,
        }
        snapshots = {}
        for commit, number in zip(('c1', 'c2'), patches):
            version = (*line, number)
            snapshots[commit] = ({line: version}, {line: {
                'Chart.yaml': f'name: platform-apps\nversion: {release.text(version)}\n'.encode(),
                'values.yaml': commit.encode(),
            }})

        def fake_git(*args):
            if args[0] == 'rev-list':
                return {'HEAD': parents, 'c2': 'c2 c1', 'c1': 'c1 base'}.get(args[-1], args[-1]).encode()
            if args[0] == 'diff':
                return merge_diff
            if args[0] == 'ls-tree':
                return b'100644 blob note' if not stale_note or args[2] != 'c1' else b''
            commit, path = args[1].split(':', 1)
            if path == 'CHANGELOG.md':
                return notes[commit].encode()
            version = tuple(map(int, Path(path).stem.split('.')))
            return release.release_notes(notes[commit], version).encode()

        with patch.object(release, 'git', side_effect=fake_git), patch.object(
            release, 'snapshot', side_effect=snapshots.__getitem__
        ):
            return release.bootstrap_baseline('base')

    def replay_prepared_initial_history(self, *, terminal_preparation=False, target_patch=2,
                                        stale_note=False, drop_line=False, historical_rewrite=False):
        line = (0, 1)
        initial = '## platform-apps 0.1.0\n\n- Initial release\n'
        first_patch = initial + '\n## platform-apps 0.1.1\n\n- Patch release\n'
        final_history = first_patch + f'\n## platform-apps 0.1.{target_patch}\n\n- Prepared release\n'
        history = {'c1': initial, 'c2': first_patch, 'prep': first_patch}
        if historical_rewrite:
            history['prep'] = first_patch.replace('Patch release', 'Rewritten release')
        snapshots = {
            'c1': ({line: (0, 1, 0)}, {line: {
                'Chart.yaml': b'name: platform-apps\nversion: 0.1.0\n',
                'values.yaml': b'initial-source',
            }}),
            'c2': ({line: (0, 1, 1)}, {line: {
                'Chart.yaml': b'name: platform-apps\nversion: 0.1.1\n',
                'values.yaml': b'released-0.1.1-source',
            }}),
            'prep': ({line: (0, 1, 1)}, {line: {
                'Chart.yaml': b'name: platform-apps\nversion: 0.1.1\n',
                'values.yaml': b'prepared-0.1.2-source',
            }}),
        }
        released_by_commit = {
            'c1': {(0, 1, 0)},
            'c2': {(0, 1, 0), (0, 1, 1)},
            'prep': {(0, 1, 0), (0, 1, 1)},
        }
        parents = {'c1': 'c1 base', 'c2': 'c2 c1', 'prep': 'prep c2'}
        head = 'prep'
        if not terminal_preparation:
            head = 'c3'
            parents['c3'] = 'c3 prep'
            if drop_line:
                snapshots['c3'] = ({}, {})
                history['c3'] = first_patch
                released_by_commit['c3'] = {(0, 1, 0), (0, 1, 1)}
            else:
                version = (0, 1, target_patch)
                snapshots['c3'] = ({line: version}, {line: {
                    'Chart.yaml': f'name: platform-apps\nversion: {release.text(version)}\n'.encode(),
                    'values.yaml': b'prepared-0.1.2-source',
                }})
                history['c3'] = final_history
                released_by_commit['c3'] = {(0, 1, 0), (0, 1, 1), version}

        def fake_git(*args):
            if args[0] == 'rev-list':
                return {'HEAD': parents[head], **parents}.get(args[-1], args[-1]).encode()
            if args[0] == 'diff':
                return b''
            if args[0] == 'ls-tree':
                commit = args[2]
                version = tuple(map(int, Path(args[-1]).stem.split('.')))
                return b'100644 blob note' if version in released_by_commit[commit] else b''
            commit, path = args[1].split(':', 1)
            if path == 'CHANGELOG.md':
                return history[commit].encode()
            version = tuple(map(int, Path(path).stem.split('.')))
            if stale_note and commit == 'c3' and version == (0, 1, 2):
                return b'# platform-apps 0.1.2\n\n- Stale note\n'
            return release.release_notes(history[commit], version).encode()

        with patch.object(release, 'git', side_effect=fake_git), patch.object(
            release, 'snapshot', side_effect=snapshots.__getitem__
        ):
            return release.bootstrap_baseline('base')

    def test_initial_history_replays_before_current_candidate(self):
        for parents in ('c2 c1', 'merge base c2'):
            with self.subTest(parents=parents):
                versions, _, _, released = self.replay_initial_history(parents=parents)
                self.assertEqual(versions, {(0, 1): (0, 1, 1)})
                self.assertEqual(released, {(0, 1, 0), (0, 1, 1)})
                release.check_transition(versions, {(0, 1): (0, 1, 2)}, {(0, 1)})
                with self.assertRaisesRegex(ValueError, '0.1.2'):
                    release.check_transition(versions, {(0, 1): (0, 1, 3)}, {(0, 1)})

    def test_initial_history_allows_same_version_preparation_before_matching_release(self):
        versions, baseline, _, released = self.replay_prepared_initial_history()
        self.assertEqual(versions, {(0, 1): (0, 1, 2)})
        self.assertEqual(baseline[(0, 1)]['values.yaml'], b'prepared-0.1.2-source')
        self.assertEqual(released, {(0, 1, 0), (0, 1, 1), (0, 1, 2)})
        release.check_transition(versions, {(0, 1): (0, 1, 3)}, {(0, 1)})
        with self.assertRaisesRegex(ValueError, '0.1.3'):
            release.check_transition(versions, {(0, 1): (0, 1, 4)}, {(0, 1)})

    def test_terminal_same_version_preparation_remains_pending_for_candidate_check(self):
        versions, baseline, _, _ = self.replay_prepared_initial_history(terminal_preparation=True)
        self.assertEqual(versions, {(0, 1): (0, 1, 1)})
        self.assertEqual(baseline[(0, 1)]['values.yaml'], b'released-0.1.1-source')
        with self.assertRaisesRegex(ValueError, 'must have version 0.1.2'):
            release.check_transition(versions, versions, {(0, 1)})
        release.check_transition(versions, {(0, 1): (0, 1, 2)}, {(0, 1)})

    def test_prepared_initial_history_rejects_skips_stale_notes_and_dropped_lines(self):
        cases = (
            ({'target_patch': 3}, 'must have version 0.1.2'),
            ({'stale_note': True}, 'missing or stale committed release note'),
            ({'drop_line': True}, 'Supported source lines cannot be removed'),
            ({'historical_rewrite': True}, 'Cannot rewrite release history'),
        )
        for options, message in cases:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                self.replay_prepared_initial_history(**options)

    def test_initial_history_rejects_unverified_transitions(self):
        for options, message in (
            ({'patches': (1, 2)}, 'First platform-apps release must be 0.1.0'),
            ({'patches': (0, 2)}, 'must have version 0.1.1'),
            ({'stale_note': True}, 'missing or stale committed release note'),
            ({'rewrite': True}, 'Cannot rewrite release history'),
            ({'parents': 'merge base c2', 'merge_diff': b'changed'}, 'must be linear'),
            ({'parents': 'other'}, 'must be linear'),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                self.replay_initial_history(**options)

    def test_native_ranges_and_unreviewed_bundles_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'exact stable versions'):
                release.check_inputs(Path(tmp), {'Chart.yaml': b'dependencies: [{version: ">=1.0.0"}]'})

    def test_workflows_gate_packaging_and_validate_all_lines(self):
        workflows = ROOT / '.github/workflows'
        ci = yaml.safe_load((workflows / 'ci.yaml').read_text())
        steps = ci['jobs']['platform-release']['steps']
        ci_runs = '\n'.join(step.get('run', '') for step in steps)
        self.assertIn('platform-release.py --check --base', ci_runs)
        self.assertIn('--platform-lines', ci_runs)
        self.assertIn('tests/ci-platform-apps.sh "$line"', ci_runs)
        publish = yaml.safe_load((workflows / 'publish.yaml').read_text())
        verify_runs = '\n'.join(step.get('run', '') for step in publish['jobs']['verify']['steps'])
        self.assertLess(verify_runs.index('platform-release.py --check'), verify_runs.index('helm package'))

    def test_renovate_preparation_uses_only_single_versioned_semver_pin_updates(self):
        path = 'charts/compositions/platform-apps/0/1/production/otel.yaml'
        patch = renovate_release.make_plan([{
            'packageFile': path,
            'depName': 'opentelemetry-collector',
            'updateType': 'patch',
            'currentValue': '0.120.0',
            'newValue': '0.120.1',
        }])
        self.assertEqual((patch.kind, patch.line), ('patch', (0, 1)))
        self.assertEqual(patch.summary, 'Renovate updated opentelemetry-collector from 0.120.0 to 0.120.1')

        minor = renovate_release.make_plan([{
            'packageFile': path,
            'depName': 'opentelemetry-collector',
            'updateType': 'minor',
            'currentValue': '0.120.1',
            'newValue': '0.121.0',
        }])
        major = renovate_release.make_plan([{
            'packageFile': path,
            'depName': 'opentelemetry-collector',
            'updateType': 'major',
            'currentValue': '0.121.0',
            'newValue': '1.0.0',
        }])
        self.assertEqual((minor.kind, major.kind), ('minor', 'major'))

        # Consumer inventory and digest-only updates do not invent a chart release.
        self.assertIsNone(renovate_release.make_plan([{
            'packageFile': 'production/platform-apps/otel.yaml',
            'depName': 'opentelemetry-collector',
            'updateType': 'patch',
            'currentValue': '0.120.0',
            'newValue': '0.120.1',
        }]))
        self.assertIsNone(renovate_release.make_plan([{
            'packageFile': path,
            'depName': 'opentelemetry-collector',
            'updateType': 'digest',
        }]))

    def test_renovate_preparation_fails_closed_for_groups_and_unmatched_semver(self):
        pin = {
            'packageFile': 'charts/compositions/platform-apps/0/1/production/otel.yaml',
            'depName': 'opentelemetry-collector',
            'updateType': 'patch',
            'currentValue': '0.120.0',
            'newValue': '0.121.0',
        }
        with self.assertRaisesRegex(ValueError, 'one Renovate pin update'):
            renovate_release.make_plan([pin, {**pin, 'packageFile': 'ci/versions.conf'}])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            renovate_release.make_plan([pin])
        plan = renovate_release.make_plan([{**pin, 'newValue': '0.120.1'}])
        before = b'version: 0.120.0\n'
        after = b'version: 0.120.1\n'
        renovate_release.verify_pin_change(before, after, plan)
        with self.assertRaisesRegex(ValueError, 'exactly one Renovate version replacement'):
            renovate_release.verify_pin_change(before, b'version: 0.120.1\nextra: true\n', plan)

        config = (ROOT / 'renovate.json5').read_text()
        self.assertIn('"dataFileTemplate": "{{{toJSON upgrades}}}"', config)
        self.assertIn('scripts/renovate_platform_release.py --data-file', config)
        self.assertIn('charts/compositions/platform-apps/*/*/**', config)
