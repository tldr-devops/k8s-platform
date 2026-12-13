# secrets

The `secrets` capability contains templates for strict-scope `SealedSecret`, ESO `SecretStore`, `ClusterSecretStore` and `ExternalSecret` resources; it does not install their controllers. Sealed Secrets, External Secrets Operator and OpenBao are separate, disabled-by-default sources in the existing `platform-apps` catalog (`catalog.sealedSecrets`, `catalog.externalSecrets` and `catalog.openbao`). Their existing chart pins and values are retained there. Enable each controller and wait for its CRDs before applying the corresponding custom resources. OpenBao's existing HA/TLS configuration is preserved in the catalog recipe; see [OpenBao setup](../../../../docs/openbao.md). No backend credentials, sealing keys or unseal keys belong in values.

The OpenBao catalog recipe preserves the TLS mount from a Secret: `server.volumes` references `openbao-tls` and `server.volumeMounts` mounts it read-only at `/openbao/tls`, matching the `tls_cert_file`/`tls_key_file` paths in the server config. The `openbao-tls` Secret is supplied out-of-band and is not created by this chart.

This package change is preparation, not a live ownership migration. Do not upgrade an existing `secrets` release until a reviewed migration stages the separate ESO/OpenBao releases, protects OpenBao Raft recovery/state, and prevents Helm from pruning existing controller resources. No automatic transfer or state migration is provided.

Choose one writer per target Secret; do not let ESO and Sealed Secrets manage the same Secret. Install Sealed Secrets first in a trusted namespace and wait for its CRD. `sealedSecretResources` accepts only encryptedData, explicit namespace and optional Secret type, with strict name+namespace scope. See [Sealed Secrets](../../../../docs/sealed-secrets.md).
