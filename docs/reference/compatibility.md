# Reference: compatibility and verification status

All inventory and version claims below are derived from primary sources in this repository (`charts/<domain>/<package>/vN/Chart.yaml`, `docs/catalog.md`, `docs/operator-selection.md`, `scripts/chart_paths.py`). Where a value has not been verified against a live cluster, it is labeled **not verified** rather than implied.

## Current inventory

Chart roots are discovered directly; `Chart.yaml` is the package metadata source of truth. `charts/libraries/helpers/v0` is a shared local library (not installable). `charts/crds/gateway-crds/v1` provides pinned Gateway API/Envoy CRDs.

| Domain | Packages |
|---|---|
| `capabilities` | access, applications, autoscaling, backup, databases, delivery, networking, object-storage, observability, secrets, security, storage, tenants |
| `agents` | telemetry-agent, telemetry-agent-standalone |
| `crds` | gateway-crds |
| `instances` | kafka, postgresql, rabbitmq |
| `integrations` | cloudflared |
| `operators` | rabbitmq-operator |
| `libraries` | helpers (not installable) |
| `compositions` | platform-apps |
| `generators` | gitops-repo |

`platform-apps` uses `charts/compositions/platform-apps/X/Y` lines; the current line is `0/1` (chart version `0.1.3`). Enumerate supported lines with `python3 scripts/chart_paths.py --platform-lines`; select a line with `--line X/Y`.

## Compatibility matrix (verified subset)

`kubeVersion` and chart versions below are read from each chart's `Chart.yaml`. For charts not listed, see that chart's own `Chart.yaml`; this table is not exhaustive.

| Package | Path | Chart version | kubeVersion | Notes |
|---|---|---|---|---|
| `platform-apps` | `charts/compositions/platform-apps/0/1` | `0.1.3` | not declared | Composition; renders Argo CD / Flux resources only |
| `delivery` | `charts/capabilities/delivery/v3` | `3.0.4` | `>=1.34.0-0` | Argo CD identity ConfigMaps, Cilium policies; no controllers |
| `telemetry-agent` | `charts/agents/telemetry-agent/v0` | `0.1.5` | `>=1.34.0-0` | OTel Operator collector agents |
| `telemetry-agent-standalone` | `charts/agents/telemetry-agent-standalone/v0` | `0.1.1` | not declared | OTel Collector node DaemonSet + gateway; deps pinned `0.184.3` |
| `gateway-crds` | `charts/crds/gateway-crds/v1` | see `Chart.yaml` | not declared | Pinned Gateway API / Envoy CRDs |

Charts retain their declared minimum Kubernetes versions, but repo-owned charts do not declare a default maximum: a metadata ceiling prematurely blocks installation on newer Kubernetes releases and is not evidence of incompatibility. Rendering against the rolling release lane is compatibility evidence only; it does not qualify every chart or prove runtime support. Charts with a concrete API incompatibility should use a focused template/schema guard and regression test rather than a blanket upper bound. There is no single platform-wide Kubernetes version and no live cluster matrix is claimed.

