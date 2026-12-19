# k8s-platform: Production-Platform Requirements

**Status:** Draft for review; proposed operational targets, not approved release gates.  
**Audience:** Consumer-organization owners, platform operators, release maintainers, security reviewers, and QA.  
**Scope:** Production-facing requirements PR-01 through PR-25, responsibility boundaries, acceptance scenarios, current source evidence, gaps, and organization-owned decisions.  
**Out of scope:** Production certification, customer-specific policy, numeric SLO/RPO/RTO commitments, and runtime implementation changes.

This specification preserves PR-01 through PR-25 and their operational intent. Each requirement distinguishes its **target** from **current evidence**. Requirements remain proposals until reviewed by the responsible consumer organization; source code or a workflow definition does not by itself satisfy a production target. The companion [functional specification](01-functional-requirements.md) records FR-01 through FR-15. The [architecture overview](00-overview-and-architecture.md) describes the current source catalog and local validation limits.

## 1. Terms and responsibility model

| Term | Meaning |
| --- | --- |
| **Target** | Proposed consumer or production behavior. It is not a present implementation guarantee. |
| **Evidence status** | `described` for source/docs/workflow definitions; `validated` for static/schema checks; `executed` for tests/experiments that ran; `not checked` for unavailable or unperformed runtime/hosted evidence. |
| **TBD — decision owner** | No numeric or policy value is invented; the consumer organization assigns an owner and approves a value. |
| **Gap** | Work or evidence needed to demonstrate the target. A documented procedure is not a live test. |

Responsibilities used below:

- **Chart maintainer:** owns package metadata, schemas, templates, dependency pins, and chart-level validation.
- **Release maintainer:** prepares a reviewed source SHA and artifact evidence; repository files do not name a particular human or grant release authority.
- **Consumer platform operator:** supplies cluster prerequisites, namespaces, identities, secret backends, network enforcement, storage, reconciliation ownership, and operations.
- **Consumer organization:** approves access policy, residual risk, release roles, compliance requirements, support coverage, recovery targets, and production qualification.
- **Security reviewer / QA:** independently reviews relevant supply-chain/security risks and runs the approved tests; existence of a workflow is not evidence that a person performed these roles.

All requirements below are **Proposed**. Priority indicates review order, not an approved service commitment. Relationship references use the stable FR IDs in [the functional specification](01-functional-requirements.md).

## 2. Production requirements (PR-01–PR-25)

### Theme 1 — Tenant security and namespace ownership

#### PR-01 — Isolate tenant workloads by namespace

- **Target:** Each tenant workload runs in a dedicated namespace and cannot read another tenant's namespace-scoped Secret/PVC or assume its ServiceAccount authority. The `security-profile=workload` label selects the documented admission baseline; `tenant`, `owner`, and `data-classification` labels describe ownership/classification and are not authorization controls.
- **Responsibility:** Consumer platform operator owns namespace creation, labels, RBAC, and network enforcement; the organization approves exceptions.
- **Priority:** High.
- **Acceptance scenarios:** (1) Effective RBAC checks show tenant A cannot read tenant B's Secrets. (2) Render/policy checks reject cross-namespace Secret/PVC references where applicable. (3) Network tests verify allowed and denied tenant traffic. (4) Every cross-tenant exception names an approver and scope.
- **Evidence status:** `described` for namespace classes and policy scope; `not checked` for the disposable-kind test, effective isolation, and enforcing-CNI behavior. The test is defined in `.github/workflows/ci.yaml` but was not run by this review.
- **Relationship:** Extends FR-06/FR-07 with effective identity, storage, and network isolation.

#### PR-02 — Consumer-owned credentials

- **Target:** Production credentials are held by a consumer-selected secret manager/ESO/Sealed Secrets or equivalent. Use reference-based inputs where the selected chart supports them; do not store plaintext production credentials in Git.
- **Responsibility:** Organization owns the credential policy and rotation requirements; consumer platform operator configures the backend and references; chart maintainers document supported inputs.
- **Priority:** High.
- **Acceptance scenarios:** (1) Consumer values contain approved references or an explicitly reviewed secret-aware interface. (2) Rendered output for the selected chart is checked for exposure in ConfigMaps, manifests, archives, and controller release data. (3) Consumer documentation names the credential-rotation owner and procedure.
- **Evidence status:** `described` for supported Secret references and the ClickStack caveat; `not checked` for an exhaustive consumer-values or rendered-secret audit. The catalog does not guarantee that every upstream chart accepts references only. Relates to FR-08.

