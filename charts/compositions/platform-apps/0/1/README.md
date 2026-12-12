# platform-apps (0/1)

`platform-apps` is a standalone Helm chart for a passive application catalog,
opt-in presets, and native Argo CD or Flux delivery resources. It has no
dependency on `gitops-repo` or a generated repository scaffold. By default it
renders nothing; it does not install either controller or the applications
directly.

## Separate preset, topology, and application inputs

The [`presets/minimal.yaml`](presets/minimal.yaml) preset opts into the Gateway
CRDs Git-chart recipe and the OpenTelemetry Collector HTTP Helm-chart recipe.
It contains no cluster topology or source location. Supply those independently:

```sh
helm template platform-apps charts/compositions/platform-apps/0/1 \
  -f charts/compositions/platform-apps/0/1/presets/minimal.yaml \
  -f charts/compositions/platform-apps/0/1/examples/single-cluster-argocd/topology.yaml \
  -f charts/compositions/platform-apps/0/1/examples/single-cluster-argocd/applications.yaml
```

The mixed Argo/Flux example uses the same three-file interface with the two
files under `examples/mixed-argocd-flux/`. A topology selects exactly one
controller per cluster. `applications.<cluster-name>` holds optional
application-specific recipes; the passive catalog defaults and named preset
remain independent from topology. Set `catalog.<recipe>.enabled: true` to opt
into a single recipe without selecting the whole `minimal` preset.

## Source pin contract

- Git sources require a lowercase 40- or 64-character commit SHA. Argo CD
  receives it as `Application.spec.source.targetRevision`; Flux receives it as
  `GitRepository.spec.ref.commit`. Branch names and tags are not accepted.
- HTTP Helm sources require an exact semantic version, not a range. Argo CD
  receives the version as `targetRevision`; Flux receives it as
  `HelmRelease.spec.chart.spec.version`.
- OCI sources require a `sha256:<64 lowercase hex>` digest and are supported
  only for Flux here. Set `source.url` to the OCI chart URL including the
  chart path. The digest is written to `OCIRepository.spec.ref.digest`
  and the `HelmRelease` references that `OCIRepository` using `chartRef`. This
  chart does not claim that Argo CD `targetRevision` provides equivalent OCI
  digest pinning, so OCI sources are rejected for Argo delivery.

The examples use synthetic `.invalid` endpoints and format-only pins. They are
not deployable and do not prove artifact identity. No credentials belong in
chart values. Configure private repository access out of band using the
controller's existing identity mechanism. Credential-free HTTPS or SCP-style
Git URLs are supported; credential-bearing URL authorities are rejected.

## Ownership and lifecycle

Argo CD `Application` resources and Flux `GitRepository`, `HelmRepository`,
`OCIRepository`, `Kustomization`, and `HelmRelease` resources are emitted only
for the selected controller. Argo Applications have no automated sync or
prune policy. Flux Kustomizations set `prune: false`; deleting a HelmRelease
may still uninstall its Helm release, so review release ownership and
persistent-resource retention before changing the source. Keep controller,
CRD, and stateful-instance lifecycles separate. This chart has no controller
credentials, cluster bootstrap, release automation, or live deployment logic.

Helm validates chart values and rendering, not controller versions, CRDs,
RBAC, repository access, or reconciliation. Verify those independently before
adoption. The isolated render test is `bash tests/ci-platform-apps.sh`; it
renders this chart only. The optional GitOps repository structure generator is
documented in [`gitops-repo`](../../../generators/gitops-repo/v0/README.md).
