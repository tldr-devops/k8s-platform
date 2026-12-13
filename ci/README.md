# CI and release gates

- `ci.yaml`: chart metadata/discovery, schema/graph and generated-contract checks, version propagation check, Helm dependency resolution/lint/render, including individually enabled upstream dependencies and synthetic test bundles, real lock audit, actual CoreDNS runtime queries; kind Kubernetes 1.34/1.35/1.36 native security admission and RBAC, PostgreSQL failover and Sealed Secrets strict-scope decryption matrix, Kafka and RabbitMQ restart/data smoke tests on 1.35.
- `observability.yaml`: scheduled and manual ClickStack/OTLP trace ingestion test on disposable kind cluster.
- `bootstrap-locks.yaml`: manual first-time dependency resolution and lock artifact. Review and commit locks; normal builds refuse missing locks. An initial CI run without locks is intentionally not a successful release gate.
- `publish.yaml`: independent OCI chart publication; requires green validation for the exact commit and tracked unchanged locks. It packages once, verifies the transferred package SHA-256, and writes the package hash and Helm-returned OCI manifest digest to the workflow run summary. It never deploys to a cluster.

The broker smoke lane keeps the RabbitMQ operator and Kafka Strimzi operator
separate from their instance releases. Strimzi is pulled directly from the
approved HTTPS chart repository using the disabled `platform-apps` recipe's
exact version; CI checks the archive against the reviewed SHA-256 pin before
installation. It does not read a messaging wrapper archive. The lane continues
to run Kafka and RabbitMQ persisted-data-after-restart checks. No `.prov` file
was available for the 1.3.1 archive at the expected upstream URL, so this is a
byte-identity check, not a publisher-signature assertion.

Pin tools and runner images, use protected branches and a protected release environment. CI workflow definitions are not proof that tests passed. Runtime tests for all remaining services, backup/restore, upgrades and GitOps controllers are still required for production certification.
