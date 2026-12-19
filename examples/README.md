# Public examples

These examples are offline-first and use synthetic inputs. They demonstrate
chart contracts; they are not evidence of a live deployment or production
readiness. Do not copy placeholder image references into a deployment.

| Example | Type | Evidence and limits |
|---|---|---|
| [01-first-application](01-first-application/) | `render-only` | A Kubernetes-native Deployment with HTTP probes and an internal ClusterIP Service. A cross-chart offline test checks an explicitly enrolled tenant namespace, workload namespace, selectors, and no public-route resources; it does not install charts or prove isolation/routing/runtime. Placeholder image; no container execution or live HTTP/cluster evidence. |
| [02-portable-application](02-portable-application/) | `render-only` | Same Deployment base bound to an in-cluster managed PostgreSQL Service or external endpoint, with environment-specific existing Secret/PVC references. Offline rendering only; no database/operator/Secret creation, connectivity, TLS, or lifecycle evidence. |
| [03-background-worker](03-background-worker/) | `render-only` | A one-shot Kubernetes Job rendered by the supported `applications` chart contract. Offline Helm rendering validates the chart values schema and generated resource; it does not run the container or verify cluster behavior. |
| [04-external-otlp](04-external-otlp/) | `render-only` | Backend-neutral application OTLP/HTTP environment configuration with an existing Secret reference. Does not require a collector, create credentials, or prove export/runtime connectivity. |
| [05-scheduled-job](05-scheduled-job/) | `render-only` | Existing applications CronJob contract with deterministic schedule and Job pod settings. Offline rendering only; it does not run or schedule the workload. |

For application developers, see the [first application guide](../docs/getting-started/first-application.md) and [application chart reference](../charts/capabilities/applications/v0/README.md). For role/scenario navigation, see the [documentation index](../docs/README.md).
