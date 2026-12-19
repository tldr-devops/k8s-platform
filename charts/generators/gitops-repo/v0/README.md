# gitops-repo generator (v0)

`gitops-repo` is an opt-in render-time generator for organization, controller,
cluster, and bootstrap structure. It can optionally link one cluster to a pinned
`platform-apps` chart and emit an editable cluster defaults file wired into the
selected controller's reconciliation. It does not own application recipes or emit each
application's Argo/Flux delivery resources; those belong to the standalone
[`platform-apps` chart](../../../compositions/platform-apps/0/1/README.md). It does not
install controllers or apply the generated files.

## Separate organization, topology, and bundle inputs

The generator is passive by default (`enabled: false`, no clusters, and no
bundles). Its inputs are separate Helm values files:

- `organization.yaml` — organization name and teams.
- `clusters.yaml` — GitOps repository identity, optional Argo root bootstrap,
  cluster endpoints, and controller topology.
- `bundles.yaml` — optional `platform-apps` chart source pin, sparse initial
  cluster/namespace/unit defaults, and the app chart's preset/catalog/application
  values. `defaults` are materialized as an editable cluster values file; the
  separate `values` object configures recipes and is passed inline to the chart.
  The generator injects matching cluster topology and enables that chart.

Single-cluster Argo example:

```sh
set -euo pipefail
OUT="staging/gitops-repo-$(date +%Y%m%d-%H%M%S)"
(cd charts/generators/gitops-repo/v0 && \
  helm template gitops-repo . \
    -f examples/single-cluster-argocd/organization.yaml \
    -f examples/single-cluster-argocd/clusters.yaml \
    -f examples/single-cluster-argocd/bundles.yaml) \
  | charts/generators/gitops-repo/v0/materialize.sh "$OUT"
```

The mixed Argo/Flux example uses the three corresponding files under
`examples/mixed-argocd-flux/`. A cluster without an entry in `bundles` gets
structure and an empty controller `kustomization.yaml` only; no
`platform-apps` link is generated. The Argo bootstrap root Application is
separately opt-in through `catalog.argoBootstrap.enabled`.

## Editable shared defaults

