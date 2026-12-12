import importlib
from pathlib import Path
import sys
import tempfile
import unittest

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
            renovate_release.make_plan([pin, {**pin, 'packageFile': 'ci/versions.env'}])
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
