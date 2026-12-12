# gitops-repo generator (v0)

`gitops-repo` is an opt-in render-time generator for organization, controller,
cluster, and bootstrap structure. It can optionally link one cluster to a pinned
`platform-apps` chart. It does not own application recipes or emit each
application's Argo/Flux delivery resources; those belong to the standalone
[`platform-apps` chart](../../../compositions/platform-apps/0/1). It does not
install controllers or apply the generated files.

## Separate organization, topology, and bundle inputs

The generator is passive by default (`enabled: false`, no clusters, and no
bundles). Its inputs are separate Helm values files:

- `organization.yaml` — organization name and teams.
- `clusters.yaml` — GitOps repository identity, optional Argo root bootstrap,
  cluster endpoints, and controller topology.
- `bundles.yaml` — optional `platform-apps` chart source pin and the app chart's
  own preset/catalog/application values. The generator injects the matching
  cluster topology into each bundle's chart values and enables that chart.

Single-cluster Argo example:

```sh
set -euo pipefail
OUT="staging/gitops-repo-$(date +%Y%m%d-%H%M%S)"
CHART=charts/generators/gitops-repo/v0
helm template gitops-repo "$CHART" \
  -f "$CHART/examples/single-cluster-argocd/organization.yaml" \
  -f "$CHART/examples/single-cluster-argocd/clusters.yaml" \
  -f "$CHART/examples/single-cluster-argocd/bundles.yaml" \
  | "$CHART/materialize.sh" "$OUT"
```

The mixed Argo/Flux example uses the three corresponding files under
`examples/mixed-argocd-flux/`. A cluster without an entry in `bundles` gets
structure and an empty controller `kustomization.yaml` only; no
`platform-apps` link is generated. The Argo bootstrap root Application is
separately opt-in through `catalog.argoBootstrap.enabled`.

## Pin interface for release automation

All pins are inputs in the generated consumer configuration; generated example
pins are synthetic and do not identify real artifacts.

| Input location | Pin format | Native rendered field |
|---|---|---|
| `repository.revision` (only for Argo bootstrap) | Lowercase Git commit SHA, 40 or 64 hex characters | Root `Application.spec.source.targetRevision` in `bootstrap/argocd/<cluster>-root-application.yaml` |
| `bundles.<cluster>.source.revision` (`type: git-helm`) | Lowercase Git commit SHA, 40 or 64 hex characters | Argo bundle `Application.spec.source.targetRevision`; Flux `GitRepository.spec.ref.commit` |
| `bundles.<cluster>.source.version` (`type: helm-http`) | Exact SemVer; ranges and tags are rejected | Argo bundle `Application.spec.source.targetRevision`; Flux `HelmRelease.spec.chart.spec.version` |
| `bundles.<cluster>.source.digest` (`type: helm-oci`) | `sha256:` followed by 64 lowercase hex characters | Flux `OCIRepository.spec.ref.digest`; the `HelmRelease.chartRef` references that source |
| `bundles.<cluster>.values.catalog.gatewayCrdsGit.source.revision` | Lowercase Git commit SHA, 40 or 64 hex characters | Passed into `platform-apps`; Argo `Application.spec.source.targetRevision` or Flux `GitRepository.spec.ref.commit` |
| `bundles.<cluster>.values.catalog.otelCollectorHelmDaemonSet.source.version` | Exact SemVer | Passed into `platform-apps`; Argo `Application.spec.source.targetRevision` or Flux `HelmRelease.spec.chart.spec.version` |
| `bundles.<cluster>.values.applications.<cluster>[].source.revision` / `.version` / `.digest` | Git SHA / exact HTTP SemVer / OCI SHA-256 digest | Passed into `platform-apps`, which renders the matching native pin field above |

`platform-apps` OCI digest links are supported only through Flux
`OCIRepository.spec.ref.digest`. The generator rejects OCI bundle links for
Argo rather than writing a digest into a field this implementation does not
claim to honor. For OCI chart links, `source.url` is the chart's OCI URL; the
link is not a tag-based HelmRepository.

The application-chart pin fields live in the consumer's `bundles.yaml`; the
standalone chart examples keep app topology in `topology.yaml` and sources/apps
in `applications.yaml`. The chart's named `presets/minimal.yaml` belongs only
to `platform-apps` and contains no cluster topology. This separation lets
consumers render `platform-apps` directly without this generator.

## Materialized layout

```text
org/<org>/teams.yaml
controllers/argocd/README.md
controllers/flux/README.md
clusters/<cluster>/cluster.yaml
clusters/<cluster>/argo/apps/kustomization.yaml
clusters/<cluster>/argo/apps/platform-apps.yaml
clusters/<cluster>/flux/apps/kustomization.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-gitrepository.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-helmrelease.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-helmrepository.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-ocirepository.yaml
bootstrap/argocd/<cluster>-root-application.yaml
```

Only paths applicable to the selected controllers and configured bundles are
written. Controller README files are passive handoff notes; controller
installation, credentials, RBAC, and registered-cluster setup remain external.
`cluster.yaml` is metadata, not an Argo cluster Secret. The Argo root descriptor
points to the generated child-Application directory and uses
`delivery.controlPlaneServer`; a child bundle Application targets
`clusters[].server`. Flux output is a Kustomize resource directory for the
consumer-owned root reconciliation.

## Safety and verification

The materializer refuses an existing output path, duplicate paths, unsafe
relative paths, invalid base64, and file/directory conflicts before writing.
No output is applied automatically. Keep credentials and secrets out of Git
URLs and values; credential-bearing URL authorities are rejected. Examples
use `.invalid` endpoints and synthetic hashes only;
they must not be reconciled. Review controller ownership, source access, release
namespace, sync behavior, and deletion semantics before any adoption.

Run the isolated tests:

```sh
bash tests/ci-gitops-generator.sh
bash tests/ci-platform-apps.sh
```

They render only the two GitOps charts and do not contact a cluster or test
other chart packages. No artifact release, publication, or release automation
is performed by this generator.
