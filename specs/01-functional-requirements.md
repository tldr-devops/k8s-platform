# k8s-platform: Functional Requirements

**Status:** Draft for review; not approved as production acceptance criteria.  
**Audience:** Repository maintainers, chart consumers, platform operators, release maintainers, and QA.  
**Scope:** Stable functional requirement IDs, proposed target behavior, current repository evidence, local validation status, acceptance criteria, and gaps.  
**Out of scope:** Runtime implementation changes, customer configuration, and a claim that the catalog is production-qualified.

This specification preserves FR-01 through FR-15 and adds FR-16 through FR-33. It separates **target** from **evidence**. See the [architecture overview](00-overview-and-architecture.md), [production gates](02-production-platform-requirements.md), [scenarios](03-user-scenarios.md), and [Application Contract](04-application-contract.md).

## 1. Status vocabulary

- `validated`: a named parser, schema, or static tool ran in this checkout. This does not imply hosted CI, live-cluster behavior, or production readiness.
- `executed`: a test or experiment actually ran; its command, environment, observed result, and scope are recorded.
- `described`: templates, tests, workflows, or documentation define a behavior, but this review did not execute the relevant live path.
- `not checked`: no evidence was collected for the named external or runtime behavior.
- **Proposed target:** a consumer requirement still requiring owner review; it is not an implemented guarantee.

See [progress](implementation/progress.md) for local results. The legacy entries use their source-map row as the applicable component and verification reference. Their status/gap states their limits. The rationale, in ID order, is:

| ID | Rationale |
| --- | --- |
| FR-01 | Avoid unwanted resources and cost. |
| FR-02 | Resolve packages unambiguously across version lines. |
| FR-03 | Make overrides predictable without crossing release boundaries. |
| FR-04 | Preserve delivery choice without conflicting reconcilers. |
| FR-05 | Prevent CR application before dependencies are ready. |
| FR-06 | Reduce default exposure without claiming unsupported enforcement. |
| FR-07 | Enforce the tenant baseline without capturing infrastructure namespaces. |
| FR-08 | Avoid leaking credentials into release inputs and metadata. |
| FR-09 | Integrate identity without publishing client credentials. |
| FR-10 | Make exposure and authentication intent reviewable. |
| FR-11 | Prevent accidental promotion of private services to public access. |
| FR-12 | Prevent configuration and replication being mistaken for recovery. |
| FR-13 | Avoid unsafe ownership transfers and misleading delivery claims. |
| FR-14 | Prevent local or static results being mistaken for live evidence. |
| FR-15 | Make dependency resolution reproducible for reviewed releases. |

## 2. Functional requirements

### FR-01 — Components are opt-in

- **Requirement / proposed target:** A clean chart install must not create optional components or stateful instances until the consumer selects them.
- **Current evidence:** chart-owned values use disabled feature defaults; `docs/catalog.md` states components are opt-in; `tests/test_contract.py` covers defaults and instance absence. The canonical shared input is `charts/generators/gitops-repo/v0/values.yaml`, projected per chart.
- **Acceptance:** Bare chart defaults do not render an optional workload or instance; only explicit chart values enable it.
- **Status / gap:** `executed` for covered default tests; `not checked` for every possible consumer overlay or a live installation.

### FR-02 — Chart identity is resolved from current package metadata

- **Requirement / proposed target:** Package names and roots resolve consistently from `Chart.yaml` and the bounded current chart index, rather than assuming every chart is an immediate child of `charts/`.
- **Current evidence:** `scripts/chart_paths.py` resolves current versioned roots; `tests/test_catalog.py` defines root identity/count and metadata checks. The current bounded layout has 24 local roots including `platform-apps`. Harbor is not a local chart; it is a disabled-by-default upstream recipe in `platform-apps`, pinned to chart `1.19.4`.
- **Acceptance:** `python3 scripts/chart_paths.py <chart-name>` returns the package root; chart names are unique and match each package directory's name; schema and version metadata are present.
- **Status / gap:** `executed` for the bounded resolver and chart-index unit tests in the full unit invocation; artifact publication remains `not checked`. This is a source inventory only.

### FR-03 — Consumers define values assembly for each release

