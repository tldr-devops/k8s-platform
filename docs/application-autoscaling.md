# Composing an application with autoscaling

The applications and autoscaling charts are separate capabilities. Render the application first, then use its rendered Deployment name as the KEDA `scaleTargetRef.name` in the autoscaling chart. The application chart scopes Deployment names by release and application key; do not guess the name from either input. Both releases must target the same namespace.

Example application values (the complete Pod template is application-owned):

```yaml
deployments:
  worker:
    spec:
      replicas: 2
      selector: {matchLabels: {app: worker}}
      template:
        metadata: {labels: {app: worker}}
        spec:
          containers:
            - name: worker
              image: example.invalid/worker:replace-me
              resources:
                requests: {cpu: 100m, memory: 128Mi}
```

Render the applications chart with a chosen release and namespace, then inspect the Deployment's `metadata.name`. Configure the autoscaling chart with that exact value, for example:

```yaml
enabled: true
scaledObjects:
  worker:
    namespace: workloads
    spec:
      scaleTargetRef:
        name: app-worker-release-worker-<rendered-identity-suffix>
      minReplicaCount: 2
      maxReplicaCount: 8
      triggers:
        - type: prometheus
          metadata:
            serverAddress: http://prometheus.monitoring.svc:9090
            metricName: worker_queue_depth
            threshold: "10"
            query: sum(worker_queue_depth)
```

Replace the illustrative target with the actual rendered name; the suffix is generated from the application release/name identity. The example trigger is a configuration shape, not evidence that Prometheus, KEDA, metrics, or scaling is installed or working. Install the upstream KEDA operator separately using the repository's existing platform-apps catalog pin; the autoscaling chart only renders the `ScaledObject` resource.

## Replica ownership and limits

Without an autoscaler, the application owner controls `spec.replicas` (or the workload's own default); choose a fixed replica count appropriate to that workload. When KEDA manages a Deployment, treat its scale subresource as the sole replica-count authority. Do not have a GitOps reconciler continuously force a competing `spec.replicas` value: it can fight autoscaling and cause replica oscillation. The initial replica value in application values is not an autoscaling bound; `minReplicaCount` and `maxReplicaCount` in the ScaledObject define those bounds.

Do not attach multiple ScaledObjects, an HPA, or a VPA with `controlledValues: RequestsAndLimits` to the same workload without a reviewed compatible ownership design. This chart performs no cross-release target existence check and does not detect HPA/ScaledObject conflicts. The autoscaling chart supports opt-in KEDA ScaledObjects and VPA resources; it does not template HPAs or choose a metrics backend. VPA-only recommendation/update policy does not supply horizontal scaling. Disabling/removing an autoscaling release removes its rendered custom resource on the next reconciliation; this guide does not promise a particular operator/cluster replica-reset outcome. Inspect the resulting Deployment and controller state before relying on manual replica ownership again.

Offline rendering verifies only manifest shape and target-name composition. It does not establish CRD/operator availability, metrics delivery, trigger validity, scheduling, scaling behavior, or runtime readiness.
