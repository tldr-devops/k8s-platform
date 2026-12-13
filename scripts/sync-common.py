#!/usr/bin/env python3
"""Build-time copy of the documented common contract. Never used during deployment."""
import argparse
import json
from pathlib import Path
import sys
import yaml
from chart_paths import build_index

ROOT = Path(__file__).resolve().parents[1]

def outputs():
    contracts = ROOT / 'scripts/contracts'
    common = yaml.safe_load((contracts / 'global.values.yaml').read_text())['global']
    schema = json.loads((contracts / 'global.schema.json').read_text())
    schema.pop('$schema', None)
    result = {}
    for chart_name, chart in sorted(build_index((ROOT / 'charts')).items()):
        path = chart / 'values.yaml'
        if not path.exists() or chart_name in ('rabbitmq-operator', 'gateway-crds', 'gitops-repo'):
            continue
        values = yaml.safe_load(path.read_text())
        values['global'] = common
        result[path] = yaml.safe_dump(values, sort_keys=False)
        path = chart / 'values.schema.json'
        if path.exists():
            body = json.loads(path.read_text())
            body.setdefault('properties', {})['global'] = schema
            result[path] = json.dumps(body, indent=2) + '\n'
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    stale = []
    for path, data in outputs().items():
        if args.check:
            if path.read_text() != data:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.write_text(data)
    if stale:
        sys.exit('Run scripts/sync-common.py: ' + ', '.join(stale))

if __name__ == '__main__':
    main()