- **Requirement / proposed target:** Consumers need a deterministic, documented way to assemble shared values and consumer-specific per-chart overrides without crossing release ownership boundaries.
- **Current evidence:** `charts/generators/gitops-repo/v0/values.yaml` and its embedded `globalContract` schema are canonical. `sync-common.py` projects the full contract into the `platform-apps` resolver and only consumed fields into standalone chart defaults/schemas, including transitive local-helper reads. The platform-apps resolver applies chart/cluster `global`, namespace and unit partial overlays, explicit adapters, then existing application `values`; both controller outputs share it. External charts receive no common defaults without explicit opt-in; unknown standalone global fields remain schema-compatible but are not projected by the adapters.
- **Acceptance:** An enabled platform-apps bundle has a documented and schema-validated order; missing overlays inherit, empty scheduling maps/lists clear, app values win, and non-opted-in charts are unchanged.
- **Status / gap:** `executed` for the chart-specific global projections, standalone schema/render coverage and the scoped platform-apps Argo/Flux resolver. This is not a universal merger for independent Helm releases; each chart still consumes only its own documented values.

### FR-04 — Select a current delivery method per release

- **Requirement / proposed target:** Support standalone Helm packages and consumer-owned Argo CD or Flux delivery descriptors, with explicit ownership boundaries and no assumption that delivery methods are interchangeable.
- **Current evidence:** `platform-apps` emits Argo Applications and Flux source/release resources from explicit cluster/source values. `gitops-repo` emits a cluster-default values source consumed through Argo multi-source `valueFiles` or Flux Kustomize ConfigMap generation plus `HelmRelease.valuesFrom`; active Argo bundles track the configured repository branch so committed edits are visible. The tests exercise generated wiring and resolver parity. Neither chart installs a controller or applies resources; no live reconciliation or ownership handoff was checked.
- **Acceptance:** Standalone chart roots remain independently consumable; only one reconciler owns a given release; required controller, namespace, credential, and RBAC prerequisites are provided independently by the consumer.
- **Status / gap:** `executed` for targeted offline render/materialization tests; `not checked` for live controller installation, reconciliation, or ownership handoff.

### FR-05 — Stage namespaces, CRDs/controllers, then dependent instances

- **Requirement / proposed target:** Prepare namespaces and required policy/labels, establish CRDs and controller readiness, then install dependent custom-resource instances as separately owned releases.
- **Current evidence:** `README.md` and `docs/lifecycle.md` document staging and explicitly state that Helm does not guarantee arbitrary CRD/controller readiness. Flux `dependsOn` and Argo health/readiness details remain provider-specific.
- **Acceptance:** Before applying a custom resource, verify its CRD is Established and the owning controller is Ready; do not treat chart order or an umbrella as a readiness check.
- **Status / gap:** `described`; `not checked` for a representative runtime rollout.

### FR-06 — Apply secure workload defaults without overstating coverage

- **Requirement / proposed target:** Restricted workload settings should be available by default where chart adapters support them; user namespaces remain disabled until runtime compatibility is verified.
- **Current evidence:** `charts/generators/gitops-repo/v0/values.yaml` sets `psaVersion: v1.34`, `readOnlyRootFilesystem: true`, `automountServiceAccountToken: false`, and `userNamespaces.enabled: false`; the embedded `globalContract` schema constrains the PSA version. Shared values are inputs, not proof that every upstream pod uses them. The admission baseline is opt-in through explicit chart values; it is not an implicit clean-install default.
- **Acceptance:** Security values are schema-valid; a chart's rendered Pods satisfy the intended contract before that chart is called restricted; any enabled baseline selects only approved namespaces.
- **Status / gap:** `executed` for covered schema/render tests; `not checked` for effective enforcement across every chart/runtime, which remains chart- and cluster-specific.

### FR-07 — Scope admission policies to selected workload namespaces

- **Requirement / proposed target:** Baseline ValidatingAdmissionPolicies use the documented `Deny`/`Audit` actions only for namespaces explicitly selected by the security-profile label; infrastructure controller namespaces are not implicitly tenant namespaces.
- **Current evidence:** `charts/capabilities/security/v0/README.md` and `docs/security.md` document the policy scope; `.github/workflows/ci.yaml` defines disposable-kind admission and tenant-RBAC checks through `tests/ci-security-admission.py`.
- **Acceptance:** Policy selectors match only selected namespaces; a representative rejected workload is denied and the audit action is recorded; unrelated infrastructure namespaces are not selected.
- **Status / gap:** `described`; API-level workflow is defined but `not checked` in this review. Local `make validate` did not create a Kubernetes cluster or execute the admission script.

