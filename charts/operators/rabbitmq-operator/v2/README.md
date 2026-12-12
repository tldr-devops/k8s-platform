# RabbitMQ operator packaging

This chart packages the official [RabbitMQ Cluster Operator](https://github.com/rabbitmq/cluster-operator)
release `v2.23.3`. Install **cert-manager first**. The platform installs this in
**rabbitmq-system**; all namespace references follow the Helm release namespace.
Cluster-scoped upstream resource names are fixed, so install one copy per cluster.

The upstream manifest is retained as structured JSON, with its original version
and SHA256 recorded in `upstream.yaml`. The only rendering modifications are:

- omit upstream Namespace creation (the deployment adapter creates it);
- substitute the release namespace in namespace, RBAC, webhook and certificate references;
- retain the CRD on Helm uninstall / require confirmation in Argo CD;
- allow operator container resource requests/limits to be configured.

Upstream manifests are MPL-2.0; the license is in `LICENSE.upstream.txt`. We do
not substitute Bitnami images or charts.

## Upgrade

Renovate opens a PR changing `upstream.yaml`. Run:

```sh
python3 charts/operators/rabbitmq-operator/v2/scripts/update-upstream.py
python3 charts/operators/rabbitmq-operator/v2/scripts/update-upstream.py --check --verify-download
```

Review the generated CRD/RBAC changes, test existing RabbitmqCluster objects,
then bump this chart's `version`. CI must reject a changed upstream version
without regenerated manifests; silently updating only the image is unsupported.

Helm upgrades manage the CRD through a template so schema updates are explicit
in the rendered diff. Removing a CRD or changing storage versions still requires
an operator-specific migration; rollback of a chart is not a schema rollback.
