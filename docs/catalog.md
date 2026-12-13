# Catalog inventory

Run `python3 scripts/chart_paths.py --list` to enumerate the bounded source chart
roots. A package normally lives at `charts/<domain>/<package>/vN` and is resolved by
`Chart.yaml` name. Legacy-layout packages have one current major stream, with `vN` matching
its chart version. Cached subcharts and vendor files are not package roots.

| Domain | Packages |
| --- | --- |
| `capabilities` | access, applications, autoscaling, backup, databases, delivery, networking, object-storage, observability, secrets, security, storage, tenants |
| `agents` | telemetry-agent |
| `crds` | gateway-crds |
| `instances` | kafka, postgresql, rabbitmq |
| `integrations` | cloudflared |
| `operators` | rabbitmq-operator |
| `libraries` | helpers (not installable) |
| `compositions` | platform-apps |
| `generators` | gitops-repo |

Each source root has a corresponding source-only record in `catalog/`. Run
`python3 scripts/sync-catalog.py` after editing chart metadata, then check in its
output with the chart. These records contain no artifact digests. OCI publication
uses the chart name and version; see [release guidance](release-and-security-updates.md).

`platform-apps` uses `charts/compositions/platform-apps/X/Y`, with a mirrored
catalog record per supported line. The resolver defaults to the highest numeric
line; use `--platform-lines` to enumerate or `platform-apps --line X/Y` to select.

Components are opt-in. The standalone `platform-apps` composition has a
passive catalog and a named `minimal` preset; it emits native Argo CD or Flux
delivery objects from its own cluster and source inputs and does not depend on
repository scaffolding. Git sources require a Git commit SHA, HTTP Helm charts
require an exact version, and OCI digests are emitted only through Flux's
`OCIRepository.spec.ref.digest` source. The optional `gitops-repo` generator
owns organization/controller/bootstrap/repository structure and may add one
explicitly pinned `platform-apps` bundle link per cluster. It does not duplicate
the app catalog or application delivery resources. Native dependencies within
individual charts remain version-pinned. The former source-only `messaging`
capability is retired; Kafka and RabbitMQ instance charts and the RabbitMQ
operator remain independent roots, while NATS and Strimzi stay in the disabled
`platform-apps` source catalog.

For retained wrappers with a verified primary application, the initial migrated
chart version is `MAJOR.0.0` and the path uses `vMAJOR`. For example, `delivery`
is at `v3` / `3.0.0` because its Argo CD identity integration targets Argo CD
runtime `v3.6.2`, while the upstream `argo-cd` Helm chart remains at `10.18.2`.
Multi-provider capabilities without one primary runtime retain their own chart streams.

### Upstream Harbor

The [source record](../catalog/upstream/harbor/v2/package.yaml) pins Helm chart
`harbor` `1.19.4` from `https://helm.goharbor.io` (Harbor runtime `2.15.4`). It
is opt-in and is not accepted by local chart build or publish commands. The
compatibility range remains Kubernetes 1.34–1.36; use that range for validation.

For a previously enabled `registry` release, pass the old `harbor:` mapping
as top-level upstream Helm values, layered after the catalog preset. The
preset is empty because the old wrapper supplied no Harbor values. Do not copy
`features.harbor.enabled` or the platform wrapper's schema into upstream values.
If the old feature was disabled, leave the upstream chart absent. Before any
live migration, review TLS, credentials, storage, backup, and the resource diff
under the same release name, namespace and controller. Do not uninstall or
prune first. The source record does not verify artifact identity or ownership.