### FR-08 — Use secret references where supported; do not promise a universal secret-only interface

- **Requirement / proposed target:** Production credentials are consumer-owned and supplied through Secret references or another reviewed secret-aware interface wherever the chart supports one; no production credential is committed as a plain value.
- **Current evidence:** `docs/authentication.md`, `docs/openbao.md`, and chart READMEs describe reference-based Secret inputs for applicable integrations. `docs/lifecycle.md` warns that ClickStack password values can persist in rendered manifests and Helm release storage; this catalog does not guarantee that all upstream charts accept Secret references only.
- **Acceptance:** The consumer stores real credentials outside this repository, verifies the rendered artifact for its chosen chart, assigns a rotation owner, and uses an approved secret-aware mechanism where supported.
- **Status / gap:** `described`; `not checked` for an exhaustive scan of consumer values or all rendered third-party charts.

### FR-09 — Authentik to Argo CD OIDC adapter

- **Requirement / proposed target:** When the identity integration is enabled, render the supported Authentik-to-Argo CD OIDC configuration, named group mappings, and required MFA settings without exposing the client secret in a ConfigMap.
- **Current evidence:** `docs/authentication.md`, `charts/capabilities/access/v0/README.md`, and `tests/test_auth_render.py` describe and test the rendered adapter, single ownership of Argo configuration, redirect/MFA details, and Secret references. The tests passed in `make validate`.
- **Acceptance:** The render contains the expected OIDC/MFA/group configuration and Secret reference, with local admin/anonymous access disabled as configured by the chart.
- **Status / gap:** `executed` for render/structure tests; `not checked` for live login, MFA enrollment, rotation, or recovery.

### FR-10 — Central route inventory with explicit authentication intent

- **Requirement / proposed target:** `global.platform.network.routes` is the shared source for application route declarations; OIDC intent requires explicit configuration and is not inferred from a route label alone.
- **Current evidence:** `docs/settings.md`, `charts/generators/gitops-repo/v0/values.schema.json`, and `tests/test_foundation_render.py` cover route fields, private/public gateway selection, authentication values, and OIDC confirmation.
- **Acceptance:** Schema validation rejects incomplete or duplicate route configuration; `auth: oidc` is accompanied by the explicit OIDC configuration acknowledgement; the route's intended gateway and exposure are verified in render output.
- **Status / gap:** `executed` for schema/render tests; `not checked` for external DNS, TLS issuance, ingress reachability, or application authorization.

### FR-11 — Keep private and public connectivity paths distinct

- **Requirement / proposed target:** Tailscale private connectivity and Cloudflare public tunnels are optional, use their documented namespaces/secrets, and do not collapse into one public/private Gateway path.
- **Current evidence:** `docs/connectivity.md`, `charts/integrations/cloudflared/v2026/README.md`, and `platform-apps` values describe the official Tailscale dependency and local Cloudflare tunnel integration. Chart defaults are opt-in; test-only bundles are not consumer profiles. Render tests cover private Gateway type and Cloudflare overlay behavior.
- **Acceptance:** The private Gateway keeps its Tailscale `loadBalancerClass`; the public tunnel does not create an unintended public LoadBalancer; each credential is an externally supplied reference.
- **Status / gap:** `executed` for covered render tests; `not checked` for Tailnet access, DNS through VPN, Cloudflare reachability, or actual public-source exposure.

### FR-12 — Treat backup settings as policy inputs, not recovery proof

- **Requirement / proposed target:** A consumer specifies product-specific backup destinations, credentials, retention, and restore procedures; replication/PVC retention is not counted as a backup.
- **Current evidence:** `charts/generators/gitops-repo/v0/values.yaml` contains `backup.required: true`, `retention: 30d`, and `storageLocation: default`. `docs/lifecycle.md` requires consumer-owned backup configuration and separate restore validation. `30d` is a template default, not an organization-approved production target.
- **Acceptance:** The consumer defines an approved storage location and secret mechanism for each enabled stateful service, records restore-test results, and aligns retention/RPO/RTO with organization policy.
- **Status / gap:** `described`; `not checked` for backup or restore execution.

