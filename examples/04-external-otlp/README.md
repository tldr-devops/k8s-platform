# Application to external OTLP receiver

**Type:** `render-only` — synthetic, offline chart example; not a runnable-local
demo or a production configuration.

This example configures an application using the existing
`applications.deployments` contract and standard OpenTelemetry SDK environment
variables to send OTLP/HTTP protobuf to an external receiver. Replace the
placeholder image and endpoint with operator-approved values. The `otlp-auth`
Secret must already exist in the workload namespace and contain a correctly
formatted `headers` value for the chosen receiver; no credential is included or
created here. TLS trust, egress policy, receiver compatibility, SDK
instrumentation, signal enablement, and successful export must be configured and
verified for the actual environment.

The application chart does not depend on, install, or require a telemetry agent
or particular backend. A generated binding or collector configuration is
optional; the application can instead use its own SDK configuration. OTLP is
the protocol contract, not a backend identity guarantee.

## Render offline

```sh
helm template otlp-example charts/capabilities/applications/v0 \
  --namespace examples \
  --values examples/04-external-otlp/values.yaml
```

The schema-validated render should contain one Deployment with the endpoint,
protocol, and Secret reference intact. It does not create that Secret, contact
the external endpoint, run the placeholder container, or prove delivery.
