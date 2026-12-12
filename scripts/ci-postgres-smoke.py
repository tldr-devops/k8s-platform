#!/usr/bin/env python3
"""Exercise a disposable CloudNativePG cluster, including committed data failover."""
import argparse
import json
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context', required=True)
    parser.add_argument('--namespace', default='platform-ci-data')
    parser.add_argument('--cluster', default='ci-postgres')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if args.context != 'kind-platform-ci':
        parser.error('Destructive test is restricted to the disposable kind-platform-ci context')
    prefix = ['kubectl', '--context', args.context, '-n', args.namespace]

    def kubectl(*command, check=True):
        return subprocess.run(prefix + list(command), text=True, capture_output=True,
                              timeout=45, check=check)

    def primary():
        result = kubectl('get', 'cluster.postgresql.cnpg.io', args.cluster, '-o', 'json', check=False)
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