### FR-13 — No unsupported delivery mode or automatic ownership transfer

- **Requirement / proposed target:** Do not advertise Crossplane or a native umbrella as current delivery methods; do not imply that changing an Argo, Flux, or Helm source transfers existing ownership.
- **Current evidence:** The bounded resolver identifies `platform-apps` as the application composition; `gitops-repo` is a structure generator. No native Helm umbrella, Crossplane composition, provider-specific composition chart, or automatic ownership transfer is provided. Targeted render tests cover source pin placement and non-pruning defaults.
- **Acceptance:** Documentation lists only implemented delivery roots and warns that source changes or equal object names do not prove ownership migration.
- **Status / gap:** Current source and offline render coverage; live ownership handoff remains `not checked`.

### FR-14 — Report CI scope and evidence accurately

- **Requirement / proposed target:** Distinguish workflow definitions, local checks, hosted CI results, and live production qualification.
- **Current evidence:** `Makefile`, `ci/matrix.json`, `ci/README.md`, and `.github/workflows/` define local and hosted checks; actual executions belong in the evidence record.
- **Acceptance:** Report the exact local command/results and skipped tests; do not infer hosted CI or live OIDC/VPN/data-plane/backup/restore/k0s readiness from a workflow definition.
- **Status / gap:** `executed` for local `make validate` (tests); its static sync/check commands were `validated`; hosted and production execution were `not checked`.

### FR-15 — Pin dependency versions and gate releases on real tracked locks

- **Requirement / proposed target:** Local chart dependency versions are explicit; real Helm-generated `Chart.lock` files are tracked and unchanged for the exact release commit; strict builds fail rather than silently updating dependencies.
- **Current evidence:** `Makefile`, `scripts/check-locks.sh`, and `docs/release-and-security-updates.md` define update/build/audit behavior. `make validate` passed the contract tests, including a test that rejects untracked lock files; the actual strict lock gate was not run for a release SHA.
- **Acceptance:** Every chart with dependencies has a reviewed, nonempty, tracked lock on the target SHA; `make build` builds from those locks; dependency changes regenerate and review the corresponding locks.
- **Status / gap:** `executed` for the lock-audit contract test, but `not checked` for target-SHA tracking/build status. Do not treat lock-file presence alone as a committed release baseline.

## 2a. Application product requirements (FR-16–FR-33)

Each row is a proposed requirement; status describes the current implementation, not a Phase 01 runtime result. The scenario and production specifications define deployment-specific evidence gates.