#### PR-03 — Classify namespaces and preserve ownership

- **Target:** Classify platform/infrastructure and tenant namespaces, apply security labels, and establish platform ownership before dependent Pods or routes are created. Do not enroll built-in namespaces as tenants. Review existing resources and owner approval before changing an existing namespace's class.
- **Responsibility:** Consumer platform operator owns namespace inventory and labels; the organization approves exceptions and ownership changes.
- **Priority:** High.
- **Acceptance scenarios:** (1) Labels and namespace security resources exist before selected workloads. (2) Changes to infrastructure namespace class have an administrator decision record. (3) Existing namespace resources are inventoried before tenant enrollment. (4) Labels such as `tenant`, `owner`, or `cost-center` are not treated as authorization by themselves.
- **Evidence status:** `described` for namespace maps and trust boundaries; `not checked` for complete cluster inventory and ownership approval, which are consumer responsibilities. Relates to FR-06/FR-07.

### Theme 2 — Identity and access

#### PR-04 — Shared identity and mandatory MFA target

- **Target:** When enabled, Authentik-to-Argo CD OIDC uses approved groups and mandatory MFA; local admin, anonymous access, and browser exec remain disabled as configured. Authentik login alone does not grant Argo CD administrator rights.
- **Responsibility:** Consumer platform operator configures the OIDC endpoints and Kubernetes API authentication; the organization approves groups and roles; chart maintainers provide the adapter.
- **Priority:** High.
- **Acceptance scenarios:** (1) Render includes the MFA/group/redirect contract and `policy.default: role:none`. (2) Unknown groups receive no Argo CD rights. (3) Kubernetes API group authentication is configured separately before group names are used in RoleBindings. (4) Live login, MFA, secret rotation, and recovery are exercised in the representative environment.
- **Evidence status:** `executed` for local render/structure tests; `not checked` for live OIDC/MFA/rotation/recovery. `docs/authentication.md` and `tests/test_auth_render.py` describe the tested contract. Relates to FR-09.

#### PR-05 — Separate RBAC duties and define break-glass

- **Target:** Separate chart maintenance, consumer platform operation, tenant development, and organization administration. Tenant developers cannot mutate Routes, NetworkPolicies, RBAC, or platform ServiceAccounts. Controller credentials are not given to tenant ServiceAccounts. The organization defines a time-bounded break-glass process.
- **Responsibility:** Organization owns role policy and emergency access; consumer platform operator grants roles and validates effective permissions; chart maintainers supply bounded role templates.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Tenant roles are read-only for HTTPRoutes and cannot mutate security/RBAC resources. (2) NetworkPolicies, Gateways, ReferenceGrants, RBAC, and platform ServiceAccounts remain platform-owned. (3) Break-glass authorization, use, revocation, and evidence retention are documented. (4) Review the complete effective permission set because Kubernetes RBAC grants are additive.
- **Evidence status:** `described` for optional role templates and ownership; `not checked` for consumer break-glass procedures and full live RBAC evaluation. Relates to FR-06/FR-07.

### Theme 3 — Policy and network

#### PR-06 — Default-deny network policy and host boundary

- **Target:** Protected workload namespaces deny ingress/egress by default except explicitly approved flows, including DNS to selected resolvers. An enforcing CNI is required. Node metadata, host networking, and cloud firewall controls remain outside chart-level NetworkPolicy guarantees.
- **Responsibility:** Consumer platform operator selects/enforces the CNI and network rules; organization approves exceptions; chart maintainers provide policy templates.
- **Priority:** High.
- **Acceptance scenarios:** (1) In a selected protected namespace, test allowed DNS and approved dependencies and denied ingress/egress. (2) Review `extraIngress`/`extraEgress` as platform-admin-owned additive rules. (3) Document compensating controls for node-originated/host traffic. (4) A bare catalog install is not accepted as a protected production configuration.
- **Evidence status:** `described` for policy scope and enforcement limits; `not checked` for live DNS/allow/deny/cross-tenant packet tests. Relates to FR-06/FR-07.

#### PR-07 — Govern Gateways and application routes

- **Target:** Routes use the central inventory, are private by default, and reject duplicate hosts. Tenant defaults select the private Gateway and do not silently enable a public Gateway. `auth: oidc` requires explicit `oidcConfigured: true`; Gateway, ReferenceGrant, ExternalAuth, and endpoint ownership remains with the platform operator.
- **Responsibility:** Consumer platform operator owns route inventory and OIDC confirmation; chart maintainers provide schema and templates.
- **Priority:** High.
- **Acceptance scenarios:** (1) Required hostname, namespace, service name/port, and auth fields validate. (2) `auth: none` requires explicit anonymous consent; `auth: external` has an explicit external-auth configuration. (3) A route label is not accepted as proof that an application implements OIDC. (4) Rendered Gateway and exposure are reviewed before reconciliation.
- **Evidence status:** `executed` for local schema/render tests; `not checked` for live route/TLS/DNS reachability and application authorization. Relates to FR-10.

