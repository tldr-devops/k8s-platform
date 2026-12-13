# k8s-platform: Configured Reference Platform

This repository provides a **reference platform configuration** — a curated set of Helm charts, version-pinned dependencies, and validated integration patterns. The standalone [platform-apps chart](charts/compositions/platform-apps/0/1) composes a passive application catalog into native Argo CD or Flux delivery resources. The optional [gitops-repo generator](charts/generators/gitops-repo/v0) materializes repository structure, controller handoff notes, bootstrap, and explicitly pinned per-cluster links to that chart.

## Standalone application composition

```sh
helm template platform-apps charts/compositions/platform-apps/0/1 \
  -f charts/compositions/platform-apps/0/1/presets/minimal.yaml \
  -f charts/compositions/platform-apps/0/1/examples/single-cluster-argocd/topology.yaml \
  -f charts/compositions/platform-apps/0/1/examples/single-cluster-argocd/applications.yaml
```

The named preset, cluster topology, and source/application values are separate
inputs. By default the chart is passive and renders nothing; it does not depend
on the repository generator or install Argo CD/Flux. Git sources require commit
SHAs, HTTP Helm sources use exact versions, and Flux OCI sources use a digest in
the native `OCIRepository.spec.ref.digest` field. See the chart README for the
pin contract and ownership caveats.

## Optional GitOps repository structure

```sh
# Materialize the separate organization, topology, and bundle inputs
OUT="staging/gitops-repo-$(date +%Y%m%d-%H%M%S)"
CHART=charts/generators/gitops-repo/v0
helm template gitops-repo "$CHART" \
  -f "$CHART/examples/single-cluster-argocd/organization.yaml" \
  -f "$CHART/examples/single-cluster-argocd/clusters.yaml" \
  -f "$CHART/examples/single-cluster-argocd/bundles.yaml" \
  | "$CHART/materialize.sh" "$OUT"
```

The generator is opt-in. It owns organization/controller/cluster structure,
optional Argo root bootstrap, and optional source-pinned links to `platform-apps`;
application recipes and their native Argo/Flux delivery remain in that chart.
The generated files are not applied automatically. Examples use synthetic
`.invalid` endpoints and format-only pins and are not deployable. See the
generator [README](charts/generators/gitops-repo/v0/README.md) and isolated
chart tests (`bash tests/ci-gitops-generator.sh` and
`bash tests/ci-platform-apps.sh`).

## Chart-first adoption

Each chart owns its `Chart.yaml`, values, schema, documentation and any chart-
specific examples under `charts/<domain>/<package>/<stream>`. There is no
repository-wide installable values bundle: pass only that chart's values and
the required `global` settings to each independent Helm release. Keep operators,
CRDs and stateful instances in separate release lifecycles. The cross-chart YAML
under `tests/fixtures` is synthetic test input, not a deployment profile.

`platform-apps` remains a separate opt-in composition for application recipes
and native Argo CD/Flux resources; it is not a wrapper around the capability
charts. Review its chart README and source/ownership caveats before adoption.

## Quick preview: render-only, no cluster

```sh
make build
chart=$(python3 scripts/chart_paths.py telemetry-agent)
helm template demo "$chart" -f "$chart/examples/collector.yaml"
```

Requires Python 3, `make`, Helm, and tracked chart locks. See the [release guide](docs/release-and-security-updates.md) for the lock contract.

## Validation & release

- `make validate`: unit, chart metadata/discovery, common values, and Gateway API source checks
- `make build`: build locked dependencies and lint discovered chart roots
- `make render`: offline rendering for the configured Kubernetes matrix
- Update chart SemVer, local parent pins, README, schema, and tests together
- [Publishing and dependency maintenance](docs/release-and-security-updates.md)

## Key documentation

- [Authentication & SSO contract](docs/authentication.md)
- [Security foundation](docs/security.md)
- [Connectivity & tunnels](docs/connectivity.md)
- [Operator selection](docs/operator-selection.md)
- [Lifecycle & recovery](docs/lifecycle.md)
- [Sealed Secrets](docs/sealed-secrets.md)
- [OpenBao](docs/openbao.md)
- [Settings reference](docs/settings.md)
- [Catalog inventory](docs/catalog.md)

## License

Apache-2.0 — see [LICENSE](LICENSE).
