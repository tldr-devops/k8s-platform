# telemetry-agent

Standalone OpenTelemetry Operator custom-resource chart for the node agent and
cluster collector. Install the OpenTelemetry Operator separately and verify its
`OpenTelemetryCollector` CRD before enabling either collector; this chart does
not install the operator or the ClickStack backend.

See `values.yaml` and `values.schema.json` for the configuration contract. This chart has no chart dependencies.

The chart-owned synthetic collector example is [`examples/collector.yaml`](examples/collector.yaml); replace all endpoints and resource settings for a consumer environment.
