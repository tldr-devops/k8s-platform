# CI and release gates

- `ci.yaml`: metadata/schema/graph and generated-contract checks, version propagation check, Helm dependency resolution/lint/render, including individually enabled upstream dependencies and reusable profiles, real lock audit, actual CoreDNS runtime queries; kind Kubernetes 1.34/1.35/1.36 native security admission and RBAC, PostgreSQL failover and Sealed Secrets strict-scope decryption matrix, Kafka and RabbitMQ restart/data smoke tests on 1.35.
- `observability.yaml`: scheduled and manual ClickStack/OTLP trace ingestion test on disposable kind cluster.
- `bootstrap-locks.yaml`: manual first-time dependency resolution and lock artifact. Review and commit locks; normal builds refuse missing locks. An initial CI run without locks is intentionally not a successful release gate.
- `publish.yaml`: independent OCI chart publication; requires green validation for the exact commit and tracked unchanged locks. It packages once, verifies the transferred package SHA-256, and writes the package hash and Helm-returned OCI manifest digest to the workflow run summary. It never deploys to a cluster.

Pin tools and runner images, use protected branches and a protected release environment. CI workflow definitions are not proof that tests passed. Runtime tests for all remaining services, backup/restore, upgrades and GitOps controllers are still required for production certification.
