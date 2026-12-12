# cache

The official Valkey Helm chart 1.0.0 is GA. It replaces the experimental Valkey operator/CR. Default topology is three replicated nodes, three Sentinels and a PDB for each tier, with PVC retention and authentication. Create distinct Secrets for Valkey ACL passwords and Sentinel passwords in the release namespace, then set `valkey.auth.usersExistingSecret` and `valkey.sentinel.existingSecret`. Use Sentinel-aware clients, or configure the upstream HAProxy option; the data service is not a primary-only endpoint. Configure TLS, network policy client selectors, failure-domain spread and storage explicitly. Automatic Sentinel failover is not an operator or backup. Test actual recovery and persistence before production. For durable non-cache data use a service with explicit backup/restore or an approved managed service. Multiple instances use separate releases. See `examples/cache-valkey.yaml`.

## Persistence

The `valkey.*` block is passed through to the pinned upstream `valkey` 1.0.0 dependency (alias `valkey`, gated by `features.valkey.enabled`). Configure persistence under the top-level `valkey.persistence` block (`enabled`, `size`, `storageClass`, `accessModes`), which maps to the upstream top-level `persistence`. PVC retention for the replication StatefulSet is `valkey.replica.persistentVolumeClaimRetentionPolicy` (`whenDeleted`, `whenScaled`), which maps to the upstream `replica.persistentVolumeClaimRetentionPolicy`.

Existing PVC names and data are preserved when these values change: per the upstream `UPGRADE.md`, the volume and claim names do not depend on the persistence values, so existing data is kept.

Migration: the old `valkey.replica.persistence` input is invalid for this upstream chart, which refuses to render while the old keys are set. Move `valkey.replica.persistence` (`size`, `storageClass`, `accessModes` keep their names) to `valkey.persistence` and set `valkey.persistence.enabled: true`.
