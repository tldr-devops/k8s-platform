# Changelog

> Historical repository-change notes. These project-level entries describe
> earlier source snapshots; they are not a current chart inventory or evidence
> that OCI artifacts were published. Current chart identities and per-chart
> versions are defined by `Chart.yaml` and summarized in [the chart inventory](docs/catalog.md).

## Unreleased

- Retire the `platform-argocd` and `platform-fluxcd` source compositions and add standalone `platform-apps` plus optional `gitops-repo` structure generation. Move Gateway CRD and OTel delivery into the passive app catalog; exact Git/HTTP/Flux-OCI pins are validated and rendered into native controller fields. The `application` workload chart remains retired. This source change does not publish artifacts or perform a live ownership migration; historical ADRs identify the superseded provider-specific design.
- `applications` 0.1.1 drops its `application` subchart dependency and the `workload.enabled` option; its Jobs, CronJobs and StatefulSets templates are unchanged. The obsolete `Chart.lock` is removed because no dependencies remain.
- `autoscaling` 0.1.1 drops its `metrics-server`, `vpa` and `keda` subchart dependencies and the `features.*`, `metricsServer`, `vpa` and `keda` values; its `VerticalPodAutoscaler` and `ScaledObject` templates are unchanged. The obsolete `Chart.lock` is removed because no dependencies remain. Upstream metrics-server, VPA and KEDA are installed only as named, disabled-by-default `platform-apps` catalog pins.
- `storage` 1.0.1 drops its `rook-ceph` and `rook-ceph-cluster` subchart dependencies and the `features.rookOperator`/`features.rookCluster`, `rookOperator` and `rookCluster` values; its `StorageClass` template is unchanged. The obsolete `Chart.lock` is removed because no dependencies remain. Upstream Rook Ceph operator and cluster are installed only as named, disabled-by-default `platform-apps` catalog pins at the same versions and with the same `cephClusterSpec.storage` defaults; stage the operator and verify its CRDs before the cluster.
- `backup` 1.0.1 drops its `velero` subchart dependency and the `features.velero` and `velero` values; its `BackupStorageLocation`, `Schedule` and `Restore` templates are unchanged, including the `keep` and `Prune=confirm,Delete=confirm` safeguards on BackupStorageLocations and Schedules. The obsolete `Chart.lock` is removed because no dependencies remain. Upstream Velero is installed only as a named, disabled-by-default `platform-apps` catalog pin at the same version (12.2.5) and with the same `credentials.existingSecret` default; stage Velero and verify its CRDs before applying backup resources.
- Retire the source-only `messaging` capability package and its dependency archives without changing the existing Strimzi (1.3.1) or NATS (2.15.2) pins. Strimzi CI now pulls the approved chart directly and verifies its SHA-256 before install; Kafka and RabbitMQ operator/instance lifecycle checks remain separate. No live migration or publication is performed.
- `tenants` 0.1.1 retains its Namespace, `tenant-quota`, `tenant-limits`, `tenant-default-deny` and `tenant-dns` with `helm.sh/resource-policy: keep` and Argo CD `Prune=confirm,Delete=confirm`, so pruning a Namespace cannot silently leave it unenforced. The developer Role/RoleBinding and conditional `tenant-explicit-access` NetworkPolicy deliberately carry no retention annotations and prune normally, so stale grants and allowances do not outlive tenant removal or cleared groups/extra rules. Retained guardrails require explicit, reviewed platform-admin cleanup when a tenant is retired or `networkPolicy: false` is set; see the tenants chart README.
- `access` 0.1.1 drops its `authentik` and `oauth2-proxy` subchart dependencies and the `features.*`, `oauth2Proxy` and `authentik` values; its Authentik Argo CD blueprint ConfigMap, `authentik-runtime` ServiceAccount and Cilium foundation network policies are unchanged in content and now gated by `identity.enabled`. The obsolete `Chart.lock` is removed because no dependencies remain. Upstream Authentik (2026.8.5) and OAuth2 Proxy (10.7.4) are installed only as named, disabled-by-default `platform-apps` catalog pins at the same versions and with the same values; former minimal-profile Authentik database/TLS values are preserved in the `minimal-authentik` platform-apps preset. Stage and verify the external PostgreSQL database and existing configuration Secret before enabling Authentik; no inline secrets are accepted.
- `databases` 0.1.1 retains its unique ClickHouse, Percona MySQL and Percona Mongo custom-resource templates but drops bundled database controllers and the PostgreSQL subchart. Exact existing controller pins remain in `platform-apps`; the former combined values configure the separately catalogued `postgresql` 18.0.0 instance package (image 18.7) in CI fixtures only, and a controller-only Authentik database overlay enables CNPG 0.29.2 plus Barman Cloud 0.9.0. The database path preserves the existing ObjectStore reference, TLS references and storage behavior; verify controller/CRD and database readiness before Authentik. The obsolete `Chart.lock` is removed because no dependencies remain.
- `delivery` 3.0.1 drops bundled Argo CD 10.18.2, Argo Rollouts 2.43.12, Argo Workflows 2.0.18 and Flux 2.20.0 dependencies; the existing disabled `platform-apps` recipes retain their exact pins. It keeps Argo OIDC/RBAC ConfigMaps, Cilium foundation policies and optional WorkflowTemplate/CronWorkflow resources; the obsolete `Chart.lock` is removed. Former Argo controller overlays are retained only as synthetic smoke fixtures, not consumer profiles; delivery identity selectors use the explicit `identity.argocdRelease` value and the default catalog component labels.
- `networking` 0.1.1 drops its `cilium` 1.20.5 and `external-dns` 1.23.0 HTTP subchart dependencies and the `features.cilium`/`features.externalDns`, `cilium` and `externalDns` values; its Gateway, HTTPRoute, backend-policy and internal-DNS templates are unchanged, and the private-minimal/public opt-in Gateway behaviour is preserved. Upstream Cilium and ExternalDNS are installed only as named, disabled-by-default `platform-apps` catalog pins at the same versions and with the same values; the former minimal k0s Cilium values are retained at `tests/fixtures/platform-apps/minimal-cilium-k0s.yaml` for CI smoke only, and the public-DNS guard (explicit `domainFilters`, prefix-pinned `labelFilter`, `gateway-httproute` source) moves to the platform-apps validator. The Envoy Gateway controller remains the pinned OCI `gateway-helm` 1.10.0 subchart because the catalog has no OCI recipe representation for it; `Chart.lock` now pins only `helpers` and that OCI dependency. Stage Cilium and verify its CRDs before applying the networking templates; no live migration or publication is performed.
- `observability` 0.1.1 removes the ClickStack-operators, OpenTelemetry-operator, and local telemetry-agent subchart dependencies; the existing disabled-by-default catalog recipes retain the same exact controller pins and operator values. The ClickStack 3.8.0 backend and its four `null` secret overrides remain. Runtime CI installs the catalogued controllers separately and waits for their CRDs, then installs ClickStack and the standalone telemetry-agent CR chart; no new source or live migration is introduced.
- `security` 0.1.1 drops its `kyverno` 3.10.0 and `trivy-operator` 0.32.1 HTTP subchart dependencies and the `features.kyverno`/`features.trivyOperator`, `kyverno` and `trivyOperator` values; the native admission baseline, tenant-safety policy and certificate/ClusterIssuer templates are unchanged, and `clusterPolicies` ClusterPolicy resources remain capability-owned. Upstream Kyverno and Trivy Operator are installed only as named, disabled-by-default `platform-apps` catalog pins at the same versions and with the same empty default values; former standalone, workload and management bundle values remain only as CI fixtures. cert-manager remains the pinned OCI 1.21.3 subchart (the only `Chart.lock` entry), so the existing CI bootstrap via `features.certManager.enabled` is unchanged. Stage Kyverno and verify its CRDs before applying `clusterPolicies`; no live migration or publication is performed.
- `secrets` 0.1.2 removes its final Sealed Secrets dependency and controller values while retaining the secret-store, ExternalSecret and strict-scope SealedSecret templates; the obsolete `Chart.lock` is removed because no dependencies remain. Sealed Secrets (2.22.0), External Secrets Operator (2.15.0) and OpenBao (0.30.0) remain at their existing `platform-apps` pins and values. The Sealed Secrets CI bootstrap installs the catalogued chart directly and verifies the pinned upstream SHA-256 while preserving its encrypted-resource decryption check; former minimal and management bundle values are retained only as synthetic smoke fixtures. Wait for the separately installed controllers and CRDs before applying custom resources; no live migration or publication is performed.
- `telemetry-agent` 0.1.1 drops its unused `helpers` library dependency, the `helpers` schema property and the obsolete `Chart.lock`; its agent/cluster collector and RBAC templates are unchanged and call only local `telemetry.*` helpers. Offline Helm renders are unchanged (default empty; both collectors enabled by the synthetic example). No live migration or publication is performed.