The generator's packaged `values.yaml` contains the canonical global defaults;
its `values.schema.json` contains the full schema under
`definitions.globalContract`. `scripts/sync-common.py` projects these packaged
sources into the `platform-apps` resolver and sparse standalone-consumer
defaults. For each enabled bundle the generator writes
`platform-apps-defaults.yaml` with the full initial `global` object (including
the cluster's name), plus sparse `namespaceDefaults` and `unitDefaults` maps.
The optional `bundles.<cluster>.defaults.global` is a sparse cluster-level
override used to seed that file. Namespace overlays are keyed by Kubernetes
namespace; unit overlays are keyed by `platform-apps` application name. Each
overlay has the same partial schema as `global`; omitted values inherit. The
generated file is validated by the platform-apps chart schema when the chart
reconciles.

Argo bundle Applications use a second Git source with `ref: clusterDefaults`
and a Helm `valueFiles` entry pointing at this file (Argo CD multi-source
Application support, v2.6 or later). Active Argo bundles require
`repository.url` and a branch name in `repository.branch` (not a tag or SHA).
The generated root Application tracks that branch, so commits editing defaults
are observed without repinning the separately pinned platform-apps chart source.
`repository.revision` remains
the legacy pinned fallback for bootstrap-only output when no branch is set.
Consumers on older Argo CD versions must upgrade the controller before enabling
an active bundle; falling back to inline values would make the checked-in file
inert and is intentionally not generated.

For Flux, the generated `kustomization.yaml` uses the native Kustomize
`configMapGenerator` to make the same checked-in file a ConfigMap key. The
platform-apps HelmRelease reads it through `spec.valuesFrom`; the ConfigMap has
the Flux watch label so edits enqueue a HelmRelease reconciliation. The root
Flux Kustomization must itself track the Git branch containing the edit. These
are native GitOps resources; no custom controller or deployment CLI is used.

The `platform-apps` resolver applies chart defaults, cluster `global`, namespace,
unit, then explicit application values. A missing layer inherits;
`nodeSelector: {}` and `tolerations: []` explicitly clear those scheduling
values. Shared defaults are projected only by an explicit `platformDefaults`
adapter; external charts receive no arbitrary platform global object. See the
[platform-apps values contract](../../../compositions/platform-apps/0/1/README.md#shared-platform-defaults-and-explicit-component-adapters).

The secure workflow is Argo-only and lives under `examples/single-cluster-argocd/`;
the generic mixed Argo/Flux example remains independent. Bootstrap the native
Argo CD owner first, then layer these values overlays one at a time. The repo
does not generate readiness dependencies:

1. Apply
   `examples/single-cluster-argocd/bootstrap/argocd-namespace.yaml` through the
   existing cluster bootstrap owner, then install Argo CD with the existing
   `argo/argo-cd` contract pinned to 10.18.2 and
   `charts/compositions/platform-apps/0/1/examples/argo-native-bootstrap-values.yaml`.
   The exact native Helm command is in the platform-apps README. Do not use
   `--create-namespace`; the native Helm release owns Argo CD resources only.
   `argocd` is not created by the tenants chart, and Argo CD's chart is not
   enabled in any subsequent platform-apps catalog stage.
2. `secure-baseline.yaml` creates Argo-owned Applications for the security and
   tenant releases. The `platform-apps` preset does not select the Argo CD
   chart, so it cannot co-own the native Helm release. Wait for the policies,
   RuntimeClass and namespaces to be healthy; verify the existing CNI enforces
   NetworkPolicy.
3. `secure-authentik-db-controllers.yaml` enables the existing pinned
   CloudNativePG and Barman recipes. Wait for controller deployments and CRDs.
   `secure-postgresql.yaml` then creates a separate Authentik Cluster and
   references the existing `authentik-backups` ObjectStore; wait for its app
   credential and CA Secrets. No credentials are embedded.
4. `secure-access-identity.yaml` installs the Access Blueprint ConfigMap and
   narrow Cilium policies. `secure-authentik.yaml` reuses the existing
   `minimal-authentik` values. Wait for the Blueprint and application before
   `secure-delivery-identity.yaml` enables Argo OIDC/RBAC. The referenced
   `authentik-config` and `argocd-oidc` Secrets remain externally owned.
5. `secure-gateway-crds.yaml` enables only the pinned Gateway API CRDs. The
   Cilium Gateway CRDs/controller and TLS Secrets remain external prerequisites.
   `secure-networking-private.yaml` then provisions both Cilium Gateways with no
   Tailscale class, no Tailscale hostname annotation and no VPN recipe. All
   built-in Authentik/Argo routes use the private Gateway. The public Gateway is
   enabled only for future workload routes; no built-in route or DNS record uses
   it. Both TEST-NET LoadBalancer source ranges are synthetic and provide no
   evidence of internal or public reachability.

All stages are separate native Argo Applications with synthetic pins; no Flux,
monitoring or scanners are enabled in this workflow. Rendered manifests do not
prove controller readiness, database recovery, runtime support or reachability.
See [`docs/lifecycle.md`](../../../../docs/lifecycle.md) and
[`docs/authentication.md`](../../../../docs/authentication.md) for the existing
bootstrap and database contract.

## Pin interface for release automation

All pins are inputs in the generated consumer configuration; generated example
pins are synthetic and do not identify real artifacts.

| Input location | Pin format | Native rendered field |
|---|---|---|
| `repository.branch` (active Argo bundles and root Application) | User-selected branch name, e.g. `main`; required for an Argo bundle so committed defaults are watched | Root Application source and the `$clusterDefaults` source `targetRevision` |
| `repository.revision` (bootstrap-only fallback when no branch is supplied) | Lowercase Git commit SHA, 40 or 64 hex characters | Root `Application.spec.source.targetRevision` |
| `bundles.<cluster>.source.revision` (`type: git-helm`) | Lowercase Git commit SHA, 40 or 64 hex characters | Argo bundle `Application.spec.sources[0].targetRevision`; Flux `GitRepository.spec.ref.commit` |
| `bundles.<cluster>.source.version` (`type: helm-http`) | Exact SemVer; ranges and tags are rejected | Argo bundle `Application.spec.source.targetRevision`; Flux `HelmRelease.spec.chart.spec.version` |
| `bundles.<cluster>.source.digest` (`type: helm-oci`) | `sha256:` followed by 64 lowercase hex characters | Flux `OCIRepository.spec.ref.digest`; the `HelmRelease.chartRef` references that source |
| `bundles.<cluster>.values.catalog.gatewayCrdsGit.source.revision` | Lowercase Git commit SHA, 40 or 64 hex characters | Passed into `platform-apps`; Argo `Application.spec.source.targetRevision` or Flux `GitRepository.spec.ref.commit` |
| `bundles.<cluster>.values.catalog.{security,tenants,access,delivery,postgresql,networking}.source.url` / `.revision` | Git URL plus lowercase Git commit SHA, 40 or 64 hex characters | Passed into `platform-apps`; independent native Git-Helm release per catalog recipe |
| `bundles.<cluster>.values.catalog.otelCollectorHelmDaemonSet.source.version` | Exact SemVer | Passed into `platform-apps`; Argo `Application.spec.source.targetRevision` or Flux `HelmRelease.spec.chart.spec.version` |
| `bundles.<cluster>.values.applications.<cluster>[].source.revision` / `.version` / `.digest` | Git SHA / exact HTTP SemVer / OCI SHA-256 digest | Passed into `platform-apps`, which renders the matching native pin field above |

`platform-apps` OCI digest links are supported only through Flux
`OCIRepository.spec.ref.digest`. The generator rejects OCI bundle links for
Argo rather than writing a digest into a field this implementation does not
claim to honor. For OCI chart links, `source.url` is the chart's OCI URL; the
link is not a tag-based HelmRepository.

The application-chart pin fields live in the consumer's `bundles.yaml`; the
standalone chart examples keep app topology in `topology.yaml` and sources/apps
in `applications.yaml`. The chart's named `presets/minimal.yaml` and
`presets/secure-baseline.yaml` belong only to `platform-apps` and contain no
cluster topology. This separation lets
consumers render `platform-apps` directly without this generator.

## Materialized layout

```text
org/<org>/teams.yaml
controllers/argocd/README.md
controllers/flux/README.md
clusters/<cluster>/cluster.yaml
clusters/<cluster>/argo/apps/kustomization.yaml
clusters/<cluster>/argo/apps/platform-apps.yaml
clusters/<cluster>/argo/apps/platform-apps-defaults.yaml
clusters/<cluster>/flux/apps/kustomization.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-gitrepository.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-helmrelease.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-helmrepository.yaml
clusters/<cluster>/flux/apps/pa-<cluster>-ocirepository.yaml
clusters/<cluster>/flux/apps/platform-apps-defaults.yaml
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

### Regenerate without overwriting consumer changes

Materialize each regeneration into a new, empty staging directory outside the
consumer repository. The materializer intentionally refuses any existing
destination, including a nonempty one; do not remove or reuse a consumer tree to
make regeneration succeed. Compare the staged output with the consumer tree
using a recursive diff, then manually merge only reviewed changes into the
consumer repository. Preserve consumer-owned edits, credentials (which should
not be in generated inputs), and files absent from the staged output. Resolve
conflicts as ordinary reviewed changes; do not replace the consumer tree
wholesale. Keep the staging output until review is complete, then clean up only
that task-created staging directory.

Run the isolated tests:

```sh
bash tests/ci-gitops-generator.sh
bash tests/ci-platform-apps.sh
```

They render only the two GitOps charts and do not contact a cluster or test
other chart packages. No artifact release, publication, or release automation
is performed by this generator.