#### PR-08 — Scope egress to external APIs and identity providers

- **Target:** Allow egress per dependency (database, telemetry endpoint, OIDC issuer, or external API) rather than opening all namespaces or private networks. NodeLocal DNS and host-network DNS need provider-specific rules; do not use `0.0.0.0/0` as a fallback.
- **Responsibility:** Consumer platform operator owns egress integration rules; the organization approves required external destinations.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Each external connection has a named destination and rule. (2) No broad catch-all rule substitutes for missing provider-specific DNS. (3) Validate DNS, permitted route, blocked route, and cross-tenant traffic in the data plane.
- **Evidence status:** `described` for policy limits and exceptions; `not checked` for live data-plane tests. Relates to PR-06.

### Theme 4 — Supply chain and release

#### PR-09 — Verify chart artifact identity

- **Target:** For a selected chart, verify the OCI manifest digest and package archive SHA-256 against retained publication evidence before consumption. Require real Helm-generated `Chart.lock` files tracked at the intended source SHA. A hash learned only from an unauthenticated first fetch detects later changes but does not authenticate that initial artifact.
- **Responsibility:** Release maintainer prepares evidence; organization approves sources and trust roots; consumer verifies the exact digest before rollout.
- **Priority:** High.
- **Acceptance scenarios:** (1) Publication evidence records package name/version, source commit, archive SHA-256, and OCI manifest digest. (2) A mismatched archive/digest blocks promotion. (3) Locks are tracked and unchanged at the target SHA. (4) Consumers use independently reviewed publication evidence rather than treating a chart tag or lock as a signature.
- **Evidence status:** `described` for the publication workflow's package-once, artifact-transfer, SHA check, and run-summary fields; `not checked` for an actual publication or registry result. No artifact signature/provenance attestation or consumer-side digest enforcement is established; external tag immutability is unverified. The registry preflight is not atomic with writers outside its per-chart concurrency group. Relates to FR-15.

#### PR-10 — Release authority and review roles

- **Target:** Each release has an assigned release maintainer and security reviewer; they review a frozen source SHA, chart version, dependencies, applicable advisories, chosen artifact, and unresolved high/critical findings. Record who approved and why before publishing.
- **Responsibility:** Organization names approvers; release maintainer prepares the artifact; security reviewer assesses material provenance and security risks.
- **Priority:** High.
- **Acceptance scenarios:** (1) The two review roles are assigned for each release. (2) Release uses successful CI for the exact SHA and unchanged tracked locks. (3) Retain source SHA, chart coordinate, archive SHA, OCI digest, review scope, and unresolved-finding disposition. (4) Confirm protected-branch and release-environment controls rather than inferring them from workflow references.
- **Evidence status:** `described` for workflow stages; `not checked` for hosted branch rules, environment reviewers, human release/security assignments, and their enforcement. The chart-version propagation step in `ci.yaml` is pull-request-only; a push to `main` skips that step. Relates to PR-09.

#### PR-11 — Review approved dependency sources

- **Target:** Review every direct chart repository/name pair and update `ci/approved-chart-sources.json` through the approved review process before adding or changing a direct dependency source. Do not interpret this allowlist as an audit of every transitive chart or container image.
- **Responsibility:** Chart/release maintainers maintain the direct-source list; the organization approves source-policy changes.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Every current direct remote dependency has an approved repository/name pair. (2) New or changed pairs have documented source/ownership review. (3) Missing provenance/signature or image coverage is recorded as a gap, not reported as clean.
- **Evidence status:** `executed` for direct source-pair tests; `not checked` for transitive artifact provenance, container image provenance, vulnerability status, or signatures. Relates to PR-09/PR-10.

### Theme 5 — Deployment and lifecycle

#### PR-12 — Stage lifecycle prerequisites

