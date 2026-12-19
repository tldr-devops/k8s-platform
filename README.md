# k8s-platform: Configured Reference Platform

This repository provides a **reference platform configuration** — a curated set of Helm charts, version-pinned dependencies, and validated integration patterns. It is a template repository, not a customer installation: never commit credentials or real cluster endpoints.

## What is k8s-platform?

k8s-platform is a collection of independent, version-pinned Helm charts organized by role (`charts/<domain>/<package>/vN`). Each chart owns its `Chart.yaml`, values, JSON schema, documentation, and examples. There is **no repository-wide installable values bundle**: pass only a chart's own values and the required `global` settings to each independent Helm release. Chart discovery, build, lock, and publish read the chart roots directly; `Chart.yaml` is the package metadata source of truth.

The standalone **platform-apps** composition (`charts/compositions/platform-apps/0/1`, chart version `0.1.3`) renders a **passive** application catalog into native Argo CD or Flux delivery resources from your cluster, topology, and source inputs. It does not install Argo CD or Flux, does not depend on the `gitops-repo` generator, and renders nothing by default.

The optional **gitops-repo** generator (`charts/generators/gitops-repo/v0`) materializes repository structure, per-cluster editable defaults, controller handoff notes, bootstrap, and explicitly pinned links to `platform-apps`. It is opt-in and generates files only; it does not apply them.

## What can I build with it?

- A passive application catalog delivered natively by Argo CD or Flux (`platform-apps`)
- Standalone capability and instance charts: access, applications, autoscaling, backup, databases, delivery, networking, object-storage, observability, secrets, security, storage, tenants; Kafka, PostgreSQL, and RabbitMQ instances; telemetry agents; cloudflared; rabbitmq-operator; gateway-crds
- A generated GitOps repository scaffold with editable cluster defaults and pinned `platform-apps` bundle links (`gitops-repo`)

See the [catalog inventory](docs/catalog.md) for the current package list and ownership, and [reference](docs/reference/) for compatibility, delivery, and verification matrices.

## Who is it for?

- **Platform engineer / administrator:** select and operate capability, instance, and delivery charts; manage Helm, Argo CD, or Flux releases.
- **Application developer:** deploy workloads through the `applications` capability or a standalone chart, using the portable application contract.
- **Repository developer:** work with chart sources, locks, schema, and CI checks.

## How it works

Each chart is an independent Helm release. Dependencies are pinned in `Chart.yaml`/`Chart.lock`; local helpers are `file://` dependencies; external Helm/OCI sources are pinned by exact version or digest.

`platform-apps` is a composition, not a wrapper: it renders native Argo CD `Application` or Flux `HelmRelease`/`Source` objects from your values. It has no `dependsOn`, no automated sync/prune, and no live deployment logic. Controllers, CRDs, and stateful instances run in separate release lifecycles. Keep operators and stateful instances in separate releases; test recovery, upgrades, and deletion safety.

## Supported environments

| Environment | Supported? | Notes |
|---|---|---|
| Offline render-only preview (`helm template`, no cluster) | Yes | Renders manifests locally; writes nothing to a cluster |
| Existing approved cluster | Yes | Bring your own CNI/DNS/RBAC; confirm context, versions, and RBAC first |
| Disposable test cluster | Yes | For smoke tests and render verification |
| First HTTP application example | Yes, render-only | Deployment and internal ClusterIP Service; placeholder image, no runtime or live HTTP evidence |

The repository templates use synthetic `.invalid` endpoints and format-only pins. Examples are **not deployable** and do not prove artifact identity. A render-only check must not imply live success.

## Choose your starting point

