# applications

Reusable chart that renders Jobs, CronJobs and StatefulSets from the `jobs`, `statefulsets` and `cronJobs` values maps. It has no chart dependencies and no `Chart.lock`; install independent releases (optionally aliased) for separate application namespaces or lifecycles.

See `values.yaml` and `values.schema.json` for the configuration contract.

When `global.platform.security.userNamespaces.enabled` is true on Kubernetes
>=1.36, every Job, CronJob and StatefulSet PodSpec gets `hostUsers: false`;
conflicting `hostUsers: true` values fail rendering. The chart fails closed on
older Kubernetes versions and does not silently omit the field. This values
contract is opt-in; the shared default remains disabled for compatibility.

## Opt-in Deployments and internal Services

`deployments` is an additive contract; omitting it (or setting it to `{}`)
does not change existing Job, CronJob, or StatefulSet output. Each map key is
the Deployment and optional Service identity. Resource names use a readable,
DNS-label-safe `app-`-prefixed release/key slug plus a 12-hex SHA-256 suffix derived from the
structured release/key pair, avoiding ambiguous concatenation collisions while
remaining within Kubernetes' 63-character limit. These generated names apply
only to the new Deployment/Service resources; existing workload naming remains
unchanged. Supply a
Kubernetes Deployment `spec` and optional resource labels/annotations:

```yaml
deployments:
  web:
    spec:
      replicas: 2
      selector:
        matchLabels:
          app: web
      template:
        metadata:
          labels:
            app: web
        spec:
          containers:
            - name: web
              image: registry.example.invalid/web:1.0.0
    service:
      enabled: true
      ports:
        - name: http
          port: 80
          targetPort: 8080
```

The chart injects and validates stable `app.kubernetes.io/name` and
`app.kubernetes.io/instance` labels in the Deployment selector and Pod
template; custom selector labels must also match. Including the Helm release
name in resource names and selectors keeps same-key applications in distinct
releases isolated. A Service is rendered only when explicitly enabled and is
always `ClusterIP`; it uses both stable selectors and requires explicit port mappings.
No Ingress, Gateway, LoadBalancer, external exposure, app-name generation, or
automatic container configuration is provided by this increment. Deployment
`spec` remains Kubernetes-native and must include a valid selector/template;
advanced workload features and application-level field normalization are out
of scope. This remains render-only evidence, not a runtime or cluster guarantee.

Because `spec` is passed through as Kubernetes-native Deployment data, each
entry may use normal `env` values, `configMapKeyRef`, `secretKeyRef`, readiness
probes, and volume declarations. These are references/configuration supplied by
the operator; the chart does not create ConfigMaps, Secrets, or PVCs. A PVC
listed under a Deployment volume must already exist in that workload namespace.
Updating a referenced object or changing a pod template may trigger application-
removes the rendered Deployment and Service only. Existing referenced data is
not managed or deleted by this chart. No managed-PVC lifecycle, retention,
backup, or cleanup policy is introduced; provision and retire persistent data
separately under the storage owner's policy. These statements describe rendered
manifests, not successful reference resolution or readiness at runtime.

When `global.platform.scheduling.runtimeClassName` is set, the chart also
requires a non-empty `global.platform.scheduling.nodeSelector` and merges both
settings into every PodSpec. For gVisor, use a separate sandbox-only release
with `runtimeClassName: runsc` and
`platform.example.org/runtime: gvisor` selecting nodes that actually have the
approved RuntimeClass. The exact selector is required for `runsc`;
[`examples/gvisor-sandbox.yaml`](examples/gvisor-sandbox.yaml)
is render-only: its image and node label are placeholders. The chart does not
install the RuntimeClass, configure runtime nodes, or fall back to another
runtime when the class or matching nodes are absent.
