# k8s-platform: Overview and Architecture

**Status:** Phase 01 specification; distinguishes current source contracts from proposed product behavior. It is not production qualification.
**Audience:** Repository maintainers, chart consumers, platform operators, release maintainers, and QA.  
**Scope:** Repository architecture, package discovery, delivery boundaries, shared configuration, operational constraints, and evidence limits.  
**Out of scope:** A customer installation, production certification, release approval, and implementation changes.

This document describes observable repository behavior separately from proposed production targets. A chart, test, or workflow definition is not proof of a deployed service or a successful hosted workflow. See [functional requirements](01-functional-requirements.md) and [production-platform requirements](02-production-platform-requirements.md) for stable requirement IDs and target/evidence gaps.

**Mission:** Make Kubernetes applications and their service dependencies independently adoptable and portable across qualified environments, providers, and delivery methods without rewriting the base application description. Newcomers need an offline preview and a path to their first workload; application teams need repeatable configuration and binding; platform operators and SREs need ownership, rollout and recovery controls; maintainers and QA need verifiable artifact and compatibility boundaries. The [scenario catalog](03-user-scenarios.md) describes the supported scope and gaps, not a guarantee of all combinations.

## 1. Evidence terms

| Term | Meaning |
| --- | --- |
| `validated` | A named parser, schema, or static tool ran successfully in this review. This does not imply a hosted CI run, a live cluster, or production readiness. |
| `executed` | A test or experiment actually ran; report its environment, command, observed result, and scope. |
| `described` | Current source or documentation defines the behavior, but this review did not independently exercise it. |
| `not checked` | No evidence was collected in this review; the check may require a cluster, external service, registry, or organization decision. |
| **Target** | A proposed consumer or production requirement. It is not an implemented guarantee unless matching evidence is cited. |

## 2. Current repository architecture

### 2.1 Chart catalog

`charts/` contains **24 local chart roots**. `scripts/chart_paths.py --list` is the current resolver, and `tests/test_catalog.py` checks the root count and package identity. The roots are grouped by role: capabilities, operators, stateful instances, agents, integrations, CRDs, shared helpers, compositions, and generators. `platform-apps` is the application composition; `gitops-repo` is an optional repository structure generator. A directory is a package root only when it has its own `Chart.yaml` and is discovered by the bounded chart-root resolver.

Most roots use `charts/<domain>/<package>/vN`; `platform-apps` uses `charts/compositions/platform-apps/<major>/<minor>`. Neither layout is an OCI path or application version. Each package has its own SemVer in `Chart.yaml`; there is no repository-wide chart version. Use the resolver for package discovery.

Harbor is represented by the disabled-by-default `platform-apps.catalog.harbor` recipe, which pins the official upstream chart to `1.19.4`. It is not a local chart root or a local package to publish. The [catalog guide](../docs/catalog.md) is the human-readable package index. The version pin is not an artifact-identity guarantee.

### 2.2 Delivery and ownership

| Method | Current repository contract | Boundary |
| --- | --- | --- |
| Standalone Helm chart | Install an individual package and manage its dependencies with native Helm. Operators and stateful instances can be separate releases. | There is no native Helm umbrella chart and no custom deployment CLI or controller. Helm composition does not itself guarantee CRD/controller readiness. |
| Application composition | The standalone `platform-apps` chart composes an opt-in catalog and preset into native Argo CD or Flux delivery resources. Git sources use a commit SHA, HTTP Helm sources use an exact version, and Flux OCI sources use a digest through `OCIRepository.spec.ref.digest`. | The chart does not install controllers, create credentials, register clusters, or establish RBAC/CRDs. No OCI digest is claimed for Argo sources. The consumer chooses one reconciler to own each release. |
| Repository structure | The optional `gitops-repo` generator materializes org/controller/bootstrap/cluster structure, one editable cluster-default values file for each enabled bundle, and a source-pinned `platform-apps` link. Argo reads the file through a second Git source; Flux reads it through native Kustomize ConfigMap generation and `HelmRelease.spec.valuesFrom`. | It does not own application recipes or emit their Argo/Flux delivery resources. Generated files are not applied; controller bootstrap/credentials and the root Git branch remain consumer-owned. Active Argo bundles require a tracking `repository.branch` for committed default edits to be reconciled. `platform-apps` also works without this scaffold. |

