# Portable application configuration

**Type:** `render-only` — offline chart rendering; no workload is run.

The base file defines one unchanged application workload. Environment overlays
bind its PostgreSQL connection settings to either a platform-managed,
in-cluster PostgreSQL Service or an external endpoint. Both use a reference to
an already-existing Secret key for the password; neither the chart nor example
creates database resources or credentials. Secret and PersistentVolumeClaim
names are references only: they do not prove existence, readability, binding,
provisioning, or data portability. Each target environment must provide these
resources through its approved database, secret, and storage mechanisms.

This is a binding illustration, not a standardized service-binding API. It
reuses the applications chart's Kubernetes-native Deployment `spec` contract:
the app consumes `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, and
`DATABASE_PASSWORD`, with the password sourced via `secretKeyRef`. The managed
example assumes the separately installed PostgreSQL instance exposes the
shown read/write Service; the external DNS name is a reserved placeholder.
TLS mode/trust, credential rotation, owner, readiness, lifecycle, compatibility,
and endpoint discovery are not modeled or verified here. Choose these according
to the database and application contracts before deployment.

The chart accepts multiple named Deployment entries; the targeted offline
contract test also renders two workloads with simple `env` values,
`configMapKeyRef`, `secretKeyRef`, HTTP readiness-probe declarations, and
distinct references to existing PVCs. This checks only manifest shape. It does
not resolve ConfigMaps/Secrets/PVCs, load secret values, mount storage, run
probes, or verify updates/rollouts. PVC ownership and deletion are deliberately
outside this example: no PVC is created or deleted by the chart, and environment
owners must plan data cleanup independently of application release removal.

Render the same base with either environment overlay from the repository root:

```sh
helm template portable-web charts/capabilities/applications/v0 \
  --values examples/02-portable-application/base-values.yaml \
  --values examples/02-portable-application/environment-a.yaml
helm template portable-web charts/capabilities/applications/v0 \
  --values examples/02-portable-application/base-values.yaml \
  --values examples/02-portable-application/environment-b.yaml
```

The render proves only that Helm accepts the values and emits the referenced
names. It does not check resource existence, Secret contents, PVC binding,
database connectivity or TLS, image availability, scheduling, or application
readiness. It does not install an operator or database, verify prerequisites,
or test reads/writes, restart/config update, persistence, backup, or restore.
These are runtime and environment-specific checks, intentionally outside this
offline example.
