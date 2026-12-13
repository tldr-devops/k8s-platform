# ADR-0001: Keep Helm chart roots flat and group the catalog by domain

> Historical decision. For the current source layout and delivery model see [the catalog](../catalog.md).


**Status:** Superseded by [ADR-0002: Use role-based chart roots](0002-role-based-chart-roots.md)  
**Date:** 2026-11-29  
**Deciders:** Project maintainers

This record preserves the original flat-layout decision and its rationale. On 2026-11-30, the role-based migration was accepted in [ADR-0002](0002-role-based-chart-roots.md), superseding the flat layout. Old roots shown as code are historical examples; links below point only to current roots or supporting documents. The [documentation catalog](../catalog.md) remains the role and domain index. Candidate information moved to [the connectivity documentation](../connectivity.md); the root `catalog/`, `validation/`, `VALIDATION.txt`, and `MANIFEST.txt` were removed.

## Context

Contributors needed to find the charts for a capability and distinguish controllers, stateful instances, and compositions without treating directory structure as deployment order. The former layout placed capability charts, instance charts, a shared library, and two forms of composition directly under `charts/`: the native `platform` umbrella and the `platform-gitops` adapter were siblings. The [catalog](../catalog.md) provided a capability view without duplicating inventory and pins from chart metadata and values. The [operator selection record](../operator-selection.md) explains the provider choices behind those charts; not every service had an operator. Valkey and NATS, for example, used upstream Helm charts.

## Constraints

- Helm needs an individual chart root with `Chart.yaml`; it does not require that root to be directly under `charts/`. Flatness is a repository tooling convention, not a Helm requirement. Compose charts with native dependencies and conditions, not a custom deployment CLI or controller. Keep exact dependency pins and regenerate and commit real Helm locks when dependency declarations change, as required by [AGENTS.md](../../AGENTS.md).
- Keep operator and stateful instance lifecycles separate. In plain Helm, use independent releases and wait for CRDs and controllers before installing instances. The documented Argo CD and Flux adapter stages separate controllers from services and resources. An umbrella is one Helm release and does not guarantee controller readiness; a directory tree cannot supply readiness or ownership boundaries. Preserve upgrade, recovery and deletion safety without forced upgrades or automatic pruning of persistent services.
- Preserve package identity and inventory contracts. Under the former layout, the catalog tests iterated immediate `charts/` children, the lock check iterated `charts/*`, and OCI publication packaged `charts/<name>`. Their current counterparts are the [catalog tests](../../tests/test_catalog.py), [lock check](../../scripts/check-locks.sh), and [publish workflow](../../.github/workflows/publish.yaml). A domain or type prefix on disk would not disambiguate duplicate chart names under the shared OCI prefix.

## Original decision (superseded)

The original proposal recommended **Option A**: retain chart roots at `charts/<chart-name>` rather than move operators under `components/`. It called for keeping the bounded capability charts and both delivery compositions, and for labeling and linking only real repository chart packages in the catalog (for example, capability `messaging`, controller `rabbitmq-operator`, and instance `rabbitmq`). Upstream dependencies would be described under their owning capability, not as local packages. The proposal kept chart names unique under the shared OCI prefix, with directory basenames matching `Chart.yaml` names and dependency pins recorded in chart metadata and locks rather than duplicated in documentation.

The proposal distinguished three hierarchies: domains in the catalog, composition in `Chart.yaml` dependencies and conditions, and lifecycle ordering in the deployment method. It proposed no chart moves or chart contract changes; ADR-0002 superseded its layout recommendation.

## Options considered

### A. Flat chart roots with capability and platform umbrellas (former layout)

The former `charts/platform/Chart.yaml` (the native umbrella, now retired) selected `messaging` via `file://../messaging` and `messaging.enabled`. In turn, the former `charts/messaging/Chart.yaml` (the later source-only messaging capability, now retired) declared separately conditioned dependencies on the local `rabbitmq-operator` and `rabbitmq` charts via sibling paths, alongside upstream dependencies. The current [`rabbitmq`](../../charts/instances/rabbitmq/v0/Chart.yaml) chart still packages instance CRs rather than the controller and references `file://../library`.

This kept short local paths, the existing inventory and publishing conventions, and independently installable roots without requiring a package migration. The drawback was that roles were mixed in one directory listing: the relationship between a capability and its component charts was easier to see from metadata and catalog links than from filenames alone. Enabling both roles in one umbrella does not provide independent release ownership.

### B. Domain tree with per-domain umbrellas and component wrappers

Illustrative roots: `charts/messaging/messaging`, `charts/messaging/rabbitmq-operator`, and `charts/messaging/rabbitmq`, with `charts/platform` still at the top level. The messaging umbrella could retain `file://../rabbitmq-operator`, while the platform dependency would become `file://../messaging/messaging` and RabbitMQ's reference to a top-level library would become `file://../../library`.

This is easiest to browse when starting from a domain and makes related operator and instance roots visible together. Shared components still need a canonical location and cross-domain references. If upstream dependencies are also extracted into local wrappers, that adds package identities, exact pins, and release work beyond relocating directories. Each root could still be consumed by Helm or GitOps, but installing a domain umbrella does not separate lifecycles; controllers and instances must remain independently deployable. The move changes inventory and source paths even if chart names stay unchanged.

### C. Artifact-type tree separating wrappers, capabilities, and compositions

Illustrative roots: `charts/wrappers/rabbitmq-operator`, `charts/capabilities/messaging`, `charts/instances/rabbitmq`, and `charts/compositions/platform` and `charts/compositions/platform-gitops`. Under this layout, `messaging` would reference the operator via `file://../../wrappers/rabbitmq-operator`, and `platform` would reference `messaging` via `file://../../capabilities/messaging`.

