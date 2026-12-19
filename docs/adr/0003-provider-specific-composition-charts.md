# ADR-0003: Use provider-specific composition charts

> Historical decision, superseded for application delivery by the standalone
> `platform-apps` composition plus the optional `gitops-repo` structure
> generator. [ADR-0007](0007-delivery-and-reconciliation-ownership.md) records
> the superseding topology and ownership boundaries. For current package
> discovery see [the catalog](../catalog.md).
>
> The provider-specific `platform-argocd` and `platform-fluxcd` source charts
> described below were retired. Their application delivery responsibilities
> moved to `platform-apps`; repository topology and bootstrap belong to
> `gitops-repo`. Existing registry artifacts are not changed by this source
> layout decision.


**Status:** Historical / superseded for delivery composition; the former package-name-preserving `library` choice is superseded by [ADR-0004](0004-helpers-chart-identity.md).  
**Date:** 2026-12-01  
**Deciders:** Repository maintainer

## Context

[ADR-0002](0002-role-based-chart-roots.md) separated the native Helm umbrella from a GitOps chart that selected one of three controllers through `deployment.mode`. Those controllers have distinct source, readiness, ownership, remediation, and deletion semantics. A mode switch makes them look interchangeable even though switching controllers requires an ownership migration. Capability selection and workload configuration should remain consistent without treating delivery semantics as portable.

## Decision

This ADR supersedes only ADR-0002's composition structure. Keep its component and capability roles and lifecycle boundaries. The original decision moved the library directory without changing its package identity. ADR-0004 retains the root and supersedes only the identity choice; the provider composition decision is unchanged.

| Accepted chart root | `Chart.yaml` name / OCI package basename | Responsibility |
| --- | --- | --- |
| `charts/libraries/helpers` | Originally `library`; `helpers` per ADR-0004 | Helm library chart for template helpers; not a deployable release. |
| `charts/compositions/helm/platform` | `platform` | Native umbrella with explicitly declared, conditioned capability dependencies in one Helm release. No provider configuration. |
| `charts/compositions/argocd/platform-argocd` | `platform-argocd` | Argo CD App-of-Apps: emits child `Application` resources. Argo CD renders and syncs their workloads; these are not Helm-managed child releases. |
| `charts/compositions/fluxcd/platform-fluxcd` | `platform-fluxcd` | Flux graph: `OCIRepository` sources feed `HelmRelease` resources; source-controller fetches artifacts and helm-controller manages releases. |
| `charts/compositions/crossplane/platform-crossplane` | `platform-crossplane` | Experimental: emits managed `Release` resources reconciled by the Crossplane Helm provider. A compatible provider and its configuration are prerequisites, not outputs. |

Retire `charts/compositions/gitops/platform-gitops` as a source chart. Do not provide a mixed-mode shim, a redirect chart, or `deployment.mode` switching. Existing registry artifacts are not modified or deleted by this decision. The three provider chart names designate distinct OCI package coordinates under the existing prefix, not new paths to `platform-gitops`. `platform` keeps its name and coordinate. Chart package identity is distinct from a Helm release name, Argo Application name, or Kubernetes object identity.

### Values and ownership

Generate the common values, common schema, and capability inventory projection from the native umbrella's declared dependencies and capability charts. That is the source of truth for capability defaults, feature gates, and values shape. Each provider composes that generated contract with its own defaults, schema, templates, and provider-only fields. Argo project/destination and sync settings, Flux source and release settings, and Crossplane provider configuration references and managed-resource lifecycle settings belong only to their respective charts. Do not import another provider's fields, silently ignore the retired mode key, or add delivery fields to the native umbrella. Generation is a build-time concern, not a runtime dependency resolver.

Retain independently reconciled controller and service units and separate grouped capability resource units where the provider graph uses them. Grouping resource objects does not give each instance its own release lifecycle; use a leaf chart for that requirement. Choose one reconciler for each workload. Bootstrap ownership of a composition does not transfer ownership of its children or their resources between providers.

## Options Considered

| Option | Complexity and cost | Scaling and operational familiarity |
| --- | --- | --- |
| Retain `platform-gitops` with mode selection | One package, but shared templates and schema accumulate branches and cross-provider test combinations. | Convenient for old consumers; obscures controller-specific lifecycle and makes unsafe mode changes look routine. |
| Add providers to the native umbrella | Fewer packages, but couples native dependency resolution, provider APIs, and release ownership. | One entry point, but native users inherit settings and failure modes they do not use. |
| Separate compositions by provider (accepted) | More packages, schemas, and validation lanes; one generated capability contract limits duplication. | Providers evolve independently and operators use familiar controller-specific controls. Ownership migrations remain explicit. |

## Trade-off Analysis

