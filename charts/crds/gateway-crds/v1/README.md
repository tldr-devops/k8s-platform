# Gateway CRDs Chart

Pinned Gateway API and Envoy Gateway CRDs for cluster-scoped installation via Helm.

## Overview

This chart packages the pinned Gateway API (standard channel) and Envoy Gateway CRDs from `vendor/` so they can be installed through a Helm release rather than applied directly via CI. This enables GitOps consumers to manage CRD lifecycle through their delivery pipeline.

## CRD Sources

| Source | Version | Channel | File |
|--------|---------|---------|------|
| Gateway API | `v1.6.3` | Standard | `vendor/gateway-api/standard-install.yaml` |
| Envoy Gateway | `1.10.0` | - | `vendor/envoy-gateway/*.yaml` |

Versions are recorded in `vendor/*/source.json` with SHA-256 hashes for integrity verification. The chart bundles these exact files in `files/`; versions are not configurable via values.

## Installation

```bash
# Install Gateway API CRDs only (default)
helm upgrade --install gateway-crds charts/crds/gateway-crds/v1 \
  --namespace gateway-system --create-namespace

# Install both Gateway API and Envoy Gateway CRDs
helm upgrade --install gateway-crds charts/crds/gateway-crds/v1 \
  --namespace gateway-system --create-namespace \
  --set envoyGateway.enabled=true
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

1. Run `scripts/update-gateway-crds.py` to fetch new versions and update `vendor/` with verified hashes.
2. Run `helm upgrade gateway-crds charts/crds/gateway-crds/v1` (no values changes needed).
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
helm template gateway-crds charts/crds/gateway-crds/v1 --include-crds

# Render both Gateway API and Envoy Gateway CRDs
helm template gateway-crds charts/crds/gateway-crds/v1 --include-crds --set envoyGateway.enabled=true
```

## Verification

The `scripts/update-gateway-crds.py --check` script verifies that vendor files match their recorded hashes and versions. Run this in CI to detect drift.