This makes packaging roles easy to browse and keeps the operator and instance roots visibly distinct, but splits the view of a single domain across several directories. Classification is also not always obvious: `messaging` combines upstream dependencies with local controller and instance charts. The layout adds cross-directory edges and requires inventory and publishing changes; it provides no extra Helm or GitOps lifecycle guarantees.

### Packaging and composition choices within the flat layout

- **Operator roots under `components/` versus flat roots.** A shared `components/` directory could make independently packaged leaves easier to browse, but it would not represent the operator inventory: current [`rabbitmq-operator`](../../charts/operators/rabbitmq-operator/v2/Chart.yaml) is a standalone local operator package, while the other charted operators are upstream dependencies declared in capabilities (for example, the former Strimzi messaging dependency is now a direct `platform-apps` recipe, and CloudNativePG remains in [`databases`](../../charts/capabilities/databases/v0/Chart.yaml)). The original assessment was that moving only the local package would change its source path and relative dependencies and require changes to discovery, lock checks, and publishing inputs for little navigation benefit. Creating a local package for every operator would require more than moving directories.
- **Local wrapper versus direct upstream dependency.** Prefer the direct upstream dependency when the capability only needs to select the chart and pass overrides. Add a wrapper only when it provides a supported, stable values adapter or needs an independent package lifecycle. A wrapper creates a local values and release contract, with its own compatibility, pin, lock, and upgrade maintenance. Independent deployment alone does not require repackaging an upstream chart that can already be installed directly.
- **Universal chart versus bounded dependencies and helpers.** One chart could offer a single entry point, but a Helm condition can enable only an already declared dependency; values cannot select arbitrary charts to fetch. Expanding one dependency graph to cover every workload couples changes and upgrades in a single release without solving readiness or ownership. Keep native, explicitly declared dependencies bounded by capability. Reuse [`helpers`](../../charts/libraries/helpers/v0/Chart.yaml) for shared templates and [`application`](../../charts/workloads/application/v0/Chart.yaml) for generic restricted stateless workloads, not as a dynamic dependency loader or an operator delivery mechanism.
- **Capability versus delivery composition.** A capability such as the former `messaging` package owned dependency choices, feature gates, and capability values; it is now retired. Kafka and RabbitMQ instances and the RabbitMQ operator remain separate source roots, while NATS and Strimzi are direct `platform-apps` recipes. The former `platform` umbrella selected capabilities in one native Helm release, but that package is not present in the current catalog. The former `platform-gitops` adapter projected capability values into delivery resources: controller and service releases were separate, while local instance charts and category resource maps could be grouped in a category resources release. The original proposal recommended a leaf release when finer ownership was needed. The adapter did not own a separate dependency inventory; neither delivery form substituted for readiness and upgrade checks. [ADR-0003](../adr/0003-provider-specific-composition-charts.md) documents the later provider-specific composition decision.

## Trade-offs and consequences

Options B and C were feasible with native Helm, provided the exact chart roots and dependency paths were used. B prioritized browsing by domain; C prioritized browsing by artifact role. At the time, the proposal judged neither worth the migration cost because the catalog could express both views without changing paths, OCI coordinates, or deployment ownership. A retained a mixed directory listing and depended on maintaining catalog links and role labels as roots or responsibilities changed.

## Simplification review

| Disposition | Candidate and evidence |
| --- | --- |
| Completed separately | The approved cleanup removed only the obsolete `charts/platform/catalog` `managerFilePatterns` entry from [Renovate](../../renovate.json5), without adding a replacement or broadening any selector. The [catalog tests](../../tests/test_catalog.py) require that path to be absent. |
| Historically deferred; senior release engineer | The proposal deferred consolidating duplicate static checks until a strict committed lock baseline and the required status checks could be verified. At migration review, `Chart.lock` files, including `charts/capabilities/connectivity/Chart.lock`, were present locally but untracked; `HEAD` contained no chart locks. Neither local lock presence nor lock generation by a job establishes a committed baseline or a passing strict build at the candidate commit. The [CI notes](../../ci/README.md) describe validation and publication, not which checks hosted branch protection requires. The proposal retained independent runtime validation and release preflight. |

## Release and backport principles

Fix forward on `main` by default. Version releases with stable per-chart SemVer; coordinate local parent pin and lock updates when their dependencies change. Never overwrite or delete and reuse an issued chart name/version under the shared OCI prefix, including across branches. Consider a backport only for an explicitly supported line with an accountable owner, a support window, and a documented reason consumers cannot upgrade forward. Require explicit review of the fix, validation parity, version uniqueness, and release authorization before publishing from a maintenance line.

The proposal did not change CI or publication authority. Its baseline was a manual `main` publication with an exact-commit CI success check and lock preflight (see the [publish workflow](../../.github/workflows/publish.yaml)). The existing-version lookup was not a registry immutability guarantee. The proposal did not enable maintenance-branch publication or change release permissions or required checks.

## Original migration implications and follow-up (historical)

- **Original proposal only:** The documentation-only recommendation called for no consumer migration, chart SemVer bump, lock regeneration, or GitOps change. That conclusion does not apply to the role-based source-path migration in ADR-0002.
- **Catalog maintenance — senior documentation maintainer:** The original decision called for maintaining chart links and role labels without copying pins or implying that operator selection was a runtime qualification.
- **Later layout review — senior release engineer:** The original decision deferred directory grouping until it could demonstrate a navigation benefit and tooling support. ADR-0002 subsequently accepted grouping by role, not by domain, and records the consequences for source-path consumers, discovery, dependency paths, locks, and publication.

**Original conclusion (superseded):** Keep chart roots flat and use the catalog for domain discovery. Revisit directory grouping only when it solves a demonstrated navigation problem and the repository can build, validate, and publish the proposed layout without disrupting consumers.
