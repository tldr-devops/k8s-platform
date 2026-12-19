# object-storage

ObjectBucketClaim templates for a preconfigured S3 bucket provisioner.

Applications may bind to an externally managed bucket through their own configuration; this chart does not consume that binding. Alternatively, manage a bucket claim here independently of an application's release. `buckets` is keyed by claim name and each entry requires `namespace` and `storageClassName`; `generateBucketName` defaults to the key. Rendered claims carry Helm keep and Argo CD prune/delete confirmation annotations. This is a manifest ownership safeguard, not proof of provisioner availability or bucket lifecycle behavior.

See `values.yaml` and `values.schema.json` for the configuration contract. Build dependencies with `helm dependency build` after committing a Helm-generated lock; see the root README for first-time packaging.
