# storage

StorageClass resource templates; upstream Rook Ceph operator and cluster are installed as named platform-apps catalog pins.

`storageClasses` is an opt-in override; nothing is installed by default. See `values.yaml` and `values.schema.json` for the configuration contract.

Stage Rook explicitly before relying on a StorageClass that references its provisioner: enable the `rookOperator` platform-apps pin first and verify its CRDs and controller, then enable the `rookCluster` pin, then apply this chart's StorageClasses.

## Application PVC references are independent

Applications reference an existing PVC by `persistentVolumeClaim.claimName` in the native Pod spec. That name is not a StorageClass name and is not inferred from this chart, its `storageClasses` values, or any provider default. Create/bind the PVC separately using the environment's chosen class (or its default), then reference that claim from the workload. For example, an app can consume `shared-data` while a platform team independently provides a class named `fast-rwo`; neither name is implied by the other. The offline render test exercises this separation and renders the optional StorageClass template. It does not create a PVC, bind a volume, validate a provisioner, or prove runtime persistence.

StorageClass properties such as provisioner, binding mode, access modes supported by the backend, reclaim policy, and expansion are environment/provider-specific. Select an existing class or explicitly configure a platform-owned class; do not assume the chart creates a default or that a class name is portable. PVC deletion and reclaim behavior can destroy data: this chart protects its StorageClass resources from automatic Helm/Argo pruning, but it does not manage or protect application PVCs or their data. Confirm retention and backup requirements before deleting claims or changing class/reclaim settings.