- **Target:** Prepare infrastructure namespaces; establish CRDs and controllers; verify readiness; then install dependent custom-resource instances as separately owned releases. Do not treat manifest order or one umbrella as a readiness guarantee.
- **Responsibility:** Consumer platform operator stages and checks dependencies; chart maintainers document boundaries.
- **Priority:** High.
- **Acceptance scenarios:** (1) Required CRDs are Established before their custom resources. (2) The controller is Ready before dependent instances. (3) A provider-specific procedure stores the observed readiness evidence. (4) One reconciler per release is selected and its prerequisites are prepared.
- **Evidence status:** `described` for staged patterns and selected workflow tests; `not checked` for a general consumer rollout. There is no Crossplane composition. Relates to FR-04/FR-05.

#### PR-13 — Roll out in consumer-controlled stages

- **Target:** Consumer organization selects timing, canary/batch size, and rollout approval. Before changing stateful releases, compare rendered output with deployed state, including images, CRDs, hooks, RBAC, PVCs, and deletions; verify backups and recovery first.
- **Responsibility:** Consumer deployment owner chooses timing/batches and performs comparison; organization approves rollout risk.
- **Priority:** High.
- **Acceptance scenarios:** (1) No forced catalog upgrade occurs. (2) Rendered changes and possible deletes are reviewed against the current installation. (3) State backups and restore procedures are verified before stateful changes. (4) Consumer retains the prior reviewed source/artifact where rollback is appropriate.
- **Evidence status:** `described` for rollout/recovery responsibilities; `not checked` for a consumer installation or rollout. Relates to PR-17/PR-18.

#### PR-14 — Rollback and recovery without automatic persistent-resource pruning

- **Target:** Do not use automatic prune/uninstall of persistent services as an ownership-transfer or rollback shortcut. A prior artifact may reintroduce a vulnerability and does not undo CRD schema changes, hooks, database migrations, or persistent data changes. Choose rollback, fix-forward, or restore only after compatibility and security review.
- **Responsibility:** Consumer platform operator decides and executes the procedure; organization approves recovery risk.
- **Priority:** High.
- **Acceptance scenarios:** (1) Persistent PVCs/custom resources are not automatically pruned to move ownership. (2) The plan identifies a responsible owner and checks state/data compatibility. (3) Review CRD, hook, and migration rollback limitations separately. (4) Argo/Flux deletion behavior and application/release ownership are reviewed before removing a source.
- **Evidence status:** `described` for non-pruning/ownership boundaries; `not checked` for live rollback/recovery. The Argo composition sets no Application finalizer, so deletion can orphan resources; Flux HelmRelease removal has release lifecycle consequences. Relates to FR-13.

### Theme 6 — SLOs and observability

#### PR-15 — Keep SLO/SLI values organization-owned

- **Target:** Availability, latency, error-rate, and recovery objectives are set by the consumer organization and remain `TBD — decision owner` until approved. The catalog makes no numeric SLA/SLO commitment. Telemetry is opt-in and its endpoint is consumer-configured; logs, metrics, and traces are separate settings.
- **Responsibility:** Organization approves SLO/SLI; consumer platform operator configures telemetry and endpoint; chart maintainers provide optional templates.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) No target value is invented. (2) `global.platform.telemetry.enabled` remains false unless the consumer enables it. (3) Export destination and credential are supplied by the consumer. (4) A telemetry integration test is not treated as an SLO measurement.
- **Evidence status:** `described` for telemetry defaults and optional collection; `not checked` for service SLOs or production telemetry coverage. Relates to FR-14.

#### PR-16 — Define alerts and escalation in the consumer environment

- **Target:** Consumers define alerts for controller readiness, reconciliation, and stateful service/data health. Escalation contacts and support hours remain `TBD — decision owner`; absence of an alert does not establish absence of an incident or an SLA.
- **Responsibility:** Consumer platform operator configures alerts; organization owns support hours and escalation contacts.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Alerts cover relevant controllers, CRDs, and enabled stateful instances. (2) Ownership and escalation path are documented. (3) Monitoring is not represented as an SLA guarantee.
- **Evidence status:** `described` for the scheduled/manual ClickStack OTLP test; `not checked` for service alerts or escalation coverage. Consumer alert rules are not supplied as an organization-wide runbook.

### Theme 7 — State protection and recovery

#### PR-17 — Back up every enabled stateful service

- **Target:** Before production use, each enabled stateful service has a backup and separately testable restore procedure. Organization sets RPO and retention; consumer supplies storage location and credentials. Replicas and PVC retention are not backups.
- **Responsibility:** Consumer platform operator configures schedules/ObjectStores and tests restores; organization approves RPO/RTO/retention.
- **Priority:** High.
- **Acceptance scenarios:** (1) `backup.retention: 30d` is treated only as the current shared template default, not an approved production target. (2) Consumer configures a real backend and Secret references separately. (3) A restore result is checked against organization-approved recovery objectives.
- **Evidence status:** `described` for template values and provider-specific requirements; `not checked` for backup/restore. `charts/generators/gitops-repo/v0/values.yaml` has `backup.required: true`, `retention: 30d`, and `storageLocation: default`. Relates to FR-12.