No provider-specific composition charts, native Helm umbrella, Crossplane composition, or `platform-gitops` mode switch are shipped. Choose one reconciler to own each release; the repository does not move an existing release or resource between owners. Review the [lifecycle guide](../docs/lifecycle.md) before changes to persistent resources. No forced upgrades or automatic pruning of persistent services are supported project policies.

### 2.3 Shared values and release inputs

`charts/generators/gitops-repo/v0/values.yaml` and its `values.schema.json` `definitions.globalContract` are the packaged canonical source. `scripts/sync-common.py` projects the full contract into the `platform-apps` resolver and sparse, chart-specific values/schema into standalone consumers based on direct templates and local helper reads. Its `--check` mode guards those projections and is part of CI. No other local chart retains a blanket full-contract clone; the standalone resolver remains separate from the `platform-apps` layering API.

No repository-wide workload release profile is shipped. Cross-chart values under `tests/fixtures/` are synthetic test inputs only; consumers provide each independent release its own values and applicable `global` settings. The `platform-apps` preset is chart-specific and separate from topology; its scoped resolver applies cluster `global`, namespace and unit partial overlays, explicit supported component projections, and existing application `values` last. `nodeSelector: {}` and `tolerations: []` clear inherited scheduling fields. Components are opt-in; external charts receive no arbitrary platform global object. Examples under the two GitOps charts use synthetic `.invalid` endpoints and format-only pins, not deployable inputs.

This cluster/namespace/unit resolver is specific to the `platform-apps` composition, not a universal values-layering API for ordinary standalone Helm releases. The generator keeps cluster defaults editable and connected to both native reconcilers; it does not introduce a custom deployment CLI/controller or install workloads.

### 2.4 Security and operational boundaries

- Packaged shared defaults in `charts/generators/gitops-repo/v0/values.yaml` include `psaVersion: v1.34`, read-only root filesystem, disabled service-account token automount, and disabled user namespaces. The embedded schema accepts PSA versions 1.34–1.36. Standalone charts receive only consumed fields; these values are inputs to chart templates, not proof that every upstream pod enforces each setting.
- The security capability's admission baseline is opt-in. Consumers explicitly select it with chart-specific values; common values do not silently enable it. Its ValidatingAdmissionPolicies select namespaces with the configured security-profile label and cover the documented Pod, Service, and HTTPRoute scope. They do not automatically select every controller namespace.
- `docs/security.md` documents tenant/infrastructure namespace boundaries, RBAC ownership, network policy limits, exceptions, and the need for an enforcing CNI. Native NetworkPolicy templates do not prove data-plane enforcement or node/host isolation.
- Secret references are used where a chart supports them. This is not a guarantee that every upstream chart accepts references only: for example, the ClickStack documentation warns that password values can persist in Helm release data and rendered manifests. Real credentials, customer endpoints, and organization-specific roles belong in a consumer environment, not this template repository.
- The Authentik-to-Argo CD integration has render/structure tests. Those tests do not establish live OIDC login, MFA, secret rotation, or recovery. Likewise, a configured route or VPN template does not prove external DNS, public exposure, or connectivity.
- `global.platform.backup.retention: 30d` is a template default, not an approved production retention target or evidence of backup/restore. Replication and retained PVCs are not backups. Each stateful product requires an independently reviewed recovery procedure.

See [security](../docs/security.md), [authentication](../docs/authentication.md), [connectivity](../docs/connectivity.md), and [settings](../docs/settings.md) for package-level contracts and limitations.

## 3. Build, CI, and release evidence

### 3.1 Evidence records

Use the [implementation progress record](implementation/progress.md) for checkout-specific results. Release checks must identify the exact candidate and base; local success does not establish remote lock resolution, hosted controls, publication, or runtime support.

### 3.2 Workflow and publication limits

