# k8s-platform: Overview and Architecture

**Status:** Draft for review; documents the current source layout and known limits. It is not production qualification.  
**Audience:** Repository maintainers, chart consumers, platform operators, release maintainers, and QA.  
**Scope:** Repository architecture, package discovery, delivery boundaries, shared configuration, operational constraints, and evidence limits.  
**Out of scope:** A customer installation, production certification, release approval, and implementation changes.

This document describes observable repository behavior separately from proposed production targets. A chart, test, or workflow definition is not proof of a deployed service or a successful hosted workflow. See [functional requirements](01-functional-requirements.md) and [production-platform requirements](02-production-platform-requirements.md) for stable requirement IDs and target/evidence gaps.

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

`charts/` contains **23 local chart roots**. `scripts/chart_paths.py --list` is the current resolver, and `tests/test_catalog.py` checks the root count and package identity. The roots are grouped by role: capabilities, operators, stateful instances, agents, integrations, CRDs, shared helpers, compositions, and generators. `platform-apps` is the application composition; `gitops-repo` is an optional repository structure generator. A directory is a package root only when it has its own `Chart.yaml` and is discovered by the bounded chart-root resolver.

The root layout is `charts/<domain>/<package>/vN`. `vN` is the major version of that chart package, not the application version or OCI registry path. Each root has its own SemVer in `Chart.yaml`; there is no repository-wide chart version. `Chart.yaml` names and local package basenames are unique under the shared OCI prefix. Use the resolver rather than assuming a chart lives immediately below `charts/`.

Harbor is represented by the disabled-by-default `platform-apps.catalog.harbor` recipe, which pins the official upstream chart to `1.19.4`. It is not a local chart root or a local package to publish. The [catalog guide](../docs/catalog.md) is the human-readable package index. The version pin is not an artifact-identity guarantee.

### 2.2 Delivery and ownership

| Method | Current repository contract | Boundary |
| --- | --- | --- |
| Standalone Helm chart | Install an individual package and manage its dependencies with native Helm. Operators and stateful instances can be separate releases. | There is no native Helm umbrella chart and no custom deployment CLI or controller. Helm composition does not itself guarantee CRD/controller readiness. |
| Application composition | The standalone `platform-apps` chart composes an opt-in catalog and preset into native Argo CD or Flux delivery resources. Git sources use a commit SHA, HTTP Helm sources use an exact version, and Flux OCI sources use a digest through `OCIRepository.spec.ref.digest`. | The chart does not install controllers, create credentials, register clusters, or establish RBAC/CRDs. No OCI digest is claimed for Argo sources. The consumer chooses one reconciler to own each release. |
| Repository structure | The optional `gitops-repo` generator materializes org/controller/bootstrap/cluster structure and can add one explicitly pinned `platform-apps` bundle link per cluster. | It does not own application recipes or emit their Argo/Flux delivery resources. Generated files are not applied, and controller bootstrap/credentials remain consumer-owned. `platform-apps` also works without this scaffold. |

No provider-specific composition charts, native Helm umbrella, Crossplane composition, or `platform-gitops` mode switch are shipped. Choose one reconciler to own each release; the repository does not move an existing release or resource between owners. Review the [lifecycle guide](../docs/lifecycle.md) before changes to persistent resources. No forced upgrades or automatic pruning of persistent services are supported project policies.

### 2.3 Shared values and release inputs

`scripts/contracts/global.values.yaml` and `scripts/contracts/global.schema.json` define shared configuration. `scripts/sync-common.py` projects that contract into chart roots; its `--check` mode is part of `make validate`. Charts retain their own schemas and values. Global values do not automatically become Helm input for every independent release.

No repository-wide release profile is shipped. Cross-chart values under `tests/fixtures/` are synthetic test inputs only; consumers provide each independent release its own values and applicable `global` settings. The `platform-apps` preset is chart-specific and separate from topology; examples under the two GitOps charts use synthetic `.invalid` endpoints and format-only pins, not deployable inputs.

There is no universal values-layering command or mandatory four-layer merge API. Any proposed ordering of common values, profile values, feature/provider overlays, and consumer overrides remains a consumer-design target until separately specified and tested.

### 2.4 Security and operational boundaries

- Shared defaults in `scripts/contracts/global.values.yaml` include `psaVersion: v1.34`, read-only root filesystem, disabled service-account token automount, and disabled user namespaces. The schema accepts PSA versions 1.34–1.36. These values are inputs to chart templates, not proof that every upstream pod enforces each setting.
- The security capability's admission baseline is opt-in. Consumers explicitly select it with chart-specific values; common values do not silently enable it. Its ValidatingAdmissionPolicies select namespaces with the configured security-profile label and cover the documented Pod, Service, and HTTPRoute scope. They do not automatically select every controller namespace.
- `docs/security.md` documents tenant/infrastructure namespace boundaries, RBAC ownership, network policy limits, exceptions, and the need for an enforcing CNI. Native NetworkPolicy templates do not prove data-plane enforcement or node/host isolation.
- Secret references are used where a chart supports them. This is not a guarantee that every upstream chart accepts references only: for example, the ClickStack documentation warns that password values can persist in Helm release data and rendered manifests. Real credentials, customer endpoints, and organization-specific roles belong in a consumer environment, not this template repository.
- The Authentik-to-Argo CD integration has render/structure tests. Those tests do not establish live OIDC login, MFA, secret rotation, or recovery. Likewise, a configured route or VPN template does not prove external DNS, public exposure, or connectivity.
- `global.platform.backup.retention: 30d` is a template default, not an approved production retention target or evidence of backup/restore. Replication and retained PVCs are not backups. Each stateful product requires an independently reviewed recovery procedure.

See [security](../docs/security.md), [authentication](../docs/authentication.md), [connectivity](../docs/connectivity.md), and [settings](../docs/settings.md) for package-level contracts and limitations.

## 3. Build, CI, and release evidence

### 3.1 Local checks

`make validate` runs the unit/contract suite and the common-values, catalog, and Gateway API source checks. The earlier documentation-review record reports 78 tests passed and 2 DNS runtime tests skipped because `HELM` and `COREDNS` were not configured; that result predates this chart split and is not evidence for the current edits. For this change, the `platform-apps` and `gitops-repo` render/materializer smoke tests, both chart lints, and the bounded resolver for `platform-apps` were **executed**. The repository-wide suite and other chart renders were not run in this scoped change review.

`make build`, `make lock`, and full `make render` were not run as part of this documentation review. The strict `scripts/check-locks.sh` gate requires nonempty `Chart.lock` files that are Git-tracked and unchanged from `HEAD`; local file presence alone does not satisfy it. No statement in this specification claims that the strict lock gate passed for a release SHA.

### 3.2 Workflow and publication limits

The repository defines CI, lock-bootstrap, observability, and one-chart OCI publication workflows. `ci/matrix.json` pins kind node images for Kubernetes 1.34, 1.35, and 1.36. The CI definition includes disposable-cluster checks for security admission/RBAC, PostgreSQL, Sealed Secrets, Kafka, and RabbitMQ; the scheduled observability workflow checks OTLP trace ingestion. Workflow definitions are not evidence that a hosted run succeeded, and they do not prove production behavior.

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
5. Is a deterministic values-composition convention required for consumers? If so, its layer order and per-release behavior need separate approval and tests.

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
| Shared configuration and schemas | `scripts/contracts/global.values.yaml`, `scripts/contracts/global.schema.json`, `scripts/sync-common.py` |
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
