# databases

Database custom-resource templates only. The package keeps its ClickHouse,
Percona MySQL and Percona Mongo instance, backup and restore templates,
including their existing `keep` and Argo `Prune=confirm,Delete=confirm`
annotations. It no longer bundles controllers or a PostgreSQL instance chart.

Install controllers as separate `platform-apps` catalog sources before applying
their custom resources. Existing controller pins are `cloudnative-pg` 0.29.2,
`plugin-barman-cloud` 0.9.0, `pxc-operator` 1.20.1,
`altinity-clickhouse-operator` 0.27.4 and `psmdb-operator` 1.23.2. The
`postgresql` instance chart is a separate package at chart version 18.0.0
(PostgreSQL image 18.7); use it as its own release. Verify each controller's
CRDs and readiness before applying instance, backup or restore custom resources.

See `values.yaml` and `values.schema.json` for the remaining CR configuration
contract. The now dependency-free chart has no `Chart.lock` to resolve.