#### PR-18 — Maintain provider-specific restore procedures

- **Target:** Each enabled stateful provider has a documented and tested recovery procedure before production changes. The provider-selection documentation includes PostgreSQL/Barman Cloud, MySQL PXC, MongoDB Percona, ClickHouse/Keeper Altinity, Kafka/Strimzi, RabbitMQ, Ceph/Rook-Ceph, and Valkey; this list is not a claim that each is a local chart root. Upgrade controllers before dependent CRs where upstream requires it, and do not infer database major-upgrade safety from controller upgrade success.
- **Responsibility:** Consumer platform operator tests restores; organization approves recovery strategies and RPO/RTO.
- **Priority:** High.
- **Acceptance scenarios:** (1) Each enabled stateful service has its own recovery procedure. (2) Restore is tested in a representative environment before stateful changes. (3) Results are compared to approved recovery objectives. (4) Controller/CR and version-skew steps follow the selected provider's migration guidance.
- **Evidence status:** `described` for provider choices and ordering risks; `not checked` for successful restore evidence for any provider. Relates to FR-05/FR-12.

### Theme 8 — Conditional HA and disaster recovery

#### PR-19 — Treat HA/DR as topology-dependent

- **Target:** A single-node topology may be used as a reference/development configuration, but production use requires documented acceptance of no node HA/DR and organization-approved recovery objectives. Multi-node HA is provider-specific and not a universal catalog guarantee.
- **Responsibility:** Organization selects topology and accepts residual risk; consumer platform operator configures nodes, storage, and failure-domain placement.
- **Priority:** High.
- **Acceptance scenarios:** (1) For multi-node stateful workloads, placement follows the provider's topology guidance. (2) The documented PostgreSQL production pattern uses three instances plus backup configuration; other providers use their own documented requirements. (3) Single-node loss consequences and recovery objectives are recorded and approved before production use. (4) No automatic failover or cross-region recovery is promised.
- **Evidence status:** `described` for the single-node option and PostgreSQL guidance; `not checked` for HA/failure-domain tests. No Crossplane delivery composition exists. Relates to FR-04.

#### PR-20 — Define DR and cross-region recovery

- **Target:** Organization owns DR objective/RPO/RTO; no automatic failover is promised. A switch between environments or reconcilers requires a reviewed procedure that verifies state and ownership and avoids unintended uninstall/prune of the previous owner's resources.
- **Responsibility:** Organization approves DR target and residual risk; consumer platform operator writes and exercises the switch procedure.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) DR objective is approved or remains explicitly unresolved. (2) Procedure inventories desired/actual state, quiesces the prior reconciler safely, and identifies the owner of each release/resource. (3) Matching names are not treated as evidence of ownership transfer. (4) No automatic failover is claimed.
- **Evidence status:** `described` for no automatic ownership transfer and persistent-resource safeguards; `not checked` for cross-region and live handoff tests. Relates to FR-13.

### Theme 9 — Incident management

#### PR-21 — Maintain consumer incident procedures

- **Target:** Consumer incidents have a runbook, evidence-preservation steps, escalation route, and post-incident review. Support hours and contacts remain `TBD — decision owner`; 24/7 support is not promised by the chart catalog.
- **Responsibility:** Organization sets support coverage and contacts; consumer platform operator maintains and exercises the runbook.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Consumer repository has an incident runbook linking applicable backup/restore, rollback, and DR procedures. (2) Evidence is retained under the organization's incident policy. (3) Escalation contacts/hours are approved and current.
- **Evidence status:** `not checked` / gap: the catalog repository does not contain a consumer-specific incident runbook or contact matrix. This is consumer-owned.

### Theme 10 — Capacity, storage, and cost

#### PR-22 — Review capacity and storage per deployment

- **Target:** Before production use, review StorageClass/reclaim policy, failure-domain placement, capacity, and backup needs. Shared resource requests/limits and quotas are defaults, not reservations, capacity proof, or a cost commitment. Cost thresholds remain `TBD — decision owner`.
- **Responsibility:** Consumer platform operator selects storage, quotas, and capacity; organization approves cost boundaries.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) StorageClass and reclaim policy are reviewed independently. (2) Resource requests, limits, and quotas are validated against the cluster's actual capacity and workload. (3) PVC retention is not counted as backup. (4) Capacity/cost goals remain explicit until an owner sets them.
- **Evidence status:** `described` for resource defaults and storage review; `not checked` for actual cluster capacity/cost. The catalog does not reserve cluster resources or guarantee cost/capacity. Relates to PR-17.

