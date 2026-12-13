# Sealed Secrets

Install the official controller as its own release from the existing disabled-by-default `platform-apps.catalog.sealedSecrets` recipe (chart `sealed-secrets` 2.22.0); for the minimal profile, use [`profiles/minimal/platform-apps/sealed-secrets.yaml`](../profiles/minimal/platform-apps/sealed-secrets.yaml). Wait for the `sealedsecrets.bitnami.com` CRD and controller readiness before applying encrypted resources through the `secrets` capability chart. The default controller service name is `sealed-secrets`; use the actual installed namespace with kubeseal. Generate ciphertext outside this repository, using the target cluster certificate fetched over an authenticated Kubernetes connection. Strict scope binds ciphertext to both Secret name and namespace. Never copy another cluster's ciphertext without its matching key.

```sh
# Example for the target controller namespace; adjust locally.
kubeseal --controller-name sealed-secrets --controller-namespace secrets --fetch-cert > /tmp/sealing-public.pem
# input.json: a Secret manifest prepared outside Git, mode 0600; never commit it.
kubeseal --cert /tmp/sealing-public.pem --scope strict --format yaml < input.json > sealed.yaml
```

Either commit the resulting SealedSecret manifest to the consumer GitOps repository or copy only `spec.encryptedData` plus the exact original `metadata.name`, `metadata.namespace` and `spec.template.type` to the category's `sealedSecretResources` map. For example the shape is:

```yaml
secrets:
  enabled: true
  sealedSecretResources: {} # map: name -> {namespace, encryptedData, type}; populate with genuine ciphertext
```

The chart deliberately disallows namespace-wide and cluster-wide scope, arbitrary annotations, plaintext data and controller private key imports. Schema checks base64 syntax only, not cryptographic authenticity. Use the controller's status condition and check the generated Secret before starting consumers. Sealed Secrets encrypts at rest in Git, not inside Kubernetes: restrict RBAC, enable API-server encryption at rest, rotate underlying credentials and back up sealing private keys to a separate secured recovery location. Do not use the cluster's Git repository to store the private key, even encrypted by the same controller. Follow upstream recovery guidance and test restoration into a disposable cluster. Key renewal does not rotate previously sealed credentials automatically. Do not delete a SealedSecret without evaluating its generated Secret's owner references.

For Authentik, supply its existing configuration Secret (keys documented in `charts/capabilities/access/v0/README.md`); for Valkey, supply two independent Secrets (ACL user and Sentinel). ESO and Sealed Secrets must never manage the same Secret. For native Helm and Argo CD, explicitly stage installation and readiness; Flux `dependsOn` can order Helm releases but does not prove arbitrary CR conditions or secret availability. See https://github.com/bitnami/sealed-secrets for key backup and recovery procedures.
