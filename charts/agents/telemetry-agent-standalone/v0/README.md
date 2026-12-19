# telemetry-agent-standalone v0

The standalone variant packages two aliases of the official OpenTelemetry
Collector Helm chart: a Linux node DaemonSet (`nodeAgent`) and a single-replica
internal gateway Deployment (`gateway`). It does not install or manage the
OpenTelemetry Operator. Both aliases pin upstream chart `0.184.3`; its official
chart index identifies Collector Contrib `0.166.0` as the application version.
`Chart.lock` is generated with Helm and must be refreshed with
`helm dependency update` after changing either dependency.

The chart defaults keep the node DaemonSet's Linux selector and `Exists`
toleration, while `gateway.nodeSelector` and `gateway.tolerations` default to
empty values. Only `global.clusterName` and `global.environment` are copied into
this standalone chart's defaults/schema; extra legacy global input remains
accepted but unused values are not defaulted here.

Both components are disabled by default. Enable them together after supplying
the backend endpoint and creating its referenced Secret in the release
namespace:

```yaml
features:
  agent:
    enabled: true
  gateway:
    enabled: true
```

Example values files use `.invalid` endpoint placeholders and contain no
credentials:

- `examples/clickstack-values.yaml`
- `examples/victoria-values.yaml`
- `examples/grafana-values.yaml`

## Data flow

- The taint-tolerant Linux DaemonSet tails container logs, gathers host and
  kubelet metrics, enriches records with Kubernetes metadata, and forwards
  logs/metrics to the gateway over in-cluster OTLP/gRPC.
- The ClusterIP-only gateway Deployment has one replica and accepts OTLP/gRPC
  on 4317 and OTLP/HTTP on 4318 for traces, metrics, and logs.
- Prometheus scraping is opt-in. A Pod or Service must have either the
  `prometheus.io/scrape: "true"` annotation or label. Optional
  `prometheus.io/path`, `prometheus.io/port`, and `prometheus.io/scheme`
  annotations customize the target. No pod or service is scraped by default.
- The node collector adds `global.clusterName` and `global.environment`; the
  gateway upserts both through `resource/platform`. Add custom resource
  attributes under `gateway.alternateConfig.processors.resource/custom.attributes`
  using native Collector resource-processor entries.
- Span metrics exclude `span.name` and `collector.instance.id` and enforce an
  aggregation cardinality limit of 1,000. Log-count metrics use only the
  finite `severity_number` log dimension and only `k8s.cluster.name` plus
  `deployment.environment.name` resource keys. Original traces and logs go
  through separate export pipelines; derivation does not replace the original
  signals. Custom resource attributes remain on original signals but are
  intentionally excluded from derived log counts to keep their dimensions
  bounded.
- The default exporter is ClickStack (`gateway.alternateConfig.exporters.otlp`)
  with all three signal pipelines using that exporter. To select Victoria or
  Grafana, configure the corresponding `otlphttp/<backend>` exporter with a
  base endpoint and per-signal endpoints, then change the exporters on the
  `traces`, `metrics`, `metrics/log-count`, and `logs` pipelines. The complete
  synthetic overrides are in `examples/victoria-values.yaml` and
  `examples/grafana-values.yaml`. Set each endpoint to the exact URL required
  by the target backend; the example paths are placeholders.
- TLS verification is enabled for backend exporters by default. If a trusted
  in-cluster ClickStack endpoint intentionally uses plaintext, explicitly set
  `gateway.alternateConfig.exporters.otlp.tls.insecure: true`; do not use that
  setting for an untrusted network.

## Secrets and network

`gateway.extraEnvs` maps `TELEMETRY_EXPORTER_AUTHORIZATION` to a Kubernetes
`secretKeyRef`; the chart does not create Secrets and values must not contain
credential strings. For ClickStack, the referenced value is the API key. For
Victoria/Grafana, it is the complete `Authorization` header value expected by
that endpoint (for example, a bearer or basic authorization value). No secret
value is rendered into the Collector configuration. The chart examples use
synthetic Secret names and contain no credential values.

The agent-to-gateway gRPC hop is plaintext and stays on the cluster network.
Apply network policy appropriate to the cluster; use a TLS-enabled internal
endpoint if that network is not trusted. The gateway Service is `ClusterIP`;
the chart creates no Ingress, `NodePort`, or `LoadBalancer`.

## Host access and lifecycle

The upstream presets mount `/var/log/pods`, `/var/lib/docker/containers`,
`/proc`, and `/sys` read-only. Hardened host-metrics mode mounts only host
`/proc` and `/sys`, not the complete host root. The log checkpoint preset also
mounts `/var/lib/otelcol` read-write as a node-local `hostPath`; checkpoints
persist across Pod restarts and may remain on nodes after uninstall. The chart
never prunes this data. The agent runs as UID 0 to read host logs and write its
checkpoint, but is not privileged, drops all capabilities, uses the runtime
seccomp profile, and does not use host networking or the host PID namespace.
Log collection starts at the end of existing files on first startup.

The gateway is intentionally a single replica, not an HA service. Its sending
queues are in memory; a gateway restart can lose data still queued there.
Persistent node log checkpoints and the gateway Deployment have separate
lifecycle/retention behavior. Plan backend retention and any deliberate
checkpoint cleanup independently.

## Platform defaults adapter

When this chart is explicitly selected in `platform-apps` with
`platformDefaults: telemetry-agent-standalone`, the adapter projects cluster
and environment enrichment and maps the canonical scheduling selector and
tolerations to the gateway Deployment only. The node DaemonSet keeps its
Linux/`Exists` defaults unless the application's own values override them.
Ordinary standalone Helm releases do not receive the platform contract
automatically; configure `gateway.nodeSelector` and `gateway.tolerations`
directly when required.

## Upstream references

- [Official chart repository and release](https://github.com/open-telemetry/opentelemetry-helm-charts)
- [Pinned chart `0.184.3` source](https://github.com/open-telemetry/opentelemetry-helm-charts/tree/opentelemetry-collector-0.184.3/charts/opentelemetry-collector)
- [Collector Contrib `0.166.0` components](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.166.0)
- [OTLP/HTTP exporter configuration](https://github.com/open-telemetry/opentelemetry-collector/tree/v0.166.0/exporter/otlphttpexporter)
- [Collector Contrib security advisories](https://github.com/open-telemetry/opentelemetry-collector-contrib/security/advisories)