### Theme 11 — Audit and production qualification

#### PR-23 — Preserve policy ownership and audit evidence

- **Target:** Platform administrators own namespace security labels, policies, and role grants. VAP `Deny`/`Audit` scope is limited to selected namespaces; retain audit evidence according to organization policy. The catalog does not claim SOC 2, ISO, PCI, or other compliance certification.
- **Responsibility:** Consumer platform operator maintains ownership/audit controls; organization defines retention and compliance obligations.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Tenants cannot alter platform-owned labels and policies without review. (2) Admission actions apply only to selected namespaces. (3) Audit records and retention are verified in the target cluster. (4) No certification claim is made without independent evidence.
- **Evidence status:** `described` for policy scope and ownership; `not checked` for audit storage/retention and compliance assessment, which are consumer/organization responsibilities. Relates to FR-07.

#### PR-24 — Qualify production with approved live tests

- **Target:** Production qualification includes representative live tests for OIDC/MFA, VPN, network data plane, backup/restore, and upgrades. The organization defines which tests are mandatory and who approves the result. A workflow file is not proof of a successful run or production readiness.
- **Responsibility:** Organization owns qualification/acceptance; consumer platform operator runs the tests; QA reviews evidence.
- **Priority:** High.
- **Acceptance scenarios:** (1) Required live test list and success criteria are approved. (2) Hosted CI results are inspected separately from workflow definitions. (3) Results include applicable SLO/SLI/RPO/RTO and unresolved-risk decisions. (4) No production certification is inferred from local tests.
- **Evidence status:** Local checks are recorded in [progress](implementation/progress.md); hosted run history and production qualification remain unverified here. CI defines selected kind/runtime tests, and `.github/workflows/observability.yaml` defines an OTLP check. Relates to FR-14.

#### PR-25 — Govern per-chart versions and contract changes

- **Target:** Change chart values, schema, templates, tests, and docs together. Version each package independently with SemVer; never reissue an already published chart name/version with changed content. Keep chart name unique under the shared OCI prefix. `Chart.yaml.version` identifies the package; `appVersion` is metadata and does not prove which runtime image is deployed.
- **Responsibility:** Chart/release maintainer owns versioning and publication; consumers pin the reviewed artifact and verify its digest.
- **Priority:** Medium.
- **Acceptance scenarios:** (1) Chart version is valid and incremented according to package compatibility/change policy. (2) Package name is unique. (3) Changed content receives a new chart version. (4) Version propagation and parent lock changes are reviewed for local dependencies. (5) Branch protection ensures required version checks cannot be skipped by an unreviewed direct push.
- **Evidence status:** `described` for per-chart version checks; `not checked` for branch protection and registry tag immutability. `ci.yaml` runs version propagation only for pull requests. Relates to FR-02/FR-15.

## Operational qualification gates

These are proposed acceptance gates for the applicable deployment, not current runtime evidence. Platform maintainers own versioned interfaces, documented prerequisites, package provenance, supported combinations and reproducible checks. Consumer operators own infrastructure, selected topology, effective policy, access, data and change execution; the consumer service owner signs off on risk, objectives and evidence for the installation.

| Gate | Platform-owned artifact | Consumer-owned acceptance evidence |
| --- | --- | --- |
| Compatibility (PR-12, PR-24, PR-25) | Matrix and versioned prerequisites for Kubernetes/API, CRDs, controller, provider and chart versions; smoke and negative tests. | Record exact pins, topology, dependencies and capabilities; validate manifests against target APIs and exercise readiness, access, isolation and enabled integrations. |
| Supply chain (PR-09, PR-10, PR-11) | Document approved sources, reviewed locks, source-to-artifact mapping and publication evidence. | Verify artifact/digest and image identities, review transitive dependencies and vulnerabilities, record approvals and time-bounded exceptions. An allowlist alone is not provenance. |
| Upgrade (PR-13, PR-14, PR-25) | Change/compatibility notes, supported upgrade order, rollback boundaries and known irreversible changes. | Diff resources, ownership and APIs; rehearse exact source/target versions; prove backups and roll back or restore on agreed health/integrity thresholds. Stop on unknown compatibility or unsafe data changes. |
| Backup and restore (PR-17, PR-18, PR-20) | Provider-specific guidance for captured data and metadata, required keys/access, restore order and known exclusions. | Configure and monitor backups, verify access and integrity, then restore into a clean isolated target and check application transactions, data integrity and observed recovery against approved objectives. |
| Migration and removal (PR-14, PR-18, PR-20) | Document identity, data/schema compatibility, reclaim/prune behavior and handoff limits. | Inventory ownership and retained volumes, rehearse copy/restore and cutover, quiesce or fence writes, verify integrity, preserve source/backup until approved, and stop if rollback, retention or exclusive ownership is uncertain. |

