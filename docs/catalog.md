# Catalog inventory

Run `python3 scripts/chart_paths.py --list` to enumerate the bounded source chart
roots. A package normally lives at `charts/<domain>/<package>/vN` and is resolved by
`Chart.yaml` name. Legacy-layout packages have one current major stream, with `vN` matching
its chart version. `Chart.yaml` is the package metadata source of truth; cached
subcharts and chart-owned source bundles are not package roots.

| Domain | Packages |
| --- | --- |
| `capabilities` | access, applications, autoscaling, backup, databases, delivery, networking, object-storage, observability, secrets, security, storage, tenants |
| `agents` | telemetry-agent, telemetry-agent-standalone |
| `crds` | gateway-crds |
| `instances` | kafka, postgresql, rabbitmq |
| `integrations` | cloudflared |
| `operators` | rabbitmq-operator |
| `libraries` | helpers (not installable) |
| `compositions` | platform-apps |
| `generators` | gitops-repo |

There is no duplicate root package catalog: chart discovery, build, release and
publish paths read the chart roots directly. External dependency coordinates
remain pinned in their owning `Chart.yaml` or `platform-apps` values, with
approved sources checked by CI. OCI publication uses the chart name and version;
see [release guidance](release-and-security-updates.md).

`platform-apps` uses `charts/compositions/platform-apps/X/Y`, with each supported
line's `Chart.yaml` as its metadata. The resolver defaults to the highest numeric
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
is at `v3` / `3.0.3` because its Argo CD identity integration targets Argo CD
runtime `v3.6.2`, while the upstream `argo-cd` Helm chart remains at `10.18.2`.
Multi-provider capabilities without one primary runtime retain their own chart streams.

### Unmanaged upstream Harbor

Harbor is not a local chart, but the disabled `platform-apps.catalog.harbor`
recipe pins the upstream `harbor` chart `1.19.4` from `https://helm.goharbor.io`
with empty values. Its chart-owned README retains the upstream app version and
Kubernetes compatibility metadata formerly duplicated in a source-only root
record. A consumer managing an existing `registry` release must pass old
`harbor:` settings as upstream chart values, and must not copy
`features.harbor.enabled` or the retired platform wrapper schema. Review TLS,
credentials, storage, backup, ownership and the resource diff under the same
release name, namespace and controller before any live migration. Do not
uninstall or prune first. No artifact-identity guarantee is made for Harbor.