CI keeps the fixed runtime release matrix in `ci/matrix.json` separate from rolling compatibility. The `kubernetes-compatibility` lane discovers the four latest stable minor releases and latest patches from the official [Kubernetes releases page](https://kubernetes.io/releases/) and renders the corpus for each. The scheduled/manual `kubernetes-rolling-api.yaml` lane also discovers those releases, then uses exact or latest repository-pinned kind node images from the same minor only. It reuses fixed matrix digests where possible and records actual API `gitVersion` from each disposable kind server; for example, target 1.37.4 can run on the currently pinned same-minor kind image 1.37.0 and must report that actual version. The current verified image set has no 1.38 image, so 1.38 is explicitly **NOT RUN** rather than tested against another minor. New rolling pins are accepted only from official kind release metadata; see `ci/kind-compatibility-images.json`. The lane uses the verified envtest `kubectl` 1.36.0 asset and enforces the official [one-minor client/server skew policy](https://kubernetes.io/releases/version-skew-policy/); advance the pinned kubectl asset before adding an image two minors away. A manual dispatch may also provide a caller-approved workload digest; only after API checks, the existing HTTP harness runs in each available run-owned cluster via its rootless Podman boundary. Empty or scheduled HTTP input produces a separate **NOT RUN** smoke report; runtime `imageID` is observed but not compared to the requested digest. The sequential workflow's 359-minute cap budgets four worst-case targets (78m40s each), 30 minutes for setup/assets, and 4 minutes for report/cleanup. This status lane does not change fixed release eligibility or imply a passed run.

## Provider matrix

Stateful providers are selected per service, not imposed platform-wide. Source: `docs/operator-selection.md`. Remaining qualification items are acceptance targets, not evidence of live qualification.

| Service | Selected provider | Alternatives / rationale | Remaining qualification |
|---|---|---|---|
| PostgreSQL | CloudNativePG + Barman Cloud plugin | Patroni (Zalando), Crunchy PGO | Restore/PITR and upgrade tests required |
| MySQL | Percona XtraDB Cluster Operator | Oracle MySQL Operator/InnoDB Cluster, Percona group replication | Kubernetes matrix may be narrower; test recovery |
| MongoDB | Percona Server for MongoDB Operator | MongoDB Kubernetes operator | License, engine compatibility, backups/restore |
| ClickHouse / Keeper | Altinity ClickHouse Operator | Official ClickHouse Inc operator (future candidate) | Keeper quorum, rolling updates, backup/restore |
| Kafka | Strimzi | Confluent for Kubernetes (commercial) | Supported Kafka versions, CRD migration, KRaft/Cruise Control; replication is not a backup |
| RabbitMQ | Official RabbitMQ Cluster Operator | Generic Helm chart, third-party operators | Quorum queues, publisher confirms; backup/restore separate |
| Ceph | Rook-Ceph | Provider CSI if using cloud storage | Disks/failure domains; recovery and capacity tests |
| Valkey | Official GA Helm chart 1.0.0 + Sentinel | Valkey Operator (pre-production, not selected) | Client reconnection, split-brain bounds, persistence, TLS, failover |
| NATS JetStream | Official NATS Helm chart | NATS operator deprecated/archived | JetStream storage, stream replication, quorum/restore |
| Authentik | Official Authentik chart + external PostgreSQL | — | SSO failover and recovery of DB/key |
| Registry | Official Harbor Helm chart 1.19.4 | CNCF Graduated; approved exception | External state, TLS, backup/restore |
| ClickStack backend | Official ClickStack chart and operators | — | Nested chart/image provenance; operator watch scope |
| OpenBao | Official OpenBao Helm chart 0.30.0 | — | HA/TLS, Raft recovery, auto-unseal plan |

A mature upstream project is not proof that a particular chart combination has passed this repository's CI. Prefer stable Helm/StatefulSet deployments with native failover.

## Mandatory dependencies

| Dependency | Required by | Condition |
|---|---|---|
| `gateway-crds` v1 (Gateway API / Envoy CRDs) | `networking` capability; dependent custom resources | Install and verify CRDs before the networking chart or dependent CRs |
| cert-manager | ClickStack, OpenTelemetry Operator (admission webhook), Barman Cloud | Required where the selected operator uses webhook certificates; verify webhooks before use |
| Ingress controller / Gateway controller | Public or private Gateway exposure | Chosen by the consumer; not bundled by this catalog |
| Controller for each delivery method | Argo CD or Flux | `platform-apps` renders resources only; it does not install controllers |
| Sealed Secrets controller | `secrets` capability strict-scope ciphertext | Verify CRD and controller readiness before applying encrypted resources |

Controllers, CRDs, and stateful instances must run in separate release lifecycles. The catalog does not assert readiness of arbitrary CRDs/controllers as part of one combined install.

## Supported delivery methods

| Delivery method | What this repository provides | What the consumer provides | Status |
|---|---|---|---|
| Native Helm (standalone) | Each chart's `Chart.yaml`, values, schema | Target cluster, values, prerequisites | Supported |
| Argo CD | `platform-apps` renders child `Application` resources | Existing Argo CD controller, destination, RBAC | Supported (opt-in) |
| Flux | `platform-apps` renders `GitRepository`/`HelmRepository`/`OCIRepository`, `Kustomization`, `HelmRelease` | Existing Flux controller, RBAC | Supported (opt-in) |
| GitOps repository scaffold | `gitops-repo` generates editable per-cluster defaults and pinned `platform-apps` links | Consumer applies generated output | Supported (opt-in, generates files only) |

**GitOps is not required.** Standalone Helm is fully supported. `platform-apps` and `gitops-repo` are opt-in.

## Verification status

| Area | Evidence level | Status | Notes |
|---|---|---|---|
| Offline Helm render / chart metadata | `make validate` | Executed | 147 total, 145 passed, 2 DNS skipped (coordinator run; not rerun in this session) |
| Chart lock consistency | `scripts/version-charts.py`, `check-locks.sh` | Partial | Version graph consistent; 7 staged lock diffs vs HEAD expected (dirty-tree gate), remote lock resolution not performed |
| Chart discovery | `chart_paths.py --list` | Executed | 24 chart roots enumerated |
| Rolling kind API compatibility | `kubernetes-rolling-api.yaml` | **Available; not run in this workspace** | Scheduled/manual disposable API-server lane; target/image/actual server versions are reported separately, unavailable same-minor images are NOT RUN, and the HTTP workload smoke remains separate |
| Common values projection | `sync-common.py --check` | Executed | Exit 0 |
| Gateway API / Envoy CRD pins | `update-gateway-crds.py --check` | Executed | Pinned CRDs verified |
| Platform-release reconciliation | `platform-release.py --check`, `test_platform_release.py` | Executed | 12 passed |
| Live cluster deploy | — | **Not performed** | kubectl/kind absent; no cluster started |
| Argo CD / Flux controller sync | — | **Not performed** | Render only; controllers not installed |
| OIDC login / MFA / rotation / restore | — | **Not performed** | Render/structure checks only |
| Backup / restore | — | **Not performed** | Templates and gates documented; no run executed |
| Live HTTP quickstart | — | **Pending Phase 07** | Not supported in this phase; do not invent |

A render-only check must not imply live success. Support labels (`Current` / `Partial` / `Planned`) in `specs/03-user-scenarios.md` describe source-interface scope, not runtime qualification.

## Configuration reference

- Shared global defaults: `charts/generators/gitops-repo/v0/values.yaml`, schema entry `definitions.globalContract`, projected by `scripts/sync-common.py`
- Per-chart configuration: each chart's `values.yaml` and `values.schema.json` under `charts/<domain>/<package>/vN`
- Complete leaf defaults table: `docs/settings.md`
- No repository-wide workload release profile exists; each release receives only its own values and applicable `global` settings

## Glossary

| Term | Meaning |
|---|---|
| Capability chart | A service category under `charts/capabilities/*` that owns dependency choices and capability values (e.g. `networking`, `security`) |
| Instance chart | A stateful service deployment under `charts/instances/*` (e.g. `postgresql`, `kafka`, `rabbitmq`) |
| Composition chart | `platform-apps`: renders passive catalog into native Argo CD / Flux delivery resources; installs nothing itself |
| Generator chart | `gitops-repo`: materializes repository structure, per-cluster defaults, and pinned `platform-apps` links; generates files only |
| Library chart | `helpers`: shared local library consumed as `file://`; not installable |
| Passive catalog | `platform-apps` default: renders nothing until cluster topology and source inputs are supplied |
| Platform-apps line | A `charts/compositions/platform-apps/X/Y` stream; each line's `Chart.yaml` is its metadata |
| Source of truth | `Chart.yaml` for package identity/version; `Chart.lock` for resolved dependency metadata |
| Render-only | `helm template` output inspected locally, no cluster writes; not proof of live success |
| `.invalid` endpoints | Synthetic example endpoints used in fixtures; not deployable |