Minimum evidence packet: versioned inventory and owner map, compatibility decision, sanitized configuration and artifact identities, operating runbook (health, alerts, escalation, upgrade, backup, restore, rollback and removal), test results with target and scope, and explicit risk/exception sign-off. Confirm support per exact version, topology, provider, delivery path and test dimension (render, API, runtime, integration, upgrade, recovery); a planned or skipped check is not a pass. Single-node, multi-node and multi-cluster deployments are different qualification scopes, none automatically HA. SLO, RTO, RPO, retention and capacity are consumer-approved, not universal defaults. See the [scenario catalog](03-user-scenarios.md) for the applicable checks.

## 3. Conditional HA/DR modes

| Mode | Target status | Conditions and limits |
| --- | --- | --- |
| **Single node** | Reference/development option; production use is conditional. | Document node-loss impact, approved recovery objectives, and accepted residual risk. No HA/DR guarantee is implied. |
| **Multi-node / multiple failure domains** | Provider-specific HA target, not a catalog-wide guarantee. | Use the selected operator's topology requirements. The documented PostgreSQL pattern requires three instances and backup configuration; readiness/failover still needs live testing. |
| **Crossplane** | Not implemented in the current catalog. | No current composition or production claim. |

No mode authorizes automatic pruning of persistent services or automatic transfer of reconciliation ownership.

## 4. Organization-owned target metrics

No numeric targets are invented. The consumer organization assigns owners and decisions for each value.

| Metric / policy | Target | Decision owner |
| --- | --- | --- |
| Platform availability SLO | `TBD — decision owner` | Organization |
| Latency/error SLI | `TBD — decision owner` | Organization |
| Recovery point objective (RPO) | `TBD — decision owner` | Organization |
| Recovery time objective (RTO) | `TBD — decision owner` | Organization |
| Backup retention | `TBD — decision owner`; `30d` is only a shared default | Organization |
| Support hours and escalation contacts | `TBD — decision owner` | Organization |
| Capacity and cost limits | `TBD — decision owner` | Organization |

An unresolved target is not a guarantee or an implicit pass.

## 5. Assumptions

