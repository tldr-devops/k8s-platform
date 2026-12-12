#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
missing=0
lock_paths=()
chart_paths=$(python3 scripts/chart_paths.py --list)
while IFS=$'\t' read -r name chart; do
  if grep -q '^dependencies:' "$chart/Chart.yaml"; then
    lock_paths+=("$chart/Chart.lock")
    if ! git ls-files --error-unmatch "$chart/Chart.lock" >/dev/null 2>&1; then
      echo "Uncommitted lock: $chart/Chart.lock" >&2; missing=1
    fi
    test -s "$chart/Chart.lock" || missing=1
  fi
done <<< "$chart_paths"
if ((${#lock_paths[@]})); then
  git diff --exit-code HEAD -- "${lock_paths[@]}" || missing=1
fi
if (( missing )); then echo 'Run scripts/build-charts.sh update, review and commit Chart.lock files' >&2; exit 1; fi
