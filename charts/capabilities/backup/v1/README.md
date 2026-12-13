# backup

Velero BackupStorageLocation, Schedule and Restore resource templates; upstream Velero is installed as a named platform-apps catalog pin.

`backupStorageLocations`, `schedules` and `restores` are opt-in overrides; nothing is installed by default. See `values.yaml` and `values.schema.json` for the configuration contract.

Stage Velero explicitly before applying these resources: enable the `velero` platform-apps pin first and verify its CRDs and controller, then apply this chart's BackupStorageLocations, Schedules and Restores. BackupStorageLocations and Schedules carry `helm.sh/resource-policy: keep` and Argo CD `Prune=confirm,Delete=confirm` safeguards; confirm any deletion explicitly.