The repository defines CI, observability, and OCI publication workflows. `ci/matrix.json` pins kind node images for Kubernetes 1.34, 1.35, and 1.36. The CI definition includes disposable-cluster checks for security admission/RBAC, PostgreSQL, Sealed Secrets, Kafka, and RabbitMQ; the scheduled observability workflow checks OTLP trace ingestion. Workflow definitions are not evidence that a hosted run succeeded, and they do not prove production behavior.

The publication workflow requires successful CI for the exact commit and a strict lock check. It packages the selected chart once, transfers the archive as a workflow artifact, verifies its SHA-256 before push, and records the archive SHA-256 and Helm-returned OCI manifest digest in the run summary. Consumers still need to review and pin verified artifacts. Registry tag immutability, hosted branch protection, required-check configuration, release-environment reviewers, and consumer-side digest enforcement are not established by repository files. The chart version-propagation check in `ci.yaml` is limited to pull-request events, so the exact-commit check alone does not prove that this check ran for a push to `main`.

`ci/approved-chart-sources.json` is a direct repository/name allowlist. It does not establish transitive dependency provenance, image provenance, vulnerability status, or a signed artifact attestation.

## 4. Assumptions, decisions, and open items

### 4.1 Assumptions and fixed boundaries

| ID | Assumption / boundary | Evidence and status | Consequence if false | Validation / decision owner |
| --- | --- | --- | --- | --- |
| ASM-01 | Consumers supply real endpoints, registry references, credentials, tenant identities, storage classes, and backup locations outside the catalog. | `README.md` and synthetic consumer examples; `assumed` for each consumer. | Example values may fail or expose credentials/consumer data. | Consumer platform operator. |
| ASM-02 | The consumer prepares Kubernetes runtime, CNI, DNS, CSI, and external services. | `docs/lifecycle.md`; `assumed`, not checked for any particular cluster. | Charts may fail to schedule, network, mount storage, or resolve dependencies. | Consumer platform operator. |
| ASM-03 | Namespaces, CRDs, and controllers are staged and verified before dependent custom resources; stateful instances remain separately owned. | `docs/lifecycle.md` and chart READMEs; `described`, live status not checked. | Combined rollouts may fail or change ownership/state unexpectedly. | Consumer platform operator. |
| ASM-04 | Exactly one reconciliation owner is selected for each release; this does not require one delivery method for the whole environment. | Root README, `platform-apps` chart README and `docs/lifecycle.md`; `described`. | Overlapping reconcilers may conflict or delete resources. | Consumer platform operator. |
| ASM-05 | Single-node deployment is a possible reference topology, not an HA/DR guarantee. | `tests/fixtures/bundles/minimal-single-node.yaml` (CI-only) and `docs/lifecycle.md`; `described`, no failure test executed. | Node loss may cause service/data unavailability beyond an unapproved objective. | Consumer organization approves the topology and residual risk. |
| ASM-06 | SLO/SLI, RPO/RTO, support hours, capacity, and cost targets remain `TBD — decision owner`; no values are invented here. | No approved values are established in repository source; `unknown`. | No measurable production acceptance or service commitment can be inferred. | Consumer organization; owner unassigned until named. |

### 4.2 Open decisions

1. Which consumer-organization roles approve SLO/SLI, RPO/RTO, backup retention, support hours, and residual single-node risk?
2. Which live tests are mandatory for a given production qualification, and who records and accepts their results?
3. Which stateful-provider recovery procedures are required and how is each restore result retained as evidence?
4. Which release controls (branch protection, required checks, reviewers, tag immutability, artifact attestations) are configured outside this repository?
5. **Resolved for platform-apps only:** use canonical chart/cluster `global`, namespace, unit, explicit component projection, then existing application `values`; do not present this as a universal standalone-release merger. See [settings](../docs/settings.md) and the platform-apps README. Broader chart migration remains deferred.

### 4.3 Risks

