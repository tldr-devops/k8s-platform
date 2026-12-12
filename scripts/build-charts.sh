#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-build}"
case "$mode" in build|update|ci) ;; *) echo 'usage: build-charts.sh [build|update|ci]' >&2; exit 2;; esac
command -v helm >/dev/null || { echo 'Helm is required to build real chart packages and lock files' >&2; exit 1; }
python3 scripts/sync-common.py --check
python3 scripts/sync-catalog.py --check
# Never silently re-resolve a published catalog. CI bootstrap may generate missing locks for testing only.
chart_order=$(python3 scripts/chart-order.py)
mapfile -t charts <<< "$chart_order"
for chart in "${charts[@]}"; do
  path=$(python3 scripts/chart_paths.py "$chart")
  if grep -q '^dependencies:' "$path/Chart.yaml"; then
    if [[ "$mode" == update || ( "$mode" == ci && ! -f "$path/Chart.lock" ) ]]; then
      helm dependency update "$path"
    else
      test -f "$path/Chart.lock" || { echo "Missing $path/Chart.lock; run build-charts.sh update and commit" >&2; exit 1; }
      helm dependency build "$path"
    fi
  fi
  helm lint "$path" --strict --kube-version 1.35.0
done
