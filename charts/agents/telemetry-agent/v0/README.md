# telemetry-agent Operator variant v0

This chart keeps the existing OpenTelemetry Operator custom-resource variant.
Install the OpenTelemetry Operator separately and verify its
`OpenTelemetryCollector` CRD before enabling collectors; this chart does not
install the Operator or a telemetry backend. The separate
`telemetry-agent-standalone` chart packages two aliases of the official native
Collector Helm chart and does not require the Operator.

See `values.yaml` and `values.schema.json` for configuration. The chart-owned
synthetic Collector example is [`examples/collector.yaml`](examples/collector.yaml);
its `.invalid` endpoints are placeholders, not consumer endpoints.

## Platform defaults and scheduling

The chart's standalone defaults include only the shared global keys consumed by
its templates: `clusterName`, `environment`, and the three exporter endpoint or
Secret-reference fields under `global.platform.telemetry`. Legacy additional
global input remains accepted, but no bulk common contract is copied into this
chart's defaults or schema.

When explicitly selected as a `platform-apps` component with
`platformDefaults: telemetry-agent`, the adapter projects cluster/environment
enrichment and the supported telemetry endpoint/Secret references. Shared
`platform.scheduling.nodeSelector` and `tolerations` are projected only into
the cluster collector Deployment. The node DaemonSet retains its existing
`kubernetes.io/os: linux` selector and `Exists` toleration defaults; explicit
`agent` settings remain higher priority.

For standalone Helm use, set `cluster.nodeSelector` and `cluster.tolerations`
directly if placement of the cluster collector must differ. The shared
`global.platform.scheduling` object is not automatically applied outside the
explicit platform-apps adapter.

## Data flow

- The taint-tolerant Linux node DaemonSet tails container logs and collects
  kubelet and host metrics. Host `/var/log/pods`, `/proc`, and `/sys` mounts are
  read-only. Checkpoint storage at `/var/lib/platform-otel` is a node-local
  writeable `hostPath` and is not removed by the chart.
- The optional cluster collector is a single-replica Deployment. It receives
  OTLP/gRPC on 4317 and OTLP/HTTP on 4318 for all three signals, receives node
  data from the agent, enriches Kubernetes/resource attributes, and uses
  cluster-wide read-only RBAC for Kubernetes discovery.
- When both `agent.enabled` and `cluster.enabled` are true, the agent forwards
  all signals to the internal cluster Collector. If the cluster collector is
  disabled, the agent continues to export directly to the configured backend,
  preserving the prior agent-only path. Existing `exporter.endpoint`,
  `apiKeySecretName`, `apiKeySecretKey`, and CA secret settings remain supported.
- Prometheus scraping is opt-in. Pods and Services must have either the
  `prometheus.io/scrape: "true"` annotation or label. Optional
  `prometheus.io/path`, `prometheus.io/port`, and `prometheus.io/scheme`
  annotations customize targets. No target is scraped by default.
- Span metrics exclude `span.name` and `collector.instance.id` and enforce an
  aggregation cardinality limit of 1,000. Log-count metrics use only the
  finite `severity_number` log dimension and keep only cluster/environment
  resource keys. Original spans and logs are separately exported; derived
  metrics do not replace them. Custom attributes remain on original signals but
  are intentionally excluded from derived log counts to keep their dimensions
  bounded.

## Exporter and secrets

`exporter.backend` selects `clickstack` (default), `victoria`, or `grafana`.
`exporter.endpoint` is the ClickStack gRPC endpoint or the base OTLP/HTTP URL
for Victoria/Grafana. `exporter.signalEndpoints.{traces,metrics,logs}` can
override per-signal OTLP/HTTP endpoints. Example values:

```yaml
exporter:
  backend: clickstack
  endpoint: clickstack.example.invalid:4317
  authSecretRef:
    name: clickstack-auth
    key: api-key
  # For victoria or grafana, configure the base URL and per-signal endpoints.
  signalEndpoints:
    traces: ''
    metrics: ''
    logs: ''
```

The named Secret must already exist in the Collector namespace. ClickStack reads
the secret key as its API key. Victoria/Grafana read it as the full
`Authorization` header value. Credentials are only referenced using
`secretKeyRef`; values must never contain plaintext credentials. Legacy
`apiKeySecretName`/`apiKeySecretKey` settings are still accepted for ClickStack.

The node-to-cluster OTLP/gRPC hop is plaintext inside the cluster. Keep that
network trusted or provide an appropriate TLS/network-policy boundary. The
chart creates no Ingress, `NodePort`, or `LoadBalancer` for the collectors.

## Resource attributes

`global.clusterName`, `global.environment`, and top-level `resourceAttributes`
are upserted into all signal
pipelines. Custom attribute values must be strings. The single cluster
Deployment and its in-memory export queue are intentionally not HA; a restart
can lose data still queued there. Agent checkpoints survive node-agent Pod
restarts and may remain on nodes after uninstall. Neither chart prunes them.
