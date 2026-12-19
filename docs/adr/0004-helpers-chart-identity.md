# ADR-0004: Rename the Helm library package to `helpers`

> The package identity decision remains accepted. Historical composition references
> below are superseded by [ADR-0007](0007-delivery-and-reconciliation-ownership.md).
> For the current source layout see [the catalog](../catalog.md).


**Status:** Accepted  
**Date:** 2026-12-01  
**Deciders:** Repository maintainer (explicitly requested the rename)

## Context

[ADR-0003](0003-provider-specific-composition-charts.md) moved the Helm library chart to `charts/libraries/helpers` but retained the `library` package name. This preserved the old OCI coordinate at the cost of a naming exception in the [role-based layout](0002-role-based-chart-roots.md).

## Decision

Keep the physical root `charts/libraries/helpers` and chart type `library`. Set `Chart.yaml` `name` to `helpers`, making `helpers` the Helm package identity and new OCI basename under the existing registry prefix. All 11 local dependency declarations for the helper chart use `name: helpers`. Retire `library` as a package identity in current source without a compatibility package or redirect. Do not delete or overwrite historical artifacts or registry tags, if any exist.

Existing `platform.*` template names and their callers stay unchanged. Changing `Chart.yaml` `name` does not automatically rename Helm `define` or `include` identifiers. The provider composition decisions in ADR-0003 are unchanged.

Because a Helm subchart's value namespace is its dependency `name`, the chart-value namespace for the helper moves from `library` to `helpers` in every chart that declares that local dependency. The native `platform` composition chart declares no helper dependency, so it gains no `helpers` value namespace; its `platform.*` template helper names are unchanged.

## Options Considered

| Option | Benefit | Cost |
| --- | --- | --- |
| Keep `library` under the `helpers` root | No package-coordinate migration. | Retains a naming exception in discovery and tooling. |
| Rename the package to `helpers` (accepted) | Aligns source discovery, dependency names, and OCI basename. | Direct consumers must change coordinates, and changed package contents propagate to parent pins and locks. |

## Trade-off Analysis

Consistency in current source outweighs preserving the old coordinate for new artifacts. This is a package identity change, not an in-place OCI upgrade or a template API rename. Keeping any historical artifacts untouched avoids breaking existing verified references by deleting or replacing their targets.

## Consequences

### Consumer migration and versions

- **Local consumers (historical migration step):** For the 11 declarations in that migration, use `name: helpers`, pin `0.7.1` exactly, and resolve the `file://` repository path to `charts/libraries/helpers` relative to the declaring chart root. Current package versions are per-chart; read each current `Chart.yaml` rather than reusing this candidate version.
- **OCI consumers:** Once a separately authorized release is verified, switch direct references from `oci://<registry-prefix>/library` to `oci://<registry-prefix>/helpers` and pin a verified version or digest as supported by the consumer. In a Helm OCI dependency declaration, set `name: helpers`, pin the verified version, and leave the `repository` at the shared `oci://<registry-prefix>` without the basename. Consumers of packages that embed the helper migrate by selecting verified rebuilt parent packages.

**Historical version candidates:** Exact child versions propagate from leaves to parents through local dependency pins and affected locks. The table records source candidates at the 2026-12-01 decision; these are not current chart versions, registry availability, or release-readiness evidence. See [the catalog](../catalog.md) and current `Chart.yaml` files for present versions.

| Chart packages | Source candidate | Propagation note |
| --- | --- | --- |
| `helpers`, `secrets` | `0.7.1` | Candidate versions recorded at the decision time. |
| Directly changed components (`application`, `cloudflared`, `kafka`, `postgresql`, `rabbitmq`, `telemetry-agent`) and capability parents (`applications`, `databases`, `messaging`, `networking`, `observability`, `tenants`) | `0.7.2` | Includes changes to embedded dependencies. |
| `connectivity` | `0.7.3` | Includes the nested `helpers` schema fix. |
| `platform` | `0.7.5` | Pins `secrets` at `0.7.1` and `connectivity` at `0.7.3`. |
| `platform-argocd`, `platform-fluxcd`, `platform-crossplane` | `0.7.0` | New provider package identities retain their initial candidate versions with updated helper pins and locks. |

### Helm lock regeneration and validation

In a separately authorized implementation, use a pinned Helm release and process charts in dependency order, children before parents. Update chart versions and exact dependency declarations first. In a clean staging checkout, remove stale generated dependency archives from the prior identity without removing intentionally vendored inputs. For each chart with changed dependency declarations, run `helm dependency update <chart-root>` against approved sources to regenerate `Chart.lock` and populate its `charts/` directory. Do not hand-edit locks or their digests.

Review resolved names, repositories, exact versions, and the lock diff. Then, from clean staging with the reviewed lock present, run `helm dependency build <chart-root>` in the same dependency order. A missing lock fails verification because Helm would otherwise fall back to update. Check that the lock stays unchanged, that no old helper archive is packaged, and that affected charts render using the unchanged `platform.*` helpers. Locks record dependency resolution; verify packaged artifact integrity and OCI coordinates separately.

## Action Items

1. [x] **Senior platform engineer:** Applied the `helpers` identity and all 11 dependency declaration changes and regenerated the affected Helm locks. The strict Git tracking gate remains external to this action.
2. [x] **Senior QA engineer:** Historical local evidence at the time of this ADR: the strict Helm dependency build succeeded for 26 chart roots; a rootless run passed 83/83 unit tests, three sync/check commands, two DNS runtime cases, and 97 Helm-render cases per Kubernetes minor (1.34, 1.35, and 1.36). This describes that earlier source snapshot only; it is not validation evidence for the current chart tree, exact-SHA CI, or production qualification.
3. [ ] **Senior release manager:** Establish a tracked chart source and lock baseline and verify candidate versions and artifact coordinates against the OCI registry before any separately approved release. Only `LICENSE` is Git-tracked. The strict lock-tracking check was not run, and no authoritative OCI registry check was performed to confirm candidate version availability. The user did not authorize a commit or publication.

Acceptance records the architecture decision, not release readiness. Generated locks in the working tree do not satisfy the strict tracking gate. This ADR authorizes neither a commit nor publication.
