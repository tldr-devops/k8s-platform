# ADR-0002: Use role-based chart roots

> Historical decision. For the current source layout and delivery model see [the catalog](../catalog.md).
>
> The inventory table below records the accepted plan at decision time; it is
> not the current package list. The current catalog has 23 local chart roots, with
> `platform-apps` as the sole application composition and `gitops-repo` as an
> optional structure generator. Provider-specific composition charts were
> retired; there is no native Helm umbrella or Crossplane composition.


**Status:** Accepted for role-based grouping. The historical inventory and top-level layout guidance are superseded by the chart-first layout described below. [ADR-0003](0003-provider-specific-composition-charts.md) and [ADR-0004](0004-helpers-chart-identity.md) record intermediate refinements.

**Date:** 2026-11-30  
**Deciders:** Repository maintainer

## Context

[ADR-0001](0001-component-catalog-layout.md) recorded the original flat layout, with roles documented in the catalog. That kept source paths simple but mixed shared helpers, independently deployable components, capabilities, and delivery entry points. ADR-0002 originally regrouped those roots without changing Helm package identity or introducing new packages; ADR-0003 subsequently changed the composition package set. Grouping by role does not imply deployment order.

## Decision

Keep chart roots grouped by role under `charts/`. The accepted target at the
time of this decision had 29 planned roots; later catalog changes superseded
that inventory. Each name in a brace list below is one planned chart root, and
grouping directories are not charts.

