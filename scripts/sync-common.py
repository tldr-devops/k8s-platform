#!/usr/bin/env python3
"""Project the packaged GitOps global contract into explicit chart consumers.

This is build-time generation only. gitops-repo owns the canonical defaults and
schema; platform-apps consumes the full contract, while workload charts receive
only fields read by their own templates and local helpers.
"""
import argparse
import copy
import json
from pathlib import Path
import sys
import yaml
from chart_paths import build_index

ROOT = Path(__file__).resolve().parents[1]
GLOBAL_REF = {'$ref': '#/definitions/globalContract'}
DNS_NAME = r'^[a-z0-9]([-a-z0-9]*[a-z0-9])?$'

# Paths are deliberately chart-specific, including fields read through the
# shared helpers library. Unknown global keys remain schema-compatible but are
# not copied into a chart's defaults or a platform-apps upstream projection.
GLOBAL_PATHS = {
    'access': [
        ('platform', 'identity', 'enabled'),
        ('platform', 'identity', 'namespace'),
        ('platform', 'identity', 'baseURL'),
        ('platform', 'identity', 'issuerURL'),
        ('platform', 'identity', 'argocd', 'url'),
        ('platform', 'identity', 'argocd', 'clientId'),
        ('platform', 'identity', 'argocd', 'applicationSlug'),
        ('platform', 'identity', 'argocd', 'adminsGroup'),
        ('platform', 'identity', 'argocd', 'viewersGroup'),
        ('platform', 'network', 'gateways', 'private', 'driver'),
    ],
    'applications': [
        ('platform', 'security', 'userNamespaces', 'enabled'),
        ('platform', 'scheduling', 'runtimeClassName'),
        ('platform', 'scheduling', 'nodeSelector'),
    ],
    'autoscaling': [
        ('platform', 'autoscaling', 'vpaMode'),
    ],
    'backup': [
        ('platform', 'backup', 'storageLocation'),
    ],
    'cloudflared': [
        ('clusterName',),
        ('environment',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy'),
        ('platform', 'cloud'),
        ('platform', 'network', 'clusterDomain'),
        ('platform', 'network', 'routes'),
        ('platform', 'network', 'gateways', 'public', 'driver'),
        ('platform', 'network', 'gateways', 'public', 'serviceType'),
        ('platform', 'network', 'gateways', 'public', 'serviceName'),
        ('platform', 'network', 'gateways', 'public', 'namespace'),
        ('platform', 'scheduling', 'nodeSelector'),
        ('platform', 'scheduling', 'tolerations'),
        ('platform', 'scheduling', 'runtimeClassName'),
        ('platform', 'scheduling', 'priorityClassName'),
        ('platform', 'scheduling', 'topologyKey'),
        ('platform', 'scheduling', 'whenUnsatisfiable'),
        ('platform', 'availability', 'replicas'),
        ('platform', 'availability', 'pdb', 'enabled'),
        ('platform', 'availability', 'pdb', 'maxUnavailable'),
        ('platform', 'registry', 'imagePullSecrets'),
        ('platform', 'security', 'userNamespaces', 'enabled'),
        ('platform', 'annotations', 'common'),
    ],
    'databases': [],
    'delivery': [
        ('platform', 'identity', 'enabled'),
        ('platform', 'identity', 'baseURL'),
        ('platform', 'identity', 'issuerURL'),
        ('platform', 'identity', 'argocd', 'namespace'),
        ('platform', 'identity', 'argocd', 'url'),
        ('platform', 'identity', 'argocd', 'clientId'),
        ('platform', 'identity', 'argocd', 'applicationSlug'),
        ('platform', 'identity', 'argocd', 'adminsGroup'),
        ('platform', 'identity', 'argocd', 'viewersGroup'),
        ('platform', 'identity', 'argocd', 'projects'),
        ('platform', 'identity', 'argocd', 'clientSecretRef', 'name'),
        ('platform', 'identity', 'argocd', 'clientSecretRef', 'key'),
        ('platform', 'identity', 'argocd', 'rootCA'),
        ('platform', 'network', 'gateways', 'private', 'driver'),
    ],
    'networking': [
        ('clusterName',),
        ('environment',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy'),
        ('platform', 'cloud'),
        ('platform', 'availability', 'replicas'),
        ('platform', 'identity', 'enabled'),
        ('platform', 'identity', 'namespace'),
        ('platform', 'identity', 'baseURL'),
        ('platform', 'identity', 'argocd', 'url'),
        ('platform', 'identity', 'argocd', 'namespace'),
        ('platform', 'network', 'clusterDomain'),
        ('platform', 'network', 'gateways', 'private'),
        ('platform', 'network', 'gateways', 'public'),
        ('platform', 'network', 'routes'),
        ('platform', 'dns', 'internal', 'enabled'),
        ('platform', 'dns', 'internal', 'zone'),
        ('platform', 'dns', 'internal', 'namespace'),
        ('platform', 'dns', 'internal', 'configMapName'),
        ('platform', 'dns', 'internal', 'ttl'),
        ('platform', 'dns', 'internal', 'targets', 'private'),
        ('platform', 'dns', 'internal', 'targets', 'public'),
        ('platform', 'dns', 'public', 'enabled'),
        ('platform', 'tls', 'enabled'),
        ('platform', 'tls', 'mode'),
        ('platform', 'tls', 'issuerRef', 'name'),
        ('platform', 'tls', 'issuerRef', 'kind'),
        ('platform', 'tls', 'privateSecretName'),
        ('platform', 'tls', 'publicSecretName'),
    ],
    'object-storage': [],
    'observability': [],
    'secrets': [
        ('platform', 'secrets', 'storeName'),
        ('platform', 'secrets', 'storeKind'),
    ],
    'security': [
        ('domain',),
        ('issuerName',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'security', 'readOnlyRootFilesystem'),
        ('platform', 'security', 'automountServiceAccountToken'),
        ('platform', 'security', 'userNamespaces', 'enabled'),
        ('platform', 'network', 'gateways', 'private', 'namespace'),
        ('platform', 'network', 'gateways', 'private', 'name'),
        ('platform', 'network', 'gateways', 'public', 'namespace'),
        ('platform', 'network', 'gateways', 'public', 'name'),
    ],
    'storage': [],
    'tenants': [
        ('environment',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy', 'owner'),
        ('platform', 'tenancy', 'costCenter'),
        ('platform', 'tenancy', 'dataClassification'),
        ('platform', 'security', 'tenantPolicy'),
        ('platform', 'security', 'psaVersion'),
        ('platform', 'security', 'userNamespaces', 'enabled'),
        ('platform', 'annotations', 'common'),
        ('platform', 'resources', 'requests'),
        ('platform', 'resources', 'limits'),
    ],
    'kafka': [
        ('clusterName',),
        ('environment',),
        ('storageClass',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy'),
        ('platform', 'cloud'),
    ],
    'postgresql': [
        ('clusterName',),
        ('environment',),
        ('storageClass',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy'),
        ('platform', 'cloud'),
        ('platform', 'availability', 'mode'),
        ('platform', 'availability', 'pdb', 'enabled'),
        ('platform', 'backup', 'required'),
        ('platform', 'backup', 'retention'),
    ],
    'rabbitmq': [
        ('clusterName',),
        ('environment',),
        ('storageClass',),
        ('platform', 'labels', 'prefix'),
        ('platform', 'labels', 'common'),
        ('platform', 'tenancy'),
        ('platform', 'cloud'),
    ],
    'helpers': [],
    'telemetry-agent': [
        ('clusterName',),
        ('environment',),
        ('platform', 'telemetry', 'endpoint'),
        ('platform', 'telemetry', 'apiKeySecretName'),
        ('platform', 'telemetry', 'caSecretName'),
    ],
    'telemetry-agent-standalone': [
        ('clusterName',),
        ('environment',),
    ],
}
GLOBAL_SCHEMA_ONLY = {
    # The upstream operator has no global defaults or template reads, but old
    # platform values may still include a global object.
    'rabbitmq-operator': [],
}


def global_overlay_map():
    return {
        'type': 'object',
        'propertyNames': {'pattern': DNS_NAME, 'maxLength': 63},
        'additionalProperties': copy.deepcopy(GLOBAL_REF),
    }


def with_global_contract(body, schema):
    body.setdefault('definitions', {})['globalContract'] = copy.deepcopy(schema)
    body.setdefault('properties', {})['global'] = copy.deepcopy(GLOBAL_REF)


def projection_schema(schema, paths):
    """Return an explicit typed projection that accepts legacy extra keys."""
    def permissive(node):
        result = copy.deepcopy(node)
        if result.get('type') == 'object':
            if 'properties' in result:
                result['additionalProperties'] = True
                result['properties'] = {
                    key: permissive(value)
                    for key, value in result['properties'].items()
                }
            elif isinstance(result.get('additionalProperties'), dict):
                result['additionalProperties'] = permissive(result['additionalProperties'])
        elif result.get('type') == 'array' and isinstance(result.get('items'), dict):
            result['items'] = permissive(result['items'])
        return result

    properties = {}
    for path in paths:
        source = schema['properties']
        target = properties
        for segment in path[:-1]:
            source = source[segment]['properties']
            target = target.setdefault(segment, {
                'type': 'object',
                'additionalProperties': True,
                'properties': {},
            })['properties']
        target[path[-1]] = permissive(source[path[-1]])
    return {
        'type': 'object',
        'additionalProperties': True,
        'properties': properties,
    }


def project_values(values, paths):
    projected = {}
    for path in paths:
        source = values
        target = projected
        for segment in path[:-1]:
            source = source[segment]
            target = target.setdefault(segment, {})
        target[path[-1]] = copy.deepcopy(source[path[-1]])
    return projected


def outputs():
    charts = build_index(ROOT / 'charts')
    common = yaml.safe_load((charts['gitops-repo'] / 'values.yaml').read_text())['global']
    schema_body = json.loads((charts['gitops-repo'] / 'values.schema.json').read_text())
    schema = schema_body['definitions']['globalContract']

    contract_consumers = {'platform-apps', 'gitops-repo'}
    compatibility_only = set(GLOBAL_SCHEMA_ONLY)
    unmapped = set(charts) - contract_consumers - compatibility_only - set(GLOBAL_PATHS)
    for chart_name in sorted(unmapped):
        chart = charts[chart_name]
        values = yaml.safe_load((chart / 'values.yaml').read_text()) or {}
        schema_path = chart / 'values.schema.json'
        body = json.loads(schema_path.read_text()) if schema_path.exists() else {}
        if 'global' in values or 'global' in body.get('properties', {}):
            raise ValueError(f'Legacy global consumer needs an explicit projection: {chart_name}')
    for chart_name in compatibility_only:
        chart = charts[chart_name]
        values = yaml.safe_load((chart / 'values.yaml').read_text()) or {}
        if 'global' in values:
            raise ValueError(f'Compatibility-only global must not add defaults: {chart_name}')
    if set(GLOBAL_PATHS) - set(charts):
        missing = ', '.join(sorted(set(GLOBAL_PATHS) - set(charts)))
        raise ValueError(f'Global projection references missing chart roots: {missing}')

    result = {}
    app_chart = charts['platform-apps']
    path = app_chart / 'values.yaml'
    values = yaml.safe_load(path.read_text())
    values['global'] = common
    result[path] = yaml.safe_dump(values, sort_keys=False)
    path = app_chart / 'values.schema.json'
    body = json.loads(path.read_text())
    with_global_contract(body, schema)
    body['properties']['namespaceDefaults'] = global_overlay_map()
    body['properties']['unitDefaults'] = global_overlay_map()
    result[path] = json.dumps(body, indent=2) + '\n'

    for chart_name, field_paths in GLOBAL_PATHS.items():
        chart = charts[chart_name]
        path = chart / 'values.yaml'
        values = yaml.safe_load(path.read_text())
        values['global'] = project_values(common, field_paths)
        result[path] = yaml.safe_dump(values, sort_keys=False)
        path = chart / 'values.schema.json'
        body = json.loads(path.read_text())
        body.setdefault('properties', {})['global'] = projection_schema(schema, field_paths)
        result[path] = json.dumps(body, indent=2) + '\n'

    for chart_name, field_paths in GLOBAL_SCHEMA_ONLY.items():
        chart = charts[chart_name]
        path = chart / 'values.schema.json'
        body = json.loads(path.read_text())
        body.setdefault('properties', {})['global'] = projection_schema(schema, field_paths)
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
