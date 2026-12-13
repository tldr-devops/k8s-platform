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

## Reference profile (for manual chart adoption)

`profiles/minimal/values.yaml` is the canonical reference bundle enabling identity, delivery, networking, security baseline, secrets, databases, and autoscaling. Its overlays (`single-node.yaml`, `public-cloudflare.yaml`, `platform-apps/cilium-k0s.yaml`, `platform-apps/tailscale-operator.yaml`) are reference values, not installable releases. Copy and overlay per-chart sections with applicable `global` settings; keep controllers and stateful instances in separate release lifecycles. Controller selections in `platform-apps.catalog` are separate releases; stage operators and verify CRDs before applying their custom resources.

Other reference profiles:
- `profiles/management` — Platform team control plane
- `profiles/workload` — Tenant workload baseline
- `profiles/standalone` — Single chart adoption without platform identity
- `profiles/production` — Reusable overlay (3 replicas, 90d backup, Deny policies)

## Quick preview: render-only, no cluster

```sh
make build
chart=$(python3 scripts/chart_paths.py telemetry-agent)
helm template demo "$chart" -f examples/telemetry-agent.yaml
```

Requires Python 3, `make`, Helm, and tracked chart locks. See the [release guide](docs/release-and-security-updates.md) for the lock contract.

## Validation & release

- `make validate`: unit, catalog, common values, and Gateway API source checks
- `make build`: build locked dependencies and lint the catalog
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
