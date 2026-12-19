# Background worker Job

**Type:** `render-only` — offline chart rendering only; not a runnable-local
demo or a production configuration.

This example uses the supported `applications.jobs` values contract to render
one `batch/v1` Job. The container image is a placeholder (`example.invalid`),
so this input must be adapted before any deployment. No cluster, image pull,
application execution, or runtime behavior is demonstrated.

## Render offline

From the repository root:

```sh
helm template background-worker charts/capabilities/applications/v0 \
  --namespace examples \
  --values examples/03-background-worker/values.yaml
```

Helm applies the chart's values schema during this render. The resulting
manifest should contain one Job named `background-worker` in namespace
`examples`, with the configured command and restart policy. This is source and
render evidence only; it is not evidence that the image exists, that a
cluster accepts the Job, or that the workload completes successfully.

## Navigation

- [All public examples](../README.md)
- [Application chart contract](../../charts/capabilities/applications/v0/README.md)
- [First application guide](../../docs/getting-started/first-application.md)
- [Application developer navigation](../../docs/README.md#application-developer)
