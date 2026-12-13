# storage

StorageClass resource templates; upstream Rook Ceph operator and cluster are installed as named platform-apps catalog pins.

`storageClasses` is an opt-in override; nothing is installed by default. See `values.yaml` and `values.schema.json` for the configuration contract.

Stage Rook explicitly before relying on a StorageClass that references its provisioner: enable the `rookOperator` platform-apps pin first and verify its CRDs and controller, then enable the `rookCluster` pin, then apply this chart's StorageClasses.