Separate packages make provider choice explicit at the source path and OCI reference rather than a runtime value. That costs a breaking migration for mixed-chart consumers and more per-provider verification. The benefit is that a provider change cannot masquerade as an ordinary values update, and the native Helm contract stays independent. In the proposal recorded here, Crossplane was experimental; its presence in this historical decision did not imply parity with Argo CD or Flux, and no Crossplane composition is present in the current catalog.

## Consequences

### Consumer migration map

| Prior consumer | Target and required change |
| --- | --- |
| Local helper references to `charts/libraries/library` | Use `charts/libraries/helpers`; update relative `file://` references, discovery, and checkout tooling. Follow ADR-0004 for dependency name and OCI migration. |
| Native `charts/compositions/helm/platform` or OCI `platform` | Same source root and OCI name; retain capability overlays without provider fields. |
| `platform-gitops` in Argo mode | Point the Git source to `charts/compositions/argocd/platform-argocd`, or use the separately verified OCI `platform-argocd` artifact. Move Argo settings to an Argo-only overlay. |
| `platform-gitops` in Flux mode | Point the Git source to `charts/compositions/fluxcd/platform-fluxcd`, or use the separately verified OCI `platform-fluxcd` artifact. Move Flux source and release settings to a Flux-only overlay. |
| `platform-gitops` in Crossplane mode | Use `charts/compositions/crossplane/platform-crossplane`, or a separately verified OCI `platform-crossplane` artifact. Move provider and lifecycle settings to a Crossplane-only overlay; validate the experimental handoff first. |

For all former mixed-chart consumers, remove `deployment.mode`, keep capability overrides in a common overlay, and layer only the selected provider's overlay on top. Validate the composed values against that chart, and compare rendered names, namespaces, chart versions, resource sets, and ownership before switching the source path, OCI coordinate, or reconciliation owner. Update CI and local path references as well as deployment manifests. Moving a source directory is not a reason by itself to change an OCI reference or version.

### Dependency order, failure, and rollback

- **Build:** Resolve the helper library and leaf component dependencies before capabilities, then compose and validate the native umbrella and provider charts from that capability contract. Pin exact dependencies; an umbrella dependency condition selects a declared chart but is not a readiness gate.
- **Native Helm:** Where operators and instances need separate lifecycles, install CRDs and controllers first, confirm CRDs are established and controllers ready, then install instances and dependent workloads. One umbrella release does not provide readiness sequencing or independent rollback of child charts.
- **Argo CD:** Bootstrap Argo CD and its APIs, then use child Application sync waves for prerequisite ordering with explicit health checks before dependent Applications proceed. Wave order alone does not establish that a child controller or CRD is usable.
- **Flux:** Bootstrap source-controller and helm-controller and their APIs. Make sources ready before consuming them and express prerequisite release readiness with `HelmRelease` dependency edges. Do not infer readiness from manifest order or source artifact availability alone.
- **Crossplane:** Bootstrap Crossplane, the compatible Helm provider, its APIs, and provider configuration. Require observed readiness or a staged rollout before submitting dependent `Release` resources; object creation order is not a readiness guarantee.
- **Failure and rollback:** Stop rollout of dependents on failed prerequisites; diagnose and reconcile under the current owner. Before cutover, inventory existing ownership and persistent resources, retain recoverable prior configuration and verified artifacts where available, and review prune, uninstall, finalizer, and deletion behavior. Quiesce the old reconciler without uninstalling or pruning persistent services before handing off to the replacement. If rollback is needed, quiesce the replacement first and hand ownership back only after checking resource and data compatibility. A Git revert, Helm rollback, or old artifact alone does not restore ownership, CRD schemas, or persistent data. No forced upgrades, automatic pruning of persistent services, or assumption of transactional rollback across provider graphs.

## Action Items

1. [x] **Senior platform engineer:** Implement the accepted roots and remove the old source chart. Update discovery and local references while preserving the native capability contract. The original implementation preserved `library`; ADR-0004 records the identity migration separately.
2. [ ] **Senior platform engineer and senior release manager:** Establish a tracked lock and source/version baseline, regenerate real Helm locks, and assess SemVer per chart against verified evidence. Propagate changed child pins and locks; do not reissue changed bytes at an existing chart name/version. No release or publication is authorized by this ADR.
3. [ ] **Senior QA engineer:** Verify bounded discovery, schema separation and generated contract parity; test readiness, failure, upgrade, ownership handoff, rollback, and persistent-resource retention separately for each provider in a verified runtime.

Acceptance records the architecture, not implementation or release readiness. Locks, SemVer assessment, and runtime validation remain pending: no verified runtime or tracked baseline is available for this review. No external registry or package history has been verified.
