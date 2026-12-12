# secrets

Independent opt-in features: Sealed Secrets, External Secrets Operator (ESO), and OpenBao. OpenBao uses the official upstream Helm chart and can be used as an ESO Vault-compatible backend. None is required by the others. Enable `features.openbao.enabled` only after supplying TLS, persistent storage and an initialization/unseal plan; see [OpenBao setup](../../../../docs/openbao.md). No backend credentials or unseal keys belong in values.

The OpenBao backend mounts TLS material from a Secret: `openbao.server.volumes` adds a volume backed by the `openbao-tls` Secret and `openbao.server.volumeMounts` mounts it read-only at `/openbao/tls`, matching the `tls_cert_file`/`tls_key_file` paths in the server config. Both keys use array (list) form, which the pinned OpenBao Helm chart 0.30.0 renders via `toYaml`; the `openbao-tls` Secret is supplied out-of-band and is not created by this chart.

Choose one writer per target Secret; do not let ESO and Sealed Secrets manage the same Secret. Install Sealed Secrets first in a trusted namespace and wait for the CRD. `sealedSecretResources` accepts only encryptedData, explicit namespace and optional Secret type, with strict name+namespace scope. See [Sealed Secrets](../../../../docs/sealed-secrets.md).
