# PHASE 00 — Baseline

Baseline commit: `4e14150` (HEAD)
Branch: `main`
Index baseline: 178 tracked files (including IMPLEMENTATION_PLAN.md), excluding six untracked tmpcharts archives.

## Tool environment (TASK-00.02)

| Tool | Status | Version | Notes |
|------|--------|---------|-------|
| git | present | 2.56.1 | — |
| helm | present | v3.19.0 | used by Makefile build/lock/render |
| python3 | present | 3.14.8 | drives scripts/ and tests/ |
| go | present | go1.26.9 | not directly used by Makefile checks |
| docker | client only | present | daemon not confirmed |
| kubectl | absent | — | not installed |
| kind | absent | — | not installed |
| kustomize | absent | — | not installed |
| make | present | — | targets: validate, build, lock, render, refresh |

Comparison against repository-pinned versions: no separate host-tool pin file located; CI versions live in `ci/versions.conf`.

## Charts (24 roots)

`python3 scripts/chart_paths.py --list` output (24 entries):

- access → charts/capabilities/access/v0
- applications → charts/capabilities/applications/v0
- autoscaling → charts/capabilities/autoscaling/v0
- backup → charts/capabilities/backup/v1
- cloudflared → charts/integrations/cloudflared/v2026
- databases → charts/capabilities/databases/v0
- delivery → charts/capabilities/delivery/v3
- gateway-crds → charts/crds/gateway-crds/v1
- gitops-repo → charts/generators/gitops-repo/v0
- helpers → charts/libraries/helpers/v0
- kafka → charts/instances/kafka/v4
- networking → charts/capabilities/networking/v0
- object-storage → charts/capabilities/object-storage/v0
- observability → charts/capabilities/observability/v0
- platform-apps → charts/compositions/platform-apps/0/1
- postgresql → charts/instances/postgresql/v18
- rabbitmq → charts/instances/rabbitmq/v0
- rabbitmq-operator → charts/operators/rabbitmq-operator/v2
- secrets → charts/capabilities/secrets/v0
- security → charts/capabilities/security/v0
- storage → charts/capabilities/storage/v1
- telemetry-agent → charts/agents/telemetry-agent/v0
- telemetry-agent-standalone → charts/agents/telemetry-agent-standalone/v0
- tenants → charts/capabilities/tenants/v0

Local dependency: `charts/libraries/helpers/v0` consumed as `file://` by several charts.

External sources referenced in Makefile/locks:
- `https://clickhouse.github.io/ClickStack-helm-charts` (k8s-platform-clickstack)
- `https://open-telemetry.github.io/opentelemetry-helm-charts` (k8s-platform-opentelemetry)
- `oci://docker.io/envoyproxy` (gateway-helm)
- `oci://quay.io/jetstack/charts` (cert-manager)

## Git working-tree state (baseline diff)

Deleted:
- `.github/workflows/bootstrap-locks.yaml`

Added:
- `.github/workflows/chart-publish.yaml`
- `IMPLEMENTATION_PLAN.md`

Modified:
- `.github/workflows/ci.yaml`
- `.github/workflows/observability.yaml`
- `.github/workflows/publish.yaml`
- `CHANGELOG.md`, `Makefile`, `README.md`
- Numerous charts under `charts/` (Chart.yaml, values.yaml, values.schema.json, templates, README, examples, Chart.lock, Chart.yaml per chart)

Untracked (excluded from 178-file baseline index):
- `charts/capabilities/databases/v0/tmpcharts-1206495/cloudnative-pg-0.29.2.tgz`
- `charts/capabilities/networking/v0/tmpcharts-1207253/cilium-1.20.5.tgz`
- `charts/capabilities/networking/v0/tmpcharts-1207253/gateway-helm-1.10.0.tgz`
- `charts/capabilities/networking/v0/tmpcharts-1207253/helpers-0.1.0.tgz`
- `charts/capabilities/observability/v0/tmpcharts-1207644/clickstack-3.8.0.tgz`
- `charts/capabilities/observability/v0/tmpcharts-1207644/clickstack-operators-1.1.1.tgz`

## Baseline check results (TASK-00.03)

| Check | Result | Detail |
|-------|--------|--------|
| `make validate` | complete (coordinator) | 147 total, 145 passed, 2 DNS skipped; sync-common/Gateway passed |
| `chart_paths.py --list` | PASS | 24 charts enumerated |
| `sync-common.py --check` | PASS | EXIT: 0 |
| `update-gateway-crds.py --check` | PASS | Pinned Gateway API / Envoy CRDs verified |
| `check-locks.sh` | EXIT: 1 | 7 Chart.lock differences vs HEAD reported; expected dirty-tree gate, does not by itself prove locks are stale or require regeneration |
| `version-charts.py --base HEAD --check` | PASS | Chart version graph consistent |
| `platform-release.py --check --base HEAD` | PASS | EXIT: 0 |
| `tests/render.py` | PASS | Offline renders passed |
| `make build` / `make render` | not run | Deferred (network/repo access condition) |

## Active specification state

- `specs/00-overview-and-architecture.md` (present)
- `specs/01-functional-requirements.md` (present)
- `specs/02-production-platform-requirements.md` (present)
- `specs/03`–`specs/13` not yet created (PHASE 01 scope)

## Baselined artifacts

Baseline map (per TASK-00.01): each chart → dependencies → consumers → shared settings → examples → documentation → tests → release process, as documented in gaps.md per chart where known.