## platform-apps 0.1.0

- Establish the initial 0/1 source line with a passive application catalog and Argo CD or Flux output.

## 0.1.0
- Extend the 0.6 catalog with canonical common values/schema, production-neutral labels, explicit inheritance, and a minimal k0s-inspired profile with separate single-node capacity overlay.
- Add dual Gateways, central HTTPRoute inventory, exact internal CoreDNS rewrites, optional cert-manager/public DNS, official Tailscale dependency and isolated cloudflared chart. Keep existing catalog components.
- Add Authentik/Argo OIDC, mandatory MFA flow, group RBAC, dedicated CNPG database and verify-full PostgreSQL TLS with certificate-only CA projection; require external Barman ObjectStore.
- Add scoped native admission policies, tenant RBAC/quotas/PSA/network isolation and infrastructure access policies. Keep privileged system exceptions explicit.
- Add real Helm/CoreDNS regression checks, disposable API admission/RBAC evidence, vendor CRD integrity checks, and extend three-minor kind CI.
- Breaking template changes: platform.example.org label prefix; application.route replaced by global route inventory. No automatic live resource/ownership migration.
- In this historical snapshot, local chart versions moved to 0.1.0 and upstream dependency versions remained independently pinned. A Tailscale lock issue was recorded at that time; this note does not describe the current lock or release status. Check the current lock gate and release workflow before publication.

