#!/usr/bin/env python3
"""Install a disposable ClickStack fixture, then verify OTLP ingestion end to end."""
import argparse
import base64
import contextlib
import json
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = 'observability'
PLATFORM_APPS_VALUES = ROOT / 'charts/compositions/platform-apps/0/1/values.yaml'
sys.path.insert(0,str(ROOT/'scripts'))
from chart_paths import resolve_chart


def install_catalog_chart(name, context):
    catalog = yaml.safe_load(PLATFORM_APPS_VALUES.read_text())['catalog']
    recipe = catalog[name]
    source = recipe['source']
    command = [
        'helm', 'upgrade', '--install', recipe['release'], source['chart'],
        '--repo', source['url'], '--version', str(source['version']),
        '--kube-context', context, '-n', recipe['namespace'],
        '--wait', '--timeout', '12m', '-f', '-',
    ]
    subprocess.run(command, input=yaml.safe_dump(recipe['values']), text=True, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'verify'])
    parser.add_argument('--context', required=True)
    args = parser.parse_args()
    if args.context != 'kind-platform-ci':
        parser.error('This test is restricted to the disposable kind-platform-ci context')
    kubectl = ['kubectl', '--context', args.context, '-n', NAMESPACE]

    if args.action == 'install':
        secret_values = {
            key: secrets.token_urlsafe(32) for key in
            ['HYPERDX_API_KEY', 'CLICKHOUSE_PASSWORD', 'CLICKHOUSE_APP_PASSWORD', 'MONGODB_PASSWORD']
        }
        objects = [
            {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': NAMESPACE}},
            {'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque',
             'metadata': {'name': 'clickstack-otlp', 'namespace': NAMESPACE},
             'stringData': {'api-key': secret_values['HYPERDX_API_KEY']}}
        ]
        subprocess.run(kubectl + ['apply', '-f', '-'], text=True,
                       input=yaml.safe_dump_all(objects), check=True)
        def helm(name, chart_name, *extra, values=None):
            cmd = ['helm', 'upgrade', '--install', name, str(resolve_chart(chart_name)), '--kube-context', args.context,
                   '-n', NAMESPACE, '--wait', '--timeout', '12m', *extra]
            if values is not None:
                cmd += ['-f', '-']
            subprocess.run(cmd, input=yaml.safe_dump(values) if values is not None else None,
                           text=True, cwd=ROOT, check=True)
        helm('certificates', 'security', '--set', 'features.certManager.enabled=true')
        install_catalog_chart('clickstackOperators', args.context)
        for crd in ['clickhouseclusters.clickhouse.com','keeperclusters.clickhouse.com',
                    'mongodbcommunity.mongodbcommunity.mongodb.com']:
            subprocess.run(kubectl + ['wait', '--for=condition=Established', 'crd/'+crd, '--timeout=180s'], check=True)
        install_catalog_chart('opentelemetryOperator', args.context)
        subprocess.run(kubectl + ['wait', '--for=condition=Established',
                                  'crd/opentelemetrycollectors.opentelemetry.io', '--timeout=180s'], check=True)
        helm('clickstack', 'observability', values={'features': {'clickstack': {'enabled': True}},
             'clickstack': {'clickstack': {'secrets': secret_values}}})
        helm('platform-telemetry', 'telemetry-agent', values={'global': {'clusterName': 'ci', 'environment': 'test'},
             'agent': {'enabled': True, 'kubeletInsecureSkipVerify': True}, 'cluster': {'enabled': True},
             'exporter': {'endpoint': 'clickstack-otel-collector.observability.svc.cluster.local:4317',
             'insecure': True, 'apiKeySecretName': 'clickstack-otlp', 'apiKeySecretKey': 'api-key'}})
        return

    def eventually(description, fn, timeout=600):
        deadline = time.monotonic() + timeout
        last_error = None
        while time.monotonic() < deadline:
            try:
                result = fn()
                if result:
                    print(description + ': OK', flush=True)
                    return result
            except (urllib.error.URLError, OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
                last_error = type(exc).__name__
            time.sleep(5)
        raise RuntimeError(description + ': timed out' + (' (' + last_error + ')' if last_error else ''))

    def telemetry_ready():
        items = json.loads(subprocess.check_output(kubectl + ['get', 'pods', '-o', 'json'], text=True))['items']
        agents = [p for p in items if 'platform-telemetry-agent' in p['metadata']['name']]
        cluster = [p for p in items if 'platform-telemetry-cluster' in p['metadata']['name']]
        if not agents or not cluster:
            return False
        return all(any(c['type'] == 'Ready' and c['status'] == 'True'
                       for c in p.get('status', {}).get('conditions', [])) for p in agents + cluster)

    # Unlike render checks, this requires the Operator-created collectors to start
    # with real service-account credentials and valid Collector configuration.
    eventually('Node and cluster collectors ready', telemetry_ready)
    raw = json.loads(subprocess.check_output(kubectl + ['get', 'secret', 'clickstack-secret', '-o', 'json'], text=True))
    auth = {key: base64.b64decode(value).decode() for key, value in raw['data'].items()}

    @contextlib.contextmanager
    def forward(service, remote_port):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            local_port = sock.getsockname()[1]
        process = subprocess.Popen(kubectl + ['port-forward', 'service/' + service, f'{local_port}:{remote_port}'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            def listening():
                if process.poll() is not None:
                    raise RuntimeError('Port-forward failed for ' + service)
                with socket.create_connection(('127.0.0.1', local_port), timeout=2):
                    return True
            eventually('Port-forward to ' + service, listening, timeout=90)
            yield f'http://127.0.0.1:{local_port}'
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    trace_id, span_id = secrets.token_hex(16), secrets.token_hex(8)
    now = time.time_ns()
    payload = {'resourceSpans': [{
        'resource': {'attributes': [{'key': 'service.name', 'value': {'stringValue': 'platform-ci-smoke'}}]},
        'scopeSpans': [{'scope': {'name': 'platform-ci'}, 'spans': [{
            'traceId': trace_id, 'spanId': span_id, 'name': 'ci-ingestion-sentinel',
            'kind': 1, 'startTimeUnixNano': str(now), 'endTimeUnixNano': str(now + 1000000)
        }]}]
    }]}
    # Send through the node Collector, proving agent -> gateway -> ClickHouse.
    with forward('platform-telemetry-agent-collector', 4318) as endpoint:
        def ingest():
            request = urllib.request.Request(endpoint + '/v1/traces', data=json.dumps(payload).encode(),
                                             headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(request, timeout=15) as response:
                result = json.loads(response.read() or b'{}')
                return response.status == 200 and not result.get('partialSuccess', {}).get('rejectedSpans', 0)
        eventually('OTLP trace accepted by agent', ingest, timeout=180)

    with forward('clickstack-clickhouse-clickhouse-headless', 8123) as endpoint:
        def stored():
            query = "SELECT count() FROM default.otel_traces WHERE TraceId = '" + trace_id + "' FORMAT TabSeparated"
            request = urllib.request.Request(endpoint + '/?' + urllib.parse.urlencode({'query': query}), headers={
                'Authorization': 'Basic ' + base64.b64encode(('app:' + auth['CLICKHOUSE_APP_PASSWORD']).encode()).decode()
            })
            with urllib.request.urlopen(request, timeout=15) as response:
                return int(response.read().decode().strip()) >= 1
        eventually('OTLP trace persisted in ClickHouse', stored, timeout=300)


if __name__ == '__main__':
    main()
