# Optional OpenBao backend

The existing disabled-by-default `platform-apps.catalog.openbao` recipe pins the official Helm chart `openbao` 0.30.0 (OpenBao 2.7.0). The secrets capability no longer bundles this controller; select the recipe through a `platform-apps` release only when needed. The recipe is disabled in defaults. Harbor and the other secret providers are independent.

Pass this overlay to the `platform-apps` chart:

```yaml
catalog:
  openbao:
    enabled: true
```

Overrides under `catalog.openbao.values` use the upstream chart's values. ESO remains an independent disabled recipe; do not enable it unless needed. The existing OpenBao recipe preserves the three-replica Raft configuration, TLS mount references, disabled injector/UI/ingress, and retained PVC behavior.

## Prerequisites and lifecycle

- Default recipe: three Raft servers, persistent data, retained PVCs, TLS, no dev mode, no injector or public ingress. Plan at least three eligible nodes with stable storage. Apply provider-specific node placement and storage configuration via upstream values.
- **Before enabling the recipe**, provision a TLS Secret named `openbao-tls` in the target OpenBao namespace, with `tls.crt` and `tls.key`. Certificate SANs must cover the actual release-derived service and pod DNS names; use a trusted CA. Override the upstream volumes/mounts and listener configuration together if necessary. Configure CA trust for clients and operational CLI commands; do not disable TLS verification. The catalog contains only a Secret reference, not the certificate or key.
- Provision the TLS Secret independently, before the GitOps controllers phase. Do not make it depend on a later resources phase or on OpenBao itself. Use pre-provisioned PKI, an independently deployed cert-manager resource, or independently managed Sealed Secrets. The bootstrap must not require OpenBao to unseal itself.
- Initialize one server, join the remaining Raft peers with trusted TLS, and unseal all replicas, or configure an independent supported auto-unseal backend. Follow the upstream HA/TLS guide, including CA trust, peer names, and retry_join where desired. Never commit root tokens, recovery keys or unseal keys. The recipe does not automate these operations. A sealed cluster may block GitOps readiness until initialized and unsealed.
- Use a dedicated OpenBao policy and Kubernetes auth role for ESO. Configure `secretStores` / `clusterSecretStores` using ESO's `vault` provider, actual HTTPS URL, CA and service-account references. Restrict access by namespace and role. Never use a root token for ESO. Test a sample ExternalSecret before enabling consumers.
- Configure encrypted off-cluster Raft snapshots, restore rehearsals, key custody, and monitored quorum health. Retained volumes are not backups. Verify upgrades against upstream release notes (0.30.0 changes standalone storage to PebbleDB; do not treat re-enabling this catalog as an automatic migration of previous state).
- Keep OpenBao disabled in a single-node or otherwise unsuitable profile unless explicitly configuring and accepting a different topology. Existing deployments must not be replaced without a migration and recovery plan.
- This chart change is preparation only. Removing the prior subchart from an existing `secrets` release is not an ownership transfer: do not upgrade a live release until a reviewed migration has staged the separate catalog release, preserved and verified Raft recovery, and prevented Helm from pruning existing controller/stateful resources. No automatic state migration is provided.

References:
- https://github.com/openbao/openbao-helm/releases/tag/openbao-0.30.0
- https://github.com/openbao/openbao-helm
- https://openbao.org/docs/platform/k8s/helm/run/
- https://openbao.org/docs/platform/k8s/helm/examples/ha-tls/
- https://external-secrets.io/latest/provider/hashicorp-vault/

The upstream chart is selected through the `platform-apps` recipe and can be managed by Argo CD or Flux. Keep OpenBao's controller lifecycle separate from the `secrets` chart's store and secret-resource templates. This repository has no Crossplane composition. Rendering and runtime qualification require the upstream chart and a cluster.
