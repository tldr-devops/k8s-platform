# Getting started: overview

## Goal

Preview the platform offline, without a cluster, and decide which starting point fits your situation.

## What you will get

- A rendered Helm chart inventory you can inspect locally
- Confirmation of which charts exist, their versions, and their roles
- A clear next step: render the first HTTP application example, connect an existing cluster, or explore platform services

## Prerequisites

- Helm v3.19.0 (or the version pinned in CI)
- Git and access to this repository
- No cluster, kubectl, kind, or cloud account is required for offline preview

## Required permissions

None for offline preview. Reading repository files and running `helm template` locally require no cluster credentials.

## Required resources

A local shell with Helm and the tracked chart locks checked out.

## Configuration

No configuration is required for offline preview. Pass only a chart's own `values.yaml` (or an explicit override file) to `helm template`. Do not add credentials or real endpoints to values.

## Installation

Not applicable — offline preview renders manifests and writes nothing to a cluster.

```sh
# List chart roots
python3 scripts/chart_paths.py --list

# Render a standalone capability chart (example: applications)
cd charts/capabilities/applications/v0 && \
  helm template applications . -f examples/minimal.yaml
```

## Verification

Inspect the rendered output. Confirm:
- Only the selected chart's resources are rendered
- No secrets or credentials appear in plaintext
- Pinned image/source references match `Chart.yaml`

There are no cluster writes to verify.

## Expected result

A set of Kubernetes manifests printed to stdout, or an error if required values are missing.

## Common problems

| Problem | Cause | Recovery |
|---|---|---|
| `Chart.lock` missing or stale | Dependencies not built | Run `make build` / `helm dependency update` on an approved runner; commit real locks |
| Render fails on required values | Missing required input | Supply the documented values file for the chart |
| `helm` not found | Helm not installed | Install Helm (see CI versions) — do not install into the agent's main working environment without explicit approval |

## Updating

Not applicable to offline preview. For chart updates, see [release and security updates](../release-and-security-updates.md).

## Cleanup

Discard the rendered output. Nothing was written to a cluster or to persistent storage.

## Limitations

- Offline preview is render-only: it does not prove live deploy success, controller readiness, CRD availability, or network reachability
- Examples use synthetic `.invalid` endpoints and format-only pins; they are not deployable
- The first HTTP application is a **render-only** example with a placeholder image; live HTTP/runtime behavior is not verified

## Related guides

- [Getting started: first application](first-application.md)
- [First HTTP application example](../../examples/01-first-application/README.md)
- [Catalog inventory](../catalog.md)
- [User scenarios — Getting started](../../specs/03-user-scenarios.md#getting-started)
- [Security foundation](../security.md)
