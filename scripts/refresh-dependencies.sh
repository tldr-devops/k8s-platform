#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Renovate may change the upstream source pin. Refresh exact version from the official URL.
operator_chart=$(python3 scripts/chart_paths.py rabbitmq-operator)
if ! python3 "$operator_chart/scripts/update-upstream.py" --check; then
  python3 "$operator_chart/scripts/update-upstream.py"
fi
python3 scripts/sync-common.py
python3 scripts/version-charts.py --base "${1:-origin/main}"
bash scripts/build-charts.sh update
python3 scripts/update-gateway-crds.py
python3 scripts/version-charts.py --base "${1:-origin/main}"
# If first resolution changed any lock, propagate that change and rebuild parent packages.
bash scripts/build-charts.sh update
bash tests/render.sh