## 0.6.0
- Restore optional official OpenBao chart 0.30.0 with native HA/Raft and TLS Secret references. Keep Harbor, Authentik, Sealed Secrets and External Secrets unchanged.
- Restore the upstream source approval, category schema and generated GitOps inventory; add OpenBao opt-in regression tests and bootstrap documentation.

## 0.5.0
- Restore official Harbor 1.19.4 in place of Zot, with explicit source-policy approval.
- Remove the OpenBao backend; retain Sealed Secrets and External Secrets Operator.
- Refresh Strimzi and Altinity governance/official-operator comparison. Keep both mature providers.
- Regenerate GitOps contract, source allowlist, and schemas. Removed provider values are incompatible; migration of any previously installed services is not automatic.

## 0.4.0
- Add official Sealed Secrets controller and strict-scope encrypted resource templates.
- Add Authentik with external PostgreSQL and existing configuration Secret, remove experimental Keycloak integration.
- Replace Harbor with Zot and experimental Valkey operator with GA official Valkey/Sentinel chart.
- Review stateful operator choices; retain mature existing operators, prefer native failover where no qualified operator is available.
- Add direct upstream chart source approval policy and static tests, consumer stage for Authentik and Valkey.
- Incompatible opt-in values changes: migrate old cache, registry and Keycloak configuration explicitly. No in-place state migration.

## 0.3.0
- Shared values and schema contract for native umbrella and optional GitOps delivery; derived inventory instead of a second manually maintained release list.
- Separate GitOps controller/resource releases, Argo cluster selection template, Flux dependency handling and experimental Crossplane adapter.
- Expanded shared values, capability dependencies and reusable resource templates; no enabled installations in catalog defaults.
- Local SemVer propagation, strict tracked lock audit, initial lock workflow and CI-gated OCI publishing.
- Expanded static/render checks, three-minor PostgreSQL CI, Kafka/RabbitMQ smoke tests and scheduled OTLP ingestion workflow.
- Offline release candidate: actual upstream resolution, Helm rendering and runtime validation pending.

## 0.2.0
- Native dependency-oriented Helm catalog replacing the initial custom release generator.

## platform-apps 0.1.1

- Add backed disabled HTTP Helm recipes to the passive catalog
- Add an opt-in controller-only overlay for the minimal Authentik PostgreSQL path

## platform-apps 0.1.2

- Rehome chart-owned examples and adoption guidance

## platform-apps 0.1.3

- Add disabled local git-helm catalog recipes for security, tenants, access, delivery, postgresql and networking; add global namespaceDefaults and unitDefaults

## platform-apps 0.1.4

- Update the Harbor compatibility note to reflect its current upstream minimum Kubernetes version; this documentation-only source change does not establish live compatibility or artifact publication.
