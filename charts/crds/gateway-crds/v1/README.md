# Gateway CRDs Chart

Pinned Gateway API and Envoy Gateway CRDs for cluster-scoped installation via Helm.

## Overview

This chart packages the pinned Gateway API (standard channel) and Envoy Gateway CRDs from its chart-owned `files/` source set so they can be installed through a Helm release rather than applied directly via CI. Upstream source metadata and licenses are kept alongside the owner under `sources/`.

## CRD Sources

| Source | Version | Channel | File |
|--------|---------|---------|------|
| Gateway API | `v1.6.3` | Standard | `files/standard-install.yaml` |
| Envoy Gateway | `1.10.0` | - | `files/gateway.envoyproxy.io_*.yaml` |

Versions and SHA-256 hashes are recorded in `sources/*/source.json` for integrity verification; upstream license texts are retained in the corresponding `sources/*/LICENSE` files. The chart bundles these exact CRD files in `files/`; versions are not configurable via values.

## Installation

```bash
# Install Gateway API CRDs only (default)
(cd charts/crds/gateway-crds/v1 && \
  helm upgrade --install gateway-crds . \
    --namespace gateway-system --create-namespace)

# Install both Gateway API and Envoy Gateway CRDs
(cd charts/crds/gateway-crds/v1 && \
  helm upgrade --install gateway-crds . \
    --namespace gateway-system --create-namespace \
    --set envoyGateway.enabled=true)
```

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `gatewayApi.enabled` | `true` | Install Gateway API standard channel CRDs |
| `envoyGateway.enabled` | `false` | Install Envoy Gateway CRDs |

## Lifecycle and Safety

- **CRDs are cluster-scoped**: They exist outside any namespace and persist across namespace deletion.
- **No automatic deletion on uninstall**: All CRDs have `helm.sh/resource-policy: keep` and `argocd.argoproj.io/sync-options: Prune=confirm,Delete=confirm` annotations. Uninstalling the Helm release will not remove the CRDs.
- **Upgrade order**: Update CRDs *before* upgrading controllers. See [docs/lifecycle.md](../../../../docs/lifecycle.md).
- **No forced upgrades**: This chart does not automatically upgrade CRDs. To update CRDs, run `scripts/update-gateway-crds.py` to refresh the vendored files, then `helm upgrade` this chart.

## Upgrading CRDs

1. Run `scripts/update-gateway-crds.py` to fetch new versions and update this chart's `files/` and `sources/` with verified hashes.
2. Run `helm upgrade gateway-crds .` from this chart directory (no values changes needed).
3. Wait for CRD `Established` condition before upgrading controllers.

```bash
kubectl wait --for=condition=Established crd/<crd-name> --timeout=120s
```

## Uninstall Caveats

Uninstalling this chart **does not remove CRDs** due to the `keep` resource policy. This is intentional: CRD deletion would cascade to all custom resources of those types, causing data loss.

**Do not delete CRDs manually** except through an explicit, reviewed migration procedure. Deleting CRDs removes all custom resources of those types. There is no safe label-based selector for Envoy Gateway CRDs; the Gateway API bundle label (`gateway.networking.k8s.io/bundle-version`) applies only to Gateway API CRDs.

## Rendering for Review

```bash
# Render Gateway API CRDs only
(cd charts/crds/gateway-crds/v1 && helm template gateway-crds . --include-crds)

# Render both Gateway API and Envoy Gateway CRDs
(cd charts/crds/gateway-crds/v1 && helm template gateway-crds . --include-crds --set envoyGateway.enabled=true)
```

## Verification

The `scripts/update-gateway-crds.py --check` script verifies that vendor files match their recorded hashes and versions. Run this in CI to detect drift.
