#!/usr/bin/env python3
"""Maintain the source-only package catalog from the bounded Helm roots."""
import argparse
import sys

import yaml

from chart_paths import ROOT, build_index, platform_lines


def outputs():
    # Upstream entries are catalog-only: never add them to the local publish index.
    harbor = {
        'apiVersion': 'v1',
        'kind': 'Package',
        'metadata': {'name': 'harbor', 'version': '1.19.4'},
        'spec': {
            'upstream': {'repository': 'https://helm.goharbor.io', 'chart': 'harbor', 'appVersion': '2.15.4'},
            'valuesPresets': ['catalog/upstream/harbor/v2/values.yaml'],
            'kubeVersion': '>=1.34.0-0 <1.37.0-0',
            'optIn': True,
            'sourceOnly': True,
        },
    }
    result = {ROOT / 'catalog/upstream/harbor/v2/package.yaml': yaml.safe_dump(harbor, sort_keys=False)}
    index = build_index()
    charts = [(name, path) for name, path in index.items() if name != 'platform-apps']
    charts += [('platform-apps', line) for line in platform_lines(index['platform-apps'].parent.parent).values()]
    for name, chart in charts:
        version = yaml.safe_load((chart / 'Chart.yaml').read_text())['version']
        path = chart.relative_to(ROOT)
        record = {
            'apiVersion': 'v1',
            'kind': 'Package',
            'metadata': {'name': name, 'version': version},
            'spec': {'chartPath': path.as_posix(), 'status': 'unpublished', 'sourceOnly': True},
        }
        result[ROOT.joinpath('catalog', *path.parts[1:], 'package.yaml')] = yaml.safe_dump(record, sort_keys=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    expected = outputs()
    catalog = ROOT / 'catalog'
    if catalog.is_symlink() or any(p.is_symlink() for p in catalog.rglob('*')):
        sys.exit('Symlinks are not allowed in catalog/')
    for text in expected.values():
        for preset in yaml.safe_load(text)['spec'].get('valuesPresets', []):
            path = ROOT / preset
            if not path.is_file() or not isinstance(yaml.safe_load(path.read_text()), dict):
                sys.exit(f'Missing or invalid upstream values preset: {preset}')
    unexpected = set(catalog.rglob('package.yaml')) - expected.keys()
    if unexpected:
        sys.exit('Unexpected package records: ' + ', '.join(str(p.relative_to(ROOT)) for p in sorted(unexpected)))
    for path, text in expected.items():
        if args.check:
            if not path.is_file() or path.read_text() != text:
                sys.exit(f'Stale package record: {path.relative_to(ROOT)}; run scripts/sync-catalog.py')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)


if __name__ == '__main__':
    main()
