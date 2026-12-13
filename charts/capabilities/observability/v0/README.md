# observability

This chart owns only the ClickStack backend. ClickStack operators and the
OpenTelemetry Operator are separate, disabled-by-default `platform-apps` catalog
recipes with the existing exact pins. Stage ClickStack operators and verify their
CRDs before enabling the backend; stage cert-manager before the OpenTelemetry
Operator webhook, then verify its CRD before installing collector custom
resources from the standalone `telemetry-agent` chart. These independent releases
are not sequenced by this chart.

ClickStack secret overrides remain `null` by default so Helm coalescing preserves
the upstream secret-generation behavior. Test-only credentials are created only
by the disposable integration fixture; do not put real passwords in Helm values.

See `values.yaml` and `values.schema.json` for the configuration contract. Build
dependencies with `helm dependency build` after committing a Helm-generated lock;
see the root README for first-time packaging.
