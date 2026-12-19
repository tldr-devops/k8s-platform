# Scheduled Job

**Type:** `render-only` — offline chart rendering only; not a runnable-local
demo or a production configuration.

This example uses the existing `applications.cronJobs` values interface to
render one `batch/v1` CronJob. Its schedule is illustrative and the image is a
placeholder (`example.invalid`); adapt both before deployment. No cluster,
image pull, execution, or schedule timing is demonstrated.

## Render offline

From the repository root:

```sh
helm template scheduled-report charts/capabilities/applications/v0 \
  --namespace examples \
  --values examples/05-scheduled-job/values.yaml
```

The render should contain one CronJob named `daily-report` in namespace
`examples`, with the configured schedule and Job pod settings. This validates
the chart schema and rendered manifest only; it does not prove API-server
acceptance, controller scheduling, image availability, or successful execution.

## Navigation

- [All public examples](../README.md)
- [Application chart contract](../../charts/capabilities/applications/v0/README.md)
