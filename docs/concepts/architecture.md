# Concepts: architecture overview

k8s-platform is a collection of independent, version-pinned Helm charts organized by role under `charts/<domain>/<package>/vN`. Each chart owns its `Chart.yaml`, values, JSON schema, documentation, and examples. There is no repository-wide installable values bundle.

## Layers and boundaries

- **Capabilities** (`charts/capabilities/*`): service categories that own dependency choices, feature gates, and capability values (for example `networking`, `security`, `storage`).
- **Instances** (`charts/instances/*`): stateful service deployments (for example `postgresql`, `kafka`, `rabbitmq`) run in separate release lifecycles from operators and controllers.
- **Operators** (`charts/operators/*`): lifecycle controllers such as `rabbitmq-operator`, kept separate from instance charts.
- **Compositions** (`charts/compositions/*`): `platform-apps` renders a passive application catalog into native Argo CD or Flux delivery resources; it installs nothing itself.
- **Generators** (`charts/generators/*`): `gitops-repo` materializes repository structure, per-cluster editable defaults, and pinned `platform-apps` links; it generates files only and does not apply them.
- **Libraries** (`charts/libraries/*`): `helpers` is a shared local library consumed as `file://`; not installable.

## Delivery ownership

Choose one active owner per release or object: standalone Helm, Argo CD, or Flux. `platform-apps` renders descriptors for the selected controller only and does not transfer ownership of an existing release. Bootstrap and scaffolding do not transfer workload ownership.

## Portability

The [application contract](../../specs/04-application-contract.md) is an opt-in, schema-validated portable values contract without a new CRD, controller, or CLI. Shared global defaults live in `charts/generators/gitops-repo/v0/values.yaml` and are projected by `scripts/sync-common.py`; there is no repository-wide workload release profile.

## Lifecycle

Stage prerequisites and controllers before dependent stateful instances; keep operator, CRD, and stateful lifecycles separate. Test recovery, upgrades, and deletion safety. See [Lifecycle and safety](../lifecycle.md).

## Where to find more

- Full specification: `../../specs/00-overview-and-architecture.md`
- Catalog inventory: `../catalog.md`
- Provider selection: `../operator-selection.md`
- Architecture decision records: `docs/adr/`