| ID / title | Requirement | Rationale | Applicable components | Acceptance / verification method | Implementation status / limitation |
| --- | --- | --- | --- | --- | --- |
| FR-16 — Stateless apps | Deploy a pinned image with explicit configuration and health. | Make first deployment reproducible. | Applications chart | Render a Deployment and verify ready replicas and a request. | Partial legacy workload path; portable contract proposed. |
| FR-17 — Existing services | Bind an existing endpoint and credential reference without provisioning it. | Reuse infrastructure. | Workload, external service | Verify access and zero provider resources in rendered inventory. | Provider-specific inputs only; generic bindings proposed. |
| FR-18 — Managed services | Bind a ready independently installed instance by the same logical interface. | Separate app and service lifecycles. | Operators, instances, workload | Stage controller and instance; verify authenticated app transaction. | Instance charts exist; uniform bindings proposed. |
| FR-19 — Portable base | Isolate cluster/provider information in overlays. | Avoid environment forks. | Contract, values | Compare base inputs across two qualified environments and exercise both. | Proposed; no portability qualification. |
| FR-20 — Delivery-neutral intent | Keep base values independent of reconciler. | Preserve delivery choice. | Helm, Argo CD, Flux | Compare selected workload intent in renders, then reconcile in isolated targets. | Composition exists; workload parity not qualified. |
| FR-21 — App secrets | Reference existing Secret names and keys; never inline values in portable inputs. | Prevent credential leakage. | Workload, secret provider | Validate reference shape, inspect sanitized render, verify rotation. | Proposed common interface; chart-specific paths remain. |
| FR-22 — App networking | Default to no external route; explicitly select private/public scope, TLS and auth. | Avoid accidental exposure. | Service, gateway, policy | Verify internal-only default and live allow/deny paths for selected exposure. | Route inventory exists; generic workload adapter proposed. |
| FR-23 — Observability | Declare app log, metric and trace interfaces independently. | Enable operation without binding to one backend. | Workload, agents, backend | Correlate a test request with each enabled signal. | Optional telemetry exists; app-wide integration not qualified. |
| FR-24 — Environment values | Override environment inputs without altering base intent or other targets. | Isolate dev, stage and production. | Contract, values, delivery | Change domain/storage binding in one overlay and compare other target renders. | Scoped composition overlays exist; universal merge proposed only. |
| FR-25 — Safe deletion | Retain referenced data/resources by default; require explicit destructive approval. | Prevent data loss. | Workload, delivery, storage | Verify resources and readable data survive app deletion in a disposable target. | Ownership policy documented; generic deletion test pending. |
| FR-26 — Diagnostics | Reject invalid or unsupported combinations before reconciliation. | Avoid silent degradation. | Schema and render validation | Negative fixtures fail with field path, target and remediation; no secrets in errors. | Individual schemas exist; complete validation proposed. |
| FR-27 — Independent adoption | Publish independently consumable chart inputs, prerequisites, verification and removal guidance. | Support consumers without checkout or internals. | Packages, docs, registry | A new user follows public docs from verified package to smoke test and safe removal. | Independent roots exist; end-to-end usability and publication not established here. |
| FR-28 — Workers and tasks | Model long-running workers, one-off jobs and schedules separately. | Match completion and retry semantics. | Applications chart | Verify work processing, one terminal Job and expected scheduled executions; reject incompatible scaling/routes. | Proposed portable interface; inspect legacy chart per feature. |
| FR-29 — Persistent workloads | Declare managed or existing claim, mount, and retention. | Make data ownership explicit. | Workload, CSI | Verify write/read after restart and retention after removal. | Proposed generic contract; provider-specific storage exists. |
| FR-30 — Application configuration | Support nonsecret env and mounted files plus explicit requests, limits and scaling. | Keep deploy-time settings reproducible. | Workload chart | Render values/files/resources; verify applied configuration and replica policy. | Chart-specific fields; common interface proposed. |
| FR-31 — Multi-cluster targeting | Bind values, credentials, destination and ownership independently per cluster. | Contain target errors. | Delivery, cluster operators | Change one target and verify no resources change on the other. | Scaffold structure exists; runtime isolation not qualified. |
| FR-32 — Recovery | Restore provider data separately from app configuration and verify service integrity. | Retention alone does not recover service. | Storage, providers, SRE | Clean-target restore drill with integrity and approved recovery objectives. | Procedures provider-specific; no generic recovery proof. |
| FR-33 — Upgrades | Require compatibility review and a tested rollback or restore path. | Prevent incompatible changes and data loss. | Charts, workload, providers | Compare old/new output and exercise supported upgrade plus recovery. | Version gates exist; deployment qualification is per target. |

## 3. Constraints

1. This is a chart source catalog, not a customer installation, deployment engine, or live control plane.
2. Defaults remain opt-in; reference profile selection is explicit and chart-specific.
3. Use one reconciler per release. This does not require one delivery method for an entire environment.
4. Consumers provide real domains, endpoints, secrets, Git sources, identities, storage classes, and backup locations.
5. Prepare cluster runtime, CNI, DNS, CSI, namespaces, CRDs, and controllers outside the catalog or through separately selected packages; verify readiness before dependent instances.
6. Use supported Kubernetes versions 1.34–1.36 as the configured validation matrix, not as a claim that every consumer cluster has been qualified.
7. There is no automatic ownership transfer, forced upgrade, or automatic prune of persistent services.
8. Security templates and shared values are scoped inputs; effective enforcement must be checked for the selected charts and runtime.

## 4. Assumptions

