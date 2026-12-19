# CI and release gates

- `ci.yaml`: exact PR base-to-head and push-before-to-head scope detection; every PR validation job checks out that exact head. Changed chart roots (including every `platform-apps` line and transitive `file://` parents) run targeted dependency, lint, fixture-render, strict 1.36 envtest, and relevant runtime checks. Infrastructure-only changes run infrastructure checks without rendering or running every chart suite; mixed changes run both scopes. Empty scope is a no-op. Manual and scheduled full runs remain available. Pushes upload a 30-day scope-evidence artifact for exact recovery.
- `http-smoke.yaml`: manually dispatched first-HTTP acceptance fallback. In Actions, select **First HTTP smoke (manual)**, choose the intended branch/ref, and provide an independently approved full `registry/path@sha256:<64 lowercase hex>` workload image; the provider is deliberately fixed to Podman. The workflow passes the image through an environment variable (not shell interpolation), uses read-only repository permission, disables checkout credentials, installs repository-pinned Helm/kind/kubectl, and calls the existing `make test-e2e` harness. Before any kind command, the harness requires a non-root caller and verifies that local `podman info --format json` reports `security.rootless=true`, `cgroupVersion=v2`, and `serviceIsRemote=false`; it does not install, configure, or elevate a runtime. If Podman is missing, rootful/remote, or lacks the supported cgroup profile, the gate fails before cluster creation. The harness owns a unique disposable kind cluster, temporary kubeconfig and cleanup; missing cgroup delegation may still make kind creation fail, with no privileged fallback. This does not publish artifacts. The caller must establish image publisher/provenance approval before dispatch; digest syntax alone is not approval. No live result is implied by workflow presence.
- PostgreSQL recovery is already reachable through manual **Catalog validation** (`ci.yaml`): select the intended branch/ref and click **Run workflow**; no inputs are required. `workflow_dispatch` forces full scope, and the Kubernetes runtime job installs the pinned operator/instance into its job-owned disposable cluster and invokes the synthetic logical recovery check. This also runs the broader full validation suite; recovery is not a standalone dispatch. The existing ownership-marker and kubeconfig-bound cleanup applies. Dispatch is user-operated, not performed here.
- `observability.yaml`: scheduled and manual ClickStack/OTLP trace ingestion test on disposable kind cluster.
- `chart-publish.yaml`: reusable same-run OCI publication called only after every applicable check succeeds on a main push. It rechecks exact version eligibility and locks, packages once, verifies the transferred package SHA-256, then enters the shared `release` environment and a concurrency group keyed by the canonical chart-version coordinate. Automatic and manual publication share this collision lock. It publishes only when the exact registry tag is confirmed missing; all other registry responses fail closed. It never deploys to a cluster.
- `publish.yaml`: manual recovery requires the run ID and SHA of a completed main push whose `checks-passed` and scope jobs succeeded (the overall run may have failed at publication), plus an exact chart and (for `platform-apps`) source line. It verifies run metadata, current-main ancestry, and the eligible coordinate from the exact scope artifact before source checkout or dependency installation, installs pinned Helm first, then recomputes scope and reruns targeted render, strict envtest, and chart-specific checks before calling the same reusable publisher.

The concurrency key is repository + chart name + version, deliberately matching
the OCI tag collision boundary rather than serializing unrelated releases.
Different `platform-apps` lines have different chart versions and therefore do
not displace one another. GitHub Actions concurrency is not FIFO: each key has
one running job and at most one pending job; a newer pending job can replace an
older pending job even with `cancel-in-progress: false`. This affects retries
of the same coordinate, not different chart-version coordinates.

The missing-tag preflight protects publishers using this workflow, but is not
atomic against external registry writers. Before relying on no-overwrite
behavior, restrict package-write access to the protected release workflow or
enforce registry-side tag immutability. Those hosting settings are not verified
or changed here.

The broker smoke lane keeps the RabbitMQ operator and Kafka Strimzi operator
separate from their instance releases. Strimzi is pulled directly from the
approved HTTPS chart repository using the disabled `platform-apps` recipe's
exact version; CI checks the archive against the reviewed SHA-256 pin before
installation. It does not read a messaging wrapper archive. The lane continues
to run Kafka and RabbitMQ persisted-data-after-restart checks. No `.prov` file
was available for the 1.3.1 archive at the expected upstream URL, so this is a
byte-identity check, not a publisher-signature assertion.

Pin tools and runner images, use protected branches and a protected release environment. CI workflow definitions are not proof that tests passed. Runtime tests for all remaining services, backup/restore, upgrades and GitOps controllers are still required for production certification.