| Goal | Start here |
|---|---|
| Preview offline, no cluster | Render a chart with `helm template` (see Quickstart) |
| Deploy your first application | [Deploy your first application](#deploy-your-first-application) |
| Add platform services | [Add platform services](#add-platform-services) |
| Use an existing cluster | Confirm context, versions, RBAC; install a namespace smoke workload |
| Choose Helm vs Argo CD vs Flux | [Deployment options](#deployment-options) |
| Generate a GitOps repo scaffold | [gitops-repo README](charts/generators/gitops-repo/v0/README.md) |

## Quickstart

Render the public first HTTP application example offline (no cluster):

```sh
helm template first-http charts/capabilities/applications/v0 \
  --namespace examples \
  --values examples/01-first-application/values.yaml
```

Requires Helm. This renders and schema-validates Kubernetes manifests locally and writes nothing to a cluster. The image is a placeholder; this is not evidence of image availability, workload readiness, Service routing, or a live HTTP response. See the [example notes](examples/01-first-application/README.md).

**Live HTTP runtime verification:** not performed. The example is render-only; a live deployment requires replacing its placeholder image and confirming the real app's probe contract, then separately authorizing and verifying a target cluster deployment.

## Deploy your first application

The [first-application guide](docs/getting-started/first-application.md) walks through an offline render and explains what must be verified before a separate live deployment.

See the [first HTTP example](examples/01-first-application/README.md), [application chart contract](charts/capabilities/applications/v0/README.md), [user scenarios](specs/03-user-scenarios.md) (US-004 install one component, US-060 native Helm), and the [catalog](docs/catalog.md). The example verifies rendering only, not a runtime.

## Add platform services

Platform services (Authentik/SSO, Sealed Secrets, OpenBao, Tailscale, cloudflared, PostgreSQL, Kafka, RabbitMQ, Valkey, observability) are opt-in recipes or standalone charts. Stage prerequisites and controllers before dependent stateful instances, and keep operator, CRD, and stateful lifecycles separate.

See:
- [Security foundation](docs/security.md)
- [Shared identity: Authentik → Argo CD](docs/authentication.md)
- [Sealed Secrets](docs/sealed-secrets.md)
- [Optional OpenBao backend](docs/openbao.md)
- [VPN and tunnels](docs/connectivity.md)
- [Lifecycle and safety](docs/lifecycle.md)
- [Stateful provider selection](docs/operator-selection.md)

## Deployment options

- **Native Helm (standalone):** install any chart directly with its own values. Simplest starting point; **no GitOps required**.
- **Argo CD:** `platform-apps` renders child `Application` resources; you provide an existing Argo CD controller and destination.
- **Flux:** `platform-apps` renders `GitRepository`/`HelmRepository`/`OCIRepository`, `Kustomization`, and `HelmRelease` resources; you provide an existing Flux controller.
- **GitOps repository scaffold:** `gitops-repo` materializes editable per-cluster defaults and pinned `platform-apps` links; you apply the output yourself.

**Do I need GitOps?** No. Standalone Helm is fully supported. `platform-apps` and `gitops-repo` are opt-in.

**Can I use an existing cluster?** Yes. Confirm the target context, versions, and RBAC, then install a namespace-scoped smoke workload.

## Components and capabilities

Charts are grouped by role under `charts/<domain>/<package>/vN`. See the [catalog inventory](docs/catalog.md) for the current package list, versions, and ownership. `charts/libraries/helpers/v0` is a shared local library (not installable). `crds/gateway-crds/v1` provides pinned Gateway API/Envoy CRDs.

## Configuration and portability

Shared global defaults live in `charts/generators/gitops-repo/v0/values.yaml` (schema entry `definitions.globalContract`), projected by `scripts/sync-common.py` into `platform-apps` and standalone consumers that opt in. There is no repository-wide workload release profile; each release receives only its own values and applicable `global` settings.

The [application contract](specs/04-application-contract.md) is an opt-in, schema-validated portable values contract without a new CRD, controller, or CLI. See the [configuration reference](docs/settings.md) and [portability](specs/07-portability-and-compatibility.md).

## Security and production readiness

This catalog supplies policy templates and security-context defaults; it does not configure the host OS, kubelet, cloud IAM, etcd encryption, or node firewalls. Production readiness requires live cluster verification, tested backup/restore, and separate controller/CRD/stateful lifecycles.

See [security foundation](docs/security.md), [lifecycle and safety](docs/lifecycle.md), [release and security updates](docs/release-and-security-updates.md), and [production requirements](specs/02-production-platform-requirements.md).

## Documentation

[Documentation index](docs/README.md) — navigation by role (beginner, application developer, platform administrator, operator, repository developer) plus an "I want to…" scenario map. The index links to user-facing guides under `docs/`, chart-specific reference under `charts/<domain>/<package>/vN`, specifications under `specs/`, and architecture decisions under `docs/adr/`.

## Development and contributing

- `make validate`: unit, chart metadata/discovery, canonical/scoped common values, and Gateway API source checks
- `make build`: build locked dependencies and lint discovered chart roots
- `make render`: offline rendering for the configured Kubernetes matrix
- Update chart SemVer, local parent pins, README, schema, and tests together
- Pin dependency versions; regenerate real `Chart.lock` files using Helm and commit them

See [development and contributing](#development-and-contributing) and [release and security updates](docs/release-and-security-updates.md).

## License

Apache-2.0 — see [LICENSE](LICENSE).
