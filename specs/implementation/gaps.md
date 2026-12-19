# PHASE 00 — Gaps and classified baseline issues

Classification categories per TASK-00.03: current implementation errors, incomplete migration errors, version mismatches, expected uncommitted state check errors, missing dependencies, network constraints, real regressions.

## G-01: Chart.lock differences vs HEAD (check-locks.sh) — NOT evidence of staleness

`bash scripts/check-locks.sh` exited 1 with diffs against 7 Chart.lock files:
- `charts/capabilities/networking/v0/Chart.lock`
- `charts/capabilities/security/v0/Chart.lock`
- `charts/capabilities/tenants/v0/Chart.lock`
- `charts/instances/kafka/v4/Chart.lock`
- `charts/instances/postgresql/v18/Chart.lock`
- `charts/instances/rabbitmq/v0/Chart.lock`
- `charts/integrations/cloudflared/v2026/Chart.lock`

The diffs show helper version bumps (0.1.0→0.1.1) and regenerated digests/timestamps in some locks. This is an expected strict dirty-tree gate: the working tree has uncommitted changes, so locks differ from HEAD. It does NOT by itself prove the locks are stale, nor does it establish that regeneration is required. `version-charts.py --base HEAD --check` passed ("Chart version graph consistent"), indicating version graph consistency is intact.

Classification: expected uncommitted state check error (dirty-tree gate). Not a current implementation error, not a real regression, not a confirmed version mismatch requiring action.
Next concrete work: none proposed here. Any decision about lock regeneration requires explicit user authorization. No `make lock` run and no commit proposed without authorization.

## G-02: Untracked tmpcharts archives — disposition pending

Six untracked `.tgz` archives are excluded from the 178-file baseline index. They are not charts in the active index and must not be treated as charts by discovery/build tooling.

| Archive | Chart inside | Parent dir |
|---------|-------------|------------|
| `tmpcharts-1206495/cloudnative-pg-0.29.2.tgz` | cloudnative-pg | charts/capabilities/databases/v0 |
| `tmpcharts-1207253/cilium-1.20.5.tgz` | cilium | charts/capabilities/networking/v0 |
| `tmpcharts-1207253/gateway-helm-1.10.0.tgz` | gateway-helm | charts/capabilities/networking/v0 |
| `tmpcharts-1207253/helpers-0.1.0.tgz` | helpers | charts/capabilities/networking/v0 |
| `tmpcharts-1207644/clickstack-3.8.0.tgz` | clickstack | charts/capabilities/observability/v0 |
| `tmpcharts-1207644/clickstack-operators-1.1.1.tgz` | clickstack-operators | charts/capabilities/observability/v0 |

Classification: temporary/staged artifacts, not baseline source. Origin not yet confirmed.
Next concrete work: confirm origin and safety before any deletion (TASK-00.04: delete temporary files only after confirming origin and safety). Do not delete without authorization.

## G-03: CI migration items pending — INCOMPLETE

TASK-00.04 lists items to verify/complete:
- `ci-scope.py` — present (644 lines), not yet reviewed in this session
- `ci-chart-tests.py` — present, not yet reviewed
- migration to `tests/render.py` — complete (tests/render.py passes: "Offline renders passed")
- publication workflows migration — `chart-publish.yaml` added, `publish.yaml` modified; needs confirmation
- removal of old `bootstrap-locks.yaml` references — complete (file deleted, git status D)
- common contract migration — `scripts/sync-common.py --check` passes
- security and sandboxing changes — `charts/capabilities/security/v0` has new sandbox/validate templates; needs review
- platform-apps release metadata consistency — `charts/compositions/platform-apps/0/1` modified; needs review
- parent version consistency — `version-charts.py --check` passed
- lock file consistency — open (see G-01)

## G-04: Missing host tools (expected, not an error)

kubectl, kind, kustomize are absent. These are optional for Phase 00 local checks and were not installed (no host installation without approval). `make build`/`make render` deferred pending safe-environment confirmation.

## G-05: Specs 03–13 not yet created

These are PHASE 01 scope, not Phase 00 gaps. Listed for handoff visibility only.

## Summary of incomplete / open tasks

- TASK-00.03 `check-locks.sh` — EXIT: 1, expected dirty-tree gate; no remediation proposed without authorization.
- TASK-00.04 ci-scope.py / ci-chart-tests.py review — pending.
- TASK-00.04 tmpcharts origin/safety confirmation — pending.
- TASK-00.04 publication workflows migration confirmation — pending.
