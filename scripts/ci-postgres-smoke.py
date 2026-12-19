#!/usr/bin/env python3
"""Exercise a disposable CloudNativePG cluster, including committed data failover."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time


CLUSTER_PREFIX = 'platform-ci'
CONTEXT = 'kind-platform-ci'
NAMESPACE = 'platform-ci-data'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context', required=True)
    parser.add_argument('--kubeconfig', required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--matrix-id', required=True)
    parser.add_argument('--owner-marker', required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    expected_run_id = f"{os.environ.get('GITHUB_RUN_ID', '')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '')}"
    matrix_version = os.environ.get('CI_MATRIX_VERSION', '')
    expected_matrix_id = matrix_version.replace('.', '-')
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or args.run_id != expected_run_id
            or os.environ.get('CI_RUN_ID') != args.run_id
            or not re.fullmatch(r'[0-9]+-[0-9]+', args.run_id)
            or args.matrix_id != expected_matrix_id
            or os.environ.get('CI_MATRIX_ID') != args.matrix_id
            or not re.fullmatch(r'[0-9]+\.[0-9]+', matrix_version)):
        parser.error('Failover smoke test requires the current GitHub Actions run identity')
    target_id = f'{args.run_id}-{args.matrix_id}'
    cluster_name = f'{CLUSTER_PREFIX}-{target_id}'
    runner_temp = Path(os.environ.get('RUNNER_TEMP', ''))
    kubeconfig = Path(args.kubeconfig)
    expected_kubeconfig = runner_temp / f'{cluster_name}.kubeconfig'
    if (args.context != CONTEXT or os.environ.get('CI_CONTEXT') != CONTEXT
            or os.environ.get('CI_TARGET_ID') != target_id
            or os.environ.get('CI_CLUSTER_NAME') != cluster_name
            or not runner_temp.is_absolute() or kubeconfig.is_symlink()
            or not kubeconfig.is_file() or kubeconfig.resolve(strict=True) != expected_kubeconfig.resolve()):
        parser.error('Failover smoke test requires the dedicated run-scoped kubeconfig and context')
    if Path(os.environ.get('KUBECONFIG', '')) != kubeconfig:
        parser.error('Failover smoke test must use the dedicated job kubeconfig')
    owner_marker = Path(args.owner_marker)
    expected_owner_marker = runner_temp / f'{cluster_name}.owner'
    try:
        marker_valid = (
            not owner_marker.is_symlink()
            and owner_marker.resolve(strict=True) == expected_owner_marker.resolve()
            and owner_marker.read_text(encoding='utf-8').splitlines() == [target_id, cluster_name, 'owned']
        )
    except OSError:
        marker_valid = False
    if not marker_valid:
        parser.error('Failover smoke test requires the job-owned cluster marker')
    prefix = ['kubectl', '--kubeconfig', str(kubeconfig), '--context', CONTEXT, '-n', NAMESPACE]

    def kubectl(*command, check=True):
        return subprocess.run(prefix + list(command), text=True, capture_output=True,
                              timeout=45, check=check)

    def primary():
        result = kubectl('get', 'cluster.postgresql.cnpg.io', 'ci-postgres', '-o', 'json', check=False)
        if result.returncode:
            return ''
        return json.loads(result.stdout).get('status', {}).get('currentPrimary', '')

    def sql(pod, statement):
        return kubectl('exec', pod, '-c', 'postgres', '--', 'psql', '-U', 'postgres',
                       '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-tAc', statement, check=False)

    def eventually(description, fn, seconds=600):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                result = fn()
                if result:
                    print(description + ': OK', flush=True)
                    return result
            except (subprocess.TimeoutExpired, json.JSONDecodeError):
                pass
            time.sleep(5)
        raise RuntimeError(description + ': timed out')

    def verify():
        pod = primary()
        if not pod:
            return False
        result = sql(pod, "SELECT value FROM platform_ci_sentinel WHERE id = 'platform-ci';")
        return result.returncode == 0 and result.stdout.strip() == 'survives-primary-restart'

    if args.check_only:
        eventually('Committed data retained after Helm upgrade', verify)
        return

    eventually('Primary elected', primary)
    statement = ("CREATE TABLE IF NOT EXISTS platform_ci_sentinel(id text PRIMARY KEY, value text NOT NULL); "
                 "INSERT INTO platform_ci_sentinel VALUES('platform-ci','survives-primary-restart') "
                 "ON CONFLICT(id) DO UPDATE SET value=EXCLUDED.value;")
    eventually('Sentinel transaction committed', lambda: sql(primary(), statement).returncode == 0)
    eventually('Sentinel readable', verify)
    # Wait for a streaming replica before disrupting the primary. A second Pod merely
    # being scheduled is insufficient to test failover without risking the sentinel.
    eventually('Replica streaming', lambda: (
        sql(primary(), "SELECT count(*) FROM pg_stat_replication WHERE state='streaming';").stdout.strip() == '1'
    ))
    initial_primary = eventually('Primary still elected', primary)
    print('Deleting primary Pod ' + initial_primary, flush=True)
    kubectl('delete', 'pod', initial_primary, '--wait=false')
    def different_primary():
        candidate = primary()
        return candidate if candidate and candidate != initial_primary else False

    eventually('Another instance promoted', different_primary)
    eventually('Committed data readable after failover', verify)
    # Require writes to resume as well, including re-established synchronous replication.
    eventually('Writes resumed after failover', lambda: sql(primary(), statement).returncode == 0)


if __name__ == '__main__':
    main()
