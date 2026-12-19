# Getting started: first application

## Goal

Render the public first HTTP application example offline and understand the remaining checks before deploying it with native Helm.

## What you will get

- A schema-validated Deployment and internal ClusterIP Service manifest
- Explicit next steps and limits for adapting the placeholder image before any live deployment

## Prerequisites

- Helm v3.19.0 (or the version pinned in CI)
- Repository checkout with `charts/capabilities/applications/v0`
- No cluster, kubectl, or network access is required for the offline render

## Required permissions

None for offline rendering. A later live installation requires separately
authorized namespace-scoped Helm and Kubernetes permissions.

## Required resources

The chart's own values contract and the synthetic input at
[`examples/01-first-application/values.yaml`](../../examples/01-first-application/values.yaml).

## Configuration

This example passes only the selected chart's own values. There is no
repository-wide workload release profile.

The complete schema-checked values are in the [public example](../../examples/01-first-application/values.yaml).

Do not put credentials or real endpoints in values. Use Secret references for sensitive inputs.

## Offline preview

Render the chart and inspect the output; this command performs no cluster
write:

   ```sh
   helm template first-http charts/capabilities/applications/v0 \
     --namespace examples \
     --values examples/01-first-application/values.yaml
   ```

## What the render verifies

- The chart schema accepts the values and emits a Deployment and ClusterIP Service
- The manifest contains HTTP readiness/liveness probe declarations
- The Service is internal; no Ingress, Gateway, or external exposure is emitted
- No secret or credential appears in the example or rendered output

## Expected result

The render should contain one `apps/v1` Deployment and one `v1` ClusterIP
Service in `examples`. This does not establish that the image exists, serves
HTTP, becomes ready, or is reachable in a cluster.

## Common problems

| Problem | Cause | Recovery |
|---|---|---|
| Schema or render fails | Values do not match the chart contract | Compare with the application chart README and example |
| Probe path/port is wrong | Image does not serve the configured endpoint | Adapt probe path and named port to the approved image contract |
| Image is a placeholder | Example uses `example.invalid` | Replace with an approved immutable image before deployment |

## Updating

For any separately approved live deployment, first replace the placeholder with
an approved immutable image and verify its actual HTTP path/port. Confirm target
cluster context, Kubernetes version, namespace RBAC, and network/image access;
then render and review the exact final values before installing. Verify
Deployment readiness and Service routing in the target cluster. These runtime
steps have not been performed as part of this offline example.

## Cleanup

No cleanup is needed after offline rendering; it writes no cluster resources.
For a separately authorized live test, remove only its release:

```sh
helm uninstall <release-name> -n <target-namespace>
```

Review ownership and reclaim rules before deleting; retained PVCs or external data are not removed by Helm uninstall. Never remove stateful entries without a migration or retirement plan.

## Limitations

- This guide describes an offline render only; native Helm install and live-cluster end-to-end verification are not demonstrated
- The example image uses `.invalid`; replace with an approved immutable image and confirmed HTTP probe contract before live use
- Argo CD and Flux delivery remain separate opt-in paths (see Deployment options)
- This catalog does not install Argo CD, Flux, or any controller; you provide an existing controller for GitOps delivery

## Related guides

- [Getting started: overview](overview.md)
- [Catalog inventory](../catalog.md)
- [Lifecycle and safety](../lifecycle.md)
- [User scenarios — Applications](../../specs/03-user-scenarios.md#applications) (US-010…US-023)
- [User scenarios — Delivery & Portability](../../specs/03-user-scenarios.md#delivery-portability) (US-060…US-069)
- [Security foundation](../security.md)