The canonical assumption records are ASM-01–ASM-06 in [the architecture overview](00-overview-and-architecture.md#41-assumptions-and-fixed-boundaries). No additional functional assumptions are introduced here.

## 5. Open questions

1. **Resolved for platform-apps only:** the user approved cluster → namespace → unit, explicit component projection, then existing application values; this is not a universal standalone-release merge API.
2. Which live tests and recovery records are mandatory before a consumer declares production readiness?
3. Who accepts residual security, single-node, backup, and availability risks in each consumer organization?
4. Which hosted release controls are required outside the repository, including protected-branch checks, release reviewers, tag immutability, and artifact attestation?

## 6. Risks

| ID | Risk | Probability / impact | Mitigation |
| --- | --- | --- | --- |
| R-01 | A template catalog is mistaken for a ready-to-run installation. | Medium / High | Keep synthetic inputs and customer-owned prerequisites explicit. |
| R-02 | Security defaults are assumed to apply to every upstream pod or enforce traffic by themselves. | High / High | Document chart coverage, selected namespaces, and CNI/runtime limits. |
| R-03 | Local checks or workflow definitions are presented as hosted/live evidence. | Medium / High | State exact check scope, counts, skips, and unverified environments. |
| R-04 | A release artifact is consumed by a mutable tag without digest verification. | Medium / High | Use reviewed publication evidence and an OCI manifest digest; verify external tag policy separately. |
| R-05 | Backup defaults or replication are treated as tested recovery. | High / High | Require product-specific backup and restore evidence before stateful changes. |

## 7. Specification acceptance criteria

1. FR-01 through FR-15 remain stable and each has a distinct current evidence statement and observable target.
2. Proposed targets are not described as implemented guarantees.
3. Tests, workflows, and local execution results are named separately; skipped/not-run checks remain visible.
4. The document has no stale Russian spec paths or unsupported claims of a native umbrella, Crossplane, automatic ownership transfer, or unexecuted CI results.
5. Requirements do not promise a live service, production certification, artifact signature, or organization-owned target value without evidence.

## 8. Source mapping

| ID | Main sources | Evidence limit |
| --- | --- | --- |
| FR-01 | `charts/generators/gitops-repo/v0/values.yaml`, `docs/catalog.md`, `tests/test_contract.py` | Covered defaults only; not every custom overlay. |
| FR-02 | `scripts/chart_paths.py`, `tests/test_catalog.py` | Local package source, not published artifacts. |
| FR-03 | `README.md`, `docs/settings.md`, `tests/fixtures/bundles/` | Test fixtures are not a shared merge engine/API. |
| FR-04 | `docs/catalog.md`, `docs/adr/0003-provider-specific-composition-charts.md`, `charts/compositions/platform-apps/0/1/README.md`, `charts/generators/gitops-repo/v0/README.md`, targeted GitOps smoke scripts | Offline render/materialization only, not live controllers or handoff. |
| FR-05 | `README.md`, `docs/lifecycle.md` | Documented staging; no live rollout in this review. |
| FR-06 | `charts/generators/gitops-repo/v0/values.yaml`, `charts/generators/gitops-repo/v0/values.schema.json`, `docs/security.md`, `tests/test_foundation_render.py` | Shared values/render scope only. |
| FR-07 | `charts/capabilities/security/v0/README.md`, `tests/ci-security-admission.py`, `.github/workflows/ci.yaml` | Workflow definition; not run by `make validate`. |
| FR-08 | `docs/authentication.md`, `docs/openbao.md`, `docs/lifecycle.md` | Secret interfaces vary by chart. |
| FR-09 | `docs/authentication.md`, `tests/test_auth_render.py` | Render/structure; no live login/MFA. |
| FR-10 | `docs/settings.md`, `charts/generators/gitops-repo/v0/values.schema.json`, `tests/test_foundation_render.py` | Schema/render only; no external route test. |
| FR-11 | `docs/connectivity.md`, `charts/integrations/cloudflared/v2026/README.md`, `tests/test_foundation_render.py` | Render only; no live VPN/tunnel. |
| FR-12 | `charts/generators/gitops-repo/v0/values.yaml`, `docs/lifecycle.md` | Backup configuration is not restore evidence. |
| FR-13 | `README.md`, `docs/catalog.md`, `scripts/chart_paths.py`, targeted GitOps smoke scripts | Source topology and rendered pin placement only; no live ownership change. |
| FR-14 | `Makefile`, `ci/matrix.json`, `ci/README.md`, `.github/workflows/` | Local results are not hosted run history. |
| FR-15 | `scripts/check-locks.sh`, `Makefile` native Helm targets, `docs/release-and-security-updates.md` | Exact committed SHA not established in this review. |
