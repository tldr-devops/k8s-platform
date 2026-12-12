# Changelog

> Historical repository-change notes. These project-level entries describe
> earlier source snapshots; they are not a current chart inventory or evidence
> that OCI artifacts were published. Current chart identities and per-chart
> versions are defined by `Chart.yaml` and summarized in [the catalog](docs/catalog.md).

## Unreleased

- Retire the `platform-argocd` and `platform-fluxcd` source compositions and add standalone `platform-apps` plus optional `gitops-repo` structure generation. Move Gateway CRD and OTel delivery into the passive app catalog; exact Git/HTTP/Flux-OCI pins are validated and rendered into native controller fields. The `application` workload chart remains retired. This source change does not publish artifacts or perform a live ownership migration; historical ADRs identify the superseded provider-specific design.
- `applications` 0.1.1 drops its `application` subchart dependency and the `workload.enabled` option; its Jobs, CronJobs and StatefulSets templates are unchanged. The obsolete `Chart.lock` is removed because no dependencies remain.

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