The production requirements inherit ASM-01–ASM-06 from [the architecture overview](00-overview-and-architecture.md#41-assumptions-and-fixed-boundaries). They add one qualification assumption:

| ID | Assumption | Evidence and status | Consequence if false | Validation / decision owner |
| --- | --- | --- | --- | --- |
| ASM-07 | The consumer organization identifies the required live/hosted qualification tests and approves their evidence separately from local checks. | Workflow definitions and local test output exist; hosted and production run history was `not checked` in this review. | Repository tests could be mistaken for production qualification. | Consumer organization and QA; owner unassigned until named. |

## 6. Open decisions

1. Who approves organization-specific SLO/SLI, RPO/RTO, retention, support hours, capacity/cost limits, and residual single-node risk?
2. Which live tests and evidence records are mandatory for production qualification?
3. Which restore procedures are required for each stateful provider and how often are they exercised?
4. Which release controls are configured outside this repository: protected branches, required checks, reviewers, tag immutability, provenance attestations, and consumer digest verification?
5. Does each consumer require a shared values-layering convention, and who approves its semantics?
6. Do reviewers agree that PR-01–PR-25 refine rather than silently override FR-01–FR-15?

## 7. Risk register

| ID | Risk | Mitigation |
| --- | --- | --- |
| R-PR-01 | Proposed requirements are mistaken for production readiness evidence. | Keep targets and current evidence separate; require organization approval and live tests. |
| R-PR-02 | Unapproved numeric targets are treated as service commitments. | Leave metrics `TBD — decision owner` until approved. |
| R-PR-03 | Single-node is treated as production HA/DR. | Require explicit residual-risk acceptance and recovery objectives. |
| R-PR-04 | Ownership changes trigger persistent-resource deletion. | No automatic prune; inventory owners and state before any handoff. |
| R-PR-05 | Local tests/workflow definitions are mistaken for live qualification. | Report exact results, skips, and unverified hosted/runtime checks. |
| R-PR-06 | Tenant RBAC grants accumulate through additive roles. | Review complete effective permissions and deny tenant mutation of platform-owned resources. |

## 8. Specification acceptance criteria

1. PR-01 through PR-25 retain stable IDs and each has a target, responsible role, priority, observable acceptance scenarios, current evidence, and gap.
2. Evidence distinguishes source definitions, local test results, hosted workflow results, and live production verification.
3. Organization-owned thresholds remain `TBD — decision owner`; no compliance, availability, support, or recovery guarantee is fabricated.
4. No requirement implies a Crossplane composition, native umbrella, automatic owner transfer, or automatic persistent-resource pruning exists.
5. Links and paths point to current source or clearly labeled historical records.

## 9. Source mapping

| ID | Current source | Evidence boundary |
| --- | --- | --- |
| PR-01 | `docs/security.md`, `.github/workflows/ci.yaml`, `tests/ci-security-admission.py` | Policy scope documented; hosted/runtime result not checked here. |
| PR-02 | `docs/authentication.md`, `docs/lifecycle.md`, `charts/capabilities/secrets/v0/README.md` | Secret interfaces vary by chart. |
| PR-03 | `docs/security.md`, `charts/capabilities/tenants/v0/README.md` | Consumer namespace inventory is external. |
| PR-04 | `docs/authentication.md`, `tests/test_auth_render.py` | Local render tests only; no live login/MFA. |
| PR-05 | `docs/security.md`, `charts/capabilities/tenants/v0/README.md` | Consumer break-glass procedure is not supplied. |
| PR-06 | `docs/security.md`, `.github/workflows/ci.yaml` | No data-plane test executed in this review. |
| PR-07 | `docs/settings.md`, `charts/generators/gitops-repo/v0/values.schema.json` | Schema/render checks do not prove external route behavior. |
| PR-08 | `docs/security.md` | No live egress policy test. |
| PR-09 | `.github/workflows/publish.yaml`, `scripts/check-locks.sh`, `docs/release-and-security-updates.md` | Workflow definition only; no artifact was published or registry checked in this review. |
| PR-10 | `.github/workflows/ci.yaml`, `.github/workflows/publish.yaml`, `docs/release-and-security-updates.md` | Branch/environment protection and named reviewers are external. |
| PR-11 | `ci/approved-chart-sources.json`, `tests/test_provider_selection.py` | Direct source pairs only; no transitive/image audit. |
| PR-12 | `docs/lifecycle.md`, composition READMEs, `.github/workflows/ci.yaml` | No general consumer rollout or hosted run checked. |
| PR-13 | `docs/release-and-security-updates.md` | Consumer rollout was not observed. |
| PR-14 | `README.md`, `docs/lifecycle.md`, composition READMEs | No live rollback/ownership handoff. |
| PR-15 | `charts/generators/gitops-repo/v0/values.yaml`, `docs/catalog.md`, `.github/workflows/observability.yaml` | No SLO/production telemetry coverage. |
| PR-16 | `.github/workflows/observability.yaml` | OTLP ingestion test definition is not alert/escalation evidence. |
| PR-17 | `charts/generators/gitops-repo/v0/values.yaml`, `docs/lifecycle.md` | No backup or restore run performed. |
| PR-18 | `docs/operator-selection.md`, `docs/lifecycle.md` | Provider selection is not provider-specific restore evidence. |
| PR-19 | `tests/fixtures/bundles/minimal-single-node.yaml` (CI-only), `docs/lifecycle.md` | No HA/failure-domain test. |
| PR-20 | `README.md`, `docs/lifecycle.md` | No DR or ownership transfer executed. |
| PR-21 | No catalog source; consumer runbook is a gap | Organization/consumer-owned. |
| PR-22 | `docs/security.md`, `docs/lifecycle.md`, `charts/generators/gitops-repo/v0/values.yaml` | Defaults are not capacity/cost guarantees. |
| PR-23 | `docs/security.md`, `tests/ci-security-admission.py` | Audit retention/compliance are external; API tests not run here. |
| PR-24 | `Makefile`, `ci/README.md`, `.github/workflows/`, `ci/matrix.json` | Local `make validate` result only; no hosted/production result checked. |
| PR-25 | `scripts/version-charts.py`, `.github/workflows/ci.yaml`, `docs/release-and-security-updates.md` | Version step is PR-only; branch protection/tag immutability are external. |
