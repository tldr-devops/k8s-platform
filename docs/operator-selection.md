# Stateful provider selection (review snapshot: 2026-11-25)

Select for maintenance, stable releases/API, documented automated failover, safe rolling upgrades, backup/restore, compatible upstream images and a maintainable upgrade path. A mature upstream project is not proof that a particular chart combination has passed our CI. Prefer a stable Helm/StatefulSet deployment with native failover to an archived or explicitly pre-production operator. Keep exact pins in Chart.yaml and update through Renovate-reviewed PRs.

| Service | Selected provider | Alternatives / rationale | Remaining qualification |
|---|---|---|---|
| PostgreSQL | CloudNativePG + Barman Cloud plugin | Prefer its Kubernetes-native reconciliation, failover, replication, declarative recovery and backup integration over adding a separate Patroni stack (Zalando) or another distribution (Crunchy PGO). | Restore/PITR and upgrade tests required. |
| MySQL | Percona XtraDB Cluster Operator | Mature PXC/Galera-based HA, XtraBackup, rolling upgrades and reconciliation. Oracle MySQL Operator/InnoDB Cluster and Percona Server for MySQL group replication are alternatives with a different replication model; do not switch automatically. | Percona-supported Kubernetes matrix may be narrower than ours. Test the actual engine/version and recovery. |
| MongoDB | Percona Server for MongoDB Operator | Purpose-built replica set/sharding, backup/restore and lifecycle support. MongoDB's own Kubernetes operator is a valid alternative; ClickStack uses its upstream-supported operator/API, not Percona CRs. | Verify license, engine compatibility, backups and restores. |
| ClickHouse / Keeper | Altinity ClickHouse Operator | Apache 2.0; commercial maintainer Altinity (acquired by EDB on 2026-11-05), in use since 2019. Official ClickHouse Inc operator launched 2026-01-29; its observed 0.0.8 release is much newer, so retain Altinity for its mature operational API and backup integration. | Verify Keeper quorum, rolling updates and backup/restore; official operator is a future candidate, not a drop-in CRD replacement. |
| Kafka | Strimzi | Red Hat-origin project (2017), CNCF Incubating since 2024-02-08, Apache 2.0 and multi-organization contributors. Apache Kafka itself does not ship an ASF-maintained Kubernetes operator; Confluent for Kubernetes is a commercial alternative. | Verify supported Kafka versions and CRD migration, KRaft and Cruise Control; replication is not a backup. |
| RabbitMQ | Official RabbitMQ Cluster Operator | First-party cluster lifecycle/reconciliation. Prefer over generic Helm chart and third-party operators. | Quorum queues and publisher confirms must be configured by apps. Backup/restore of definitions and messages is a separate concern. |
| Ceph (block, file, object) | Rook-Ceph | CNCF graduated, self-healing storage orchestrator. Prefer when all three storage types are needed; provider CSI is simpler if using cloud storage. | Requires suitable disks/failure domains; test recovery and capacity. |
| Valkey | Official GA Helm chart 1.0.0 + Sentinel | Official Valkey Operator explicitly pre-production. Spotahome Redis operator archived. OpsTree Redis operator targets Redis, not a verified Valkey alternative. Prefer native automatic Sentinel failover to experimental cluster CRs. | No operator-managed lifecycle or guaranteed backup. Test client reconnection, split-brain/data loss bounds, persistence, TLS and failover. External managed service for strict recovery requirements. |
| NATS JetStream | Official NATS Helm chart | NATS operator is deprecated/archived, upstream recommends Helm for new deployments. | Configure JetStream storage and stream replication; test quorum and restore. |
| Authentik | Official Authentik chart + external PostgreSQL | No custom operator needed; durable state belongs in the selected PostgreSQL operator or managed DB. Redis no longer required since 2025.10. | Confirm SSO configuration, failover and recovery of DB/key. |
| Registry | Official Harbor Helm chart | CNCF Graduated; explicitly approved exception to the origin policy. OCI registry, scanning, project RBAC, replication and OIDC. | Configure external state, TLS and backup/restore. Chart 1.19.4 / Harbor 2.15.4; do not use example credentials. |
| ClickStack backend | Official ClickStack chart and its upstream operators | Preserve its supported MongoDB and ClickHouse operator/API pair; do not substitute incompatible Percona/Altinity CRs into upstream chart. | Inspect shared operator watch scope/CRD ownership, check all nested chart/image provenance; use isolated management cluster if required. |

## Supply-chain policy

“Chinese charts” here means charts maintained by organizations/projects originating in China, not contributors' nationality or names. Harbor is explicitly approved by the catalog owner as an exception; it is a CNCF Graduated project. Prefer official upstream or neutral foundation repositories; avoid unrelated chart aggregators/forks. `ci/approved-chart-sources.json` records the explicit direct dependency repository/name pairs accepted for this catalog. A new pair requires source/governance review and an allowlist change. This is **not** an audit of every transitive chart or container image. When resolving actual packages, review nested dependencies, image publishers, licenses and SBOM/provenance before production; a repo URL alone cannot establish ownership or absence of contributors from any country. Review all changes to the allowlist independently.

## Primary references

- https://www.cncf.io/projects/strimzi/
- https://www.cncf.io/projects/harbor/
- https://clickhouse.com/blog/clickhouse-kubernetes-operator
- https://github.com/ClickHouse/clickhouse-operator/releases
- https://www.enterprisedb.com/announces/altinity

- https://cloudnative-pg.io/documentation/
- https://docs.percona.com/percona-operator-for-xtradb-cluster/latest/
- https://docs.percona.com/percona-operator-for-mongodb/
- https://github.com/Altinity/clickhouse-operator/releases
- https://github.com/strimzi/strimzi-kafka-operator/releases
- https://github.com/rabbitmq/cluster-operator/releases
- https://rook.io/docs/rook/latest/
- https://github.com/valkey-io/valkey-operator (pre-production notice)
- https://valkey.io/blog/valkey-helm-1.0.0-ga/
- https://github.com/spotahome/redis-operator (archived)
- https://github.com/nats-io/nats-operator (archived, Helm recommended)
- https://github.com/goauthentik/helm/releases
- https://docs.goauthentik.io/releases/2025.10/
- https://github.com/bitnami/sealed-secrets/releases
- https://www.cncf.io/reports/harbor-project-journey-report/
- https://github.com/goharbor/harbor-helm/releases
- https://github.com/ClickHouse/ClickStack-helm-charts

Inherited pins were not blindly bumped. New direct chart pins reference published releases visible in upstream documentation: Sealed Secrets 2.22.0, Authentik 2026.8.5, Valkey 1.0.0 and Harbor 1.19.4. Package download, exact dependency schema compatibility and complete inherited version validation remain release gates.

## Optional OpenBao backend

Official OpenBao Helm chart 0.30.0 (OpenBao 2.7.0), opt-in integrated Raft storage. IBM initiated the Vault fork; the project is governed in the OpenSSF ecosystem, not a China-origin provider. No custom operator is introduced. The official chart and native Raft provide the server lifecycle and replication; initialization, unseal and recovery still require an explicit operational plan. See [deployment prerequisites](openbao.md).

- https://github.com/openbao/openbao-helm/releases/tag/openbao-0.30.0
- https://openbao.org/docs/platform/k8s/helm/run/