| Paths relative to `charts/` | Role |
| --- | --- |
| `libraries/helpers` | Shared Helm template helpers. The chart name is `helpers`; it is not an independently installed release. |
| `components/operators/rabbitmq-operator` | Independently packaged controller. Upstream controllers declared by capabilities do not gain local wrappers. |
| `components/instances/{postgresql,kafka,rabbitmq}` | Stateful service instances with lifecycles separate from their controllers. |
| `components/workloads/application` | Generic stateless workload chart. |
| `components/agents/telemetry-agent` | Telemetry collection agent. |
| `components/integrations/cloudflared` | Cloudflare tunnel integration chart. |
| `capabilities/{access,applications,autoscaling,backup,connectivity,databases,delivery,messaging,networking,object-storage,observability,registry,secrets,security,storage,tenants}` | The 16 capability charts in the accepted plan, owning dependency selection, feature gates, and capability values. Current [`applications`](../../charts/capabilities/applications/v0/Chart.yaml#L7-L12) aliases the `application` workload dependency as `workload`; the two are distinct chart packages. |
| `compositions/helm/platform` | Native Helm umbrella in the accepted plan; this root is not in the current catalog. |
| `compositions/argocd/platform-argocd` | Argo CD App-of-Apps composition in the accepted plan; the current composition uses a different root. |
| `compositions/fluxcd/platform-fluxcd` | Flux OCI source and Helm release graph in the accepted plan; the current composition uses a different root. |
| `compositions/crossplane/platform-crossplane` | Experimental Crossplane Helm release composition. |

Do not add an `adapters/` subtree, empty role directories, or new local wrappers. Keep chart names unique and retain the shared OCI prefix. The root basename matches `Chart.yaml` `name` including `libraries/helpers`, whose chart name is `helpers`.

Keep the component and capability model. Provider compositions project native capability values rather than owning a second dependency inventory; their ownership and ordering contracts are specified in [ADR-0003](0003-provider-specific-composition-charts.md). In plain Helm, operators and stateful instances can be separate releases; wait for CRDs and controllers before instances. Neither nesting nor a single umbrella release guarantees readiness or separate ownership. Do not introduce forced upgrades or automatic pruning of persistent services.

Preserve `vendor/` CRDs: chart deployments rely on those CRDs, and [CI installs the pinned Gateway API bundle](../../.github/workflows/ci.yaml#L76). Preserve `tests/fixtures/` and top-level `integrations/`; the latter is distinct from chart roots under `charts/integrations/`.

### Current status after chart-first cleanup

The subsequent platform-engineering adoption migration supersedes that earlier
top-level layout guidance: the root package catalog, examples, integrations and
profiles are retired; common contract inputs live under `scripts/contracts/`;
the CRD payload remains chart-owned under `charts/crds/gateway-crds/`, with its
source metadata and licenses beside the package. Cross-chart values and
smoke-only overlays live under `tests/fixtures/`; they are not installable
profiles. Runtime chart templates and tracked dependency locks are retained.

The migration moved candidate information from `catalog/connectivity.yaml` to [the connectivity documentation](../connectivity.md) and removed the root `catalog/` and `validation/` directories and `VALIDATION.txt`. It also removed the obsolete root `MANIFEST.txt`, which was not an input to chart discovery. [The documentation catalog](../catalog.md) remains the role and domain index.

## Options considered

| Option | Benefit | Cost |
| --- | --- | --- |
| Keep flat roots with catalog labels | No source-path or tooling migration. | Roles and delivery boundaries remain visible mainly in documentation. |
| Group by domain | Related charts are colocated for domain browsing. | Shared components need placement rules; operator and instance roles are less visible across domains. |
| Group by role (accepted) | Roles are visible on disk, including the distinction between Helm and GitOps composition. | Local references are longer and path-based tooling and consumers must migrate. The catalog remains the domain view. |

## Consequences

- **Local dependencies and locks.** Resolve `file://` relative to the declaring chart root. The accepted plan used `platform` to reference `messaging`, which in turn referenced the RabbitMQ operator and instance; that source-only messaging package is now retired, while the Kafka/RabbitMQ instance roots and RabbitMQ operator remain separately deployable. The accepted helper path for `rabbitmq` is `file://../../../libraries/helpers`. Keep exact pins and regenerate and commit real Helm `Chart.lock` files for changed dependency declarations; do not hand-edit locks.
- **Discovery.** Use bounded chart-root discovery for inventory, dependency ordering, lock checks, rendering, and packaging. Do not mistake vendored or built subcharts for package roots. The [catalog tests](../../tests/test_catalog.py) should enforce unique chart names, basename equality without the former helper exception, exact local pins, relative resolution, and an acyclic dependency graph. The [lock check](../../scripts/check-locks.sh) requires tracked, unchanged locks for charts with dependencies. The repository now tracks chart locks; their presence alone does not establish a passing strict validation run.
- **Version history.** [`version-charts.py`](../../scripts/version-charts.py) accepts only chart roots in the current bounded layout and compares each identity with the same package in the selected Git baseline. It does not map historical flat paths or alternate role layouts; exact retired source roots are explicitly skipped in old baselines. Major-stream paths remain matched by identity within the same approved role/name root; a changed role/name root or missing non-retired identity requires explicit migration review. Apply SemVer per chart based on packaged content and compatibility, account for changed dependency metadata, and propagate changed child versions to local parent pins and locks. No blanket bump and no reissuing changed content at an existing OCI name/version.
- **CI and publication.** Limit `.github/` migration to path and root-resolution updates. The [publish workflow](../../.github/workflows/publish.yaml#L42-L54) resolves the chart name to its nested root and targets the same `ghcr.io/<owner>/k8s-platform` prefix. Permissions, triggers, gates, and release authority are outside the migration scope.
- **External consumers.** Stable names and OCI prefix do not preserve checkout paths. Future migrations must account for source-path consumers such as Argo Git source paths, Flux Git chart paths, CI scripts, and local Helm invocations. Communicate the old-to-new paths before consumers switch revisions; OCI consumers do not need a path change solely because a root moved.

## Migration review criteria

- **Senior platform engineer:** The original migration review targeted 29 planned roots. Later catalog and composition decisions superseded that inventory; current discovery returns 23 local roots (see [the catalog](../catalog.md) and `tests/test_catalog.py`).
- **Middle technical writer:** Verify that the connectivity documentation retains the migrated candidate information, the catalog remains the role and domain index, and documentation links point to current roots. Document the new paths for source consumers.
- **Senior QA engineer:** Verify ordering, release ownership, and persistent-service deletion safeguards for each composition against its own contract.