| ID | Risk | Mitigation / evidence boundary |
| --- | --- | --- |
| R-01 | A source catalog is mistaken for a ready-to-run customer installation. | State that examples are synthetic; consumers own real configuration and qualification. |
| R-02 | Shared values or policy templates are mistaken for universal pod/network enforcement. | Describe each chart's scope and require runtime/CNI validation where applicable. |
| R-03 | Local test success is mistaken for hosted CI or production qualification. | Report exact local test count and skips; do not infer hosted or live results. |
| R-04 | A chart archive or tag is consumed without checking artifact identity. | Pin the verified OCI manifest digest and retain/check the publication evidence; repository files do not establish tag immutability. |
| R-05 | Backup defaults or replicas are treated as verified recovery. | Require product-specific backup/restore plans and retained restore-test results. |

## 5. Source map

| Topic | Current source of truth |
| --- | --- |
| Package roots and domains | `scripts/chart_paths.py`, `tests/test_catalog.py`, [catalog guide](../docs/catalog.md) |
| Shared configuration and schemas | `charts/generators/gitops-repo/v0/values.yaml`, `charts/generators/gitops-repo/v0/values.schema.json`, `scripts/sync-common.py`, `tests/test_contract.py` |
| Cross-chart test inputs | `tests/fixtures/bundles/` (synthetic CI-only data) |
| Application and repository delivery composition | `charts/compositions/platform-apps/0/1/README.md`, `charts/generators/gitops-repo/v0/README.md`, `tests/ci-platform-apps.sh`, `tests/ci-gitops-generator.sh` |
| Controller capability notes | `charts/capabilities/delivery/v3/README.md`, `charts/compositions/platform-apps/0/1/README.md`, `docs/authentication.md` |
| Security, lifecycle, authentication | [security](../docs/security.md), [lifecycle](../docs/lifecycle.md), [authentication](../docs/authentication.md) |
| Dependency source policy and release | `ci/approved-chart-sources.json`, `.github/workflows/ci.yaml`, `.github/workflows/publish.yaml`, `scripts/check-locks.sh`, [release guide](../docs/release-and-security-updates.md) |

## 6. Review completion criteria

1. Source package paths and chart identities resolve through the current catalog resolver.
2. Every normative statement is identified as a current source contract, a proposed target, or a local/external evidence item.
3. No document claims live authentication, external connectivity, recovery, hosted workflow success, registry immutability, or production certification without matching evidence.
4. Consumers can find the chart-specific values/schema and the relevant lifecycle/security guide before adopting a package.

## 7. Target architecture

| Layer | Responsibility and interface |
| --- | --- |
| Infrastructure | Consumer supplies cluster API, compute, CNI, DNS, CSI, registry access and any external infrastructure. |
| Providers | Independently adopted operators, instances, agents, integrations or external services implement a capability; readiness, versions and lifecycle are provider-specific. |
| Capabilities | Expose application-facing interfaces: endpoint/protocol, credential reference, volume, route, telemetry or policy. Platform operators own shared interfaces and qualify each binding. |
| Application | Application teams supply workload identity, image, contract inputs, probes and dependency needs; environment owners bind them via the [Application Contract](04-application-contract.md). |
| Delivery | Helm, Argo CD or Flux consumes the same base intent through supported adapters. `gitops-repo` scaffolds files only and is optional. |

Choose no provider for an unused capability; select a documented implementation or an existing service explicitly per environment. Verify protocol/features, access, failure behavior and operational support before binding; reject absent or incompatible required providers rather than silently provisioning substitutes. Keep domains, storage classes, credentials, placement and provider settings out of portable base values. Equivalent workload intent is not byte-identical manifests or an automatic data migration.

One active owner per object and release: infrastructure and cluster-scoped CRDs/policy are operator-owned; separate operator and service-instance releases; application owners manage only assigned namespace resources. External resources and existing claims are referenced, not adopted. Automation may validate, render and reconcile selected inputs; approval, credential issuance, ownership transfer, data migration, destructive deletion and recovery remain explicitly controlled by the consumer.

**Known limitations:** The generic contract, full cross-environment and cross-provider qualification, clean-cluster recovery, and owner-transition automation are not established. See the [scenario catalog](03-user-scenarios.md) for scoped current support and §4 for open decisions.

**Non-goals:** A mandatory umbrella, custom runtime/CLI/controller, cluster provisioning, transparent state migration, or universal production guarantees. Existing chart interfaces and delivery ownership rules remain in force.
