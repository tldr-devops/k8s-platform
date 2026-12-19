# Documentation index

This index organizes the k8s-platform documentation by user goal and role. Start with the [project README](../README.md), which answers what k8s-platform is, what is mandatory versus optional, whether GitOps is required, and whether an existing cluster can be used.

The repository is a template, not a customer installation. The public first HTTP application example is render-only and uses a placeholder `.invalid` image; it does not prove a live deployment or HTTP response.

## Navigation by role

### Beginner

| Goal | Document |
|---|---|
| Understand what the platform is and what is optional | [project README](../README.md) |
| Preview offline without a cluster | [Getting started: overview](getting-started/overview.md) |
| Render your first chart | [Getting started: first application](getting-started/first-application.md) |
| Browse the chart catalog | [Catalog inventory](catalog.md) |
| Learn core concepts | [Concepts](concepts/) |

### Application developer

| Goal | Document |
|---|---|
| Deploy a container image / HTTP API | [User scenarios — Applications](../specs/03-user-scenarios.md#applications) (US-010…US-012) |
| Portable application contract | [Application contract](../specs/04-application-contract.md) |
| Configure application autoscaling | [Application autoscaling](application-autoscaling.md) |
| Render one portable application across environments | [Portable application example](../examples/02-portable-application/README.md) (`render-only`) |
| Offline background worker Job example | [Public examples](../examples/README.md) → [Background worker](../examples/03-background-worker/README.md) (`render-only`) |
| Offline first HTTP application example | [Public examples](../examples/README.md) → [First HTTP application](../examples/01-first-application/README.md) (`render-only`) |
| First application on a cluster | [Getting started: first application](getting-started/first-application.md) |
| Bind an existing database or service | [User scenarios — Infrastructure Dependencies](../specs/03-user-scenarios.md#infrastructure-dependencies) |
| Configuration reference | [Settings reference](settings.md) |

### Platform administrator

| Goal | Document |
|---|---|
| Select and operate capability, instance, delivery charts | [project README](../README.md) > Components and capabilities |
| Choose Helm, Argo CD, or Flux | [project README](../README.md) > Deployment options |
| Shared identity (Authentik → Argo CD) | [Shared identity](authentication.md) |
| Secrets: Sealed Secrets / OpenBao | [Sealed Secrets](sealed-secrets.md), [OpenBao](openbao.md) |
| VPN and tunnels (Tailscale, cloudflared) | [VPN and tunnels](connectivity.md) |
| Stateful provider selection | [Stateful provider selection](operator-selection.md) |
| Stage, upgrade, recover, retire | [Lifecycle and safety](lifecycle.md) |

### Operator

| Goal | Document |
|---|---|
| Health checks, troubleshooting, outage diagnosis | [User scenarios — Operations](../specs/03-user-scenarios.md#operations) (US-080…US-084) |
| Backup and restore | [Lifecycle and safety](lifecycle.md), [user scenarios](../specs/03-user-scenarios.md#operations) (US-085, US-086) |
| Upgrades and rollback | [Lifecycle and safety](lifecycle.md), [release and security updates](release-and-security-updates.md) |
| Release and security update process | [Release and security updates](release-and-security-updates.md) |
| Security foundation and policy scope | [Security foundation](security.md) |

### Repository developer

| Goal | Document |
|---|---|
| Chart roots, discovery, locks, versions | [Catalog inventory](catalog.md), `python3 scripts/chart_paths.py --list` |
| Build, validate, render | [project README](../README.md) > Development and contributing |
| Release preparation and publication | [Release and security updates](release-and-security-updates.md) |
| Architecture decisions | [Architecture decision records](adr/) |
| Shared values and inheritance | [Settings reference](settings.md) |

## "I want to…" scenario map

| If you want to… | Start here | Support |
|---|---|---|
| Preview offline, no cluster writes | [Getting started: overview](getting-started/overview.md) | Render-only |
| Deploy a first application | [Getting started: first application](getting-started/first-application.md) | Guide (standalone package) |
| Connect an existing cluster | [User scenarios — Getting Started](../specs/03-user-scenarios.md#getting-started) (US-003) | Partial |
| Install one component | [User scenarios — Getting Started](../specs/03-user-scenarios.md#getting-started) (US-004) | Current |
| Deploy via native Helm | [User scenarios — Delivery & Portability](../specs/03-user-scenarios.md#delivery-portability) (US-060) | Current |
| Deploy via Argo CD | [User scenarios — Delivery & Portability](../specs/03-user-scenarios.md#delivery-portability) (US-061) | Current |
| Deploy via Flux | [User scenarios — Delivery & Portability](../specs/03-user-scenarios.md#delivery-portability) (US-062) | Current |
| Compare portable application values across environments | [Portable application example](../examples/02-portable-application/README.md) | Render-only |
| Generate a GitOps repo scaffold | [User scenarios — Delivery & Portability](../specs/03-user-scenarios.md#delivery-portability) (US-063) | Current |
| Add SSO (Authentik → Argo CD) | [Shared identity](authentication.md) | Partial |
| Manage secrets (Sealed Secrets) | [Sealed Secrets](sealed-secrets.md) | Current |
| Add VPN/tunnel (Tailscale, cloudflared) | [VPN and tunnels](connectivity.md) | Partial |
| Upgrade, rollback, backup, restore | [Lifecycle and safety](lifecycle.md) | Partial |
| Check current chart inventory and versions | [Catalog inventory](catalog.md) | Reference |
| Check compatibility and delivery matrix | [Reference: compatibility](reference/compatibility.md) | Reference |

## Where documents live

User-facing guides and reference documents are under `docs/`. Chart-specific reference (values schema, examples, README) lives with each chart under `charts/<domain>/<package>/vN`. Specifications (FR/PR/US/PORT IDs) live under `specs/`. Architecture decisions live under `docs/adr/`. Workflow-owned links (for example chart README references to `docs/lifecycle.md`) intentionally keep the root `docs/*.md` paths so existing links remain valid.
