# PHASE 00 — Progress

## PHASE 15 — provider-consistent collision probe (2026-12-19)

Executor: devops-platform-engineer (senior). Fixed QA finding in the rolling kind runner: the pre-create `kind get clusters` collision probe used the base environment, which omitted `KIND_EXPERIMENTAL_PROVIDER=podman` for manual smoke runs, while creation, identity verification, and cleanup used the Podman provider. The probe now uses the same run-scoped identity environment as create/verification/cleanup (the helper removes only `KUBECONFIG`, retaining the provider). Added a mocked regression that asserts Podman is consistent across the collision probe, cluster creation/list/deletion, kubeconfig ownership verification, and HTTP smoke. No host/provider/cluster action, pin, workflow dispatch, staging, or commit.

Validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_kind_api_compatibility.KindAPICompatibility.test_api_run_uses_verified_cluster_and_reports_actual_partial_result -v` — PASS. `make validate` — PASS (239 tests, 2 optional DNS tests skipped; documentation links passed for 87 Markdown files; common projections and pinned Gateway API/Envoy CRDs verified). Full local validation only; no kind or Podman cluster was run.

## PHASE 15 — scheduled/manual rolling kind API lane (2026-12-19)

Executor: devops-platform-engineer (senior). Added the independent scheduled/manual `kubernetes-rolling-api.yaml` lane without changing the fixed release gate or its `ci/matrix.json`. It discovers the latest four Kubernetes minor/patch releases, resolves only exact or latest available repository-pinned kind images from the same minor (never a cross-minor fallback), and records each actual API-server `gitVersion`. The new 1.37.0 OCI index digest in `ci/kind-compatibility-images.json` is sourced from the official kind v0.33.0 release and matched the Docker Hub tag metadata. Existing 1.35.8 and 1.36.4 fixed-matrix digests were also matched to Docker Hub metadata. At review time the official Kubernetes page listed 1.38.0, 1.37.4, 1.36.8, and 1.35.12; Docker Hub returned 404 for those exact node-image tags, and the kind v0.33.0 release publishes only through 1.37.0. The lane therefore reports 1.38 as **NOT RUN**, uses 1.37.0 for the 1.37 target, and reuses 1.36.4 / 1.35.8 for targets 1.36 / 1.35. It reports actual image API versions, not the target release patch as if they were identical.

The new Go kind mode reuses the envtest corpus, selected chart CRD setup, known-empty/unvalidated inventories, and strict server-side dry-run path. Only the uniquely run-owned disposable kind clusters receive chart CRD and fixture namespace setup; the runner uses a private run-scoped kubeconfig/context, isolated Docker and Helm homes, verifies the kubeconfig against the named kind cluster before writing an owner marker, and re-verifies ownership before cleanup. It enforces the official one-minor kubectl/server skew policy using the pinned envtest kubectl 1.36.0 asset; adding a 1.38 image requires advancing and verifying that asset pin first. Expected unavailable GVKs remain **PARTIAL**. API-only dry-run results are not workload/runtime smoke evidence; the manual first-HTTP smoke is optionally wired after API checks and recorded separately.

Primary-source verification: the official [Kubernetes releases page](https://kubernetes.io/releases/) exposed the four release versions above; the official [kind v0.33.0 release](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0) is dated 2026-08-26 and publishes `kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5`; Docker Hub tag metadata at `https://hub.docker.com/v2/repositories/kindest/node/tags/v1.37.0` returned the matching top-level OCI index digest. The same registry metadata confirmed the `ci/matrix.json` digests for 1.36.4 (`099e0493…c3bfaed`) and 1.35.8 (`07b2536e…09323c0`); current patch tags 1.37.4, 1.36.8, 1.35.12, and 1.38.0 returned 404. Official [Kubernetes client/server skew documentation](https://kubernetes.io/releases/version-skew-policy/) permits kubectl within one minor; code enforces that limit. Context7 was not queried because it was already quota-limited; existing repository interfaces and primary release/registry documentation were used. This is digest/source verification, not a publisher-signature assertion or image vulnerability scan.

Exact validation:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_kind_api_compatibility tests.test_kubernetes_release_discovery -v` — PASS (15 tests; same-minor pin selection, no newer/cross-minor fallback, explicit NOT RUN, client skew, report status, mocked owner-verified create/run/delete ordering, scheduled/manual workflow contract, four-release order and discovery).
- `GOTMPDIR="$PWD/.go-tmp" go test -mod=readonly ./...` from `tests/envtest` (with the temporary `.go-tmp` created inside the workspace then removed) — PASS (`example.com/k8s-platform/tests/envtest`). Go modules were already checksum-locked; `go.mod` / `go.sum` unchanged.
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_ci_scope.ChangedChartScope.test_kubernetes_matrix_requires_all_approved_pinned_minors -v` — PASS (fixed matrix remains the existing 1.34–1.36 set).
- `bash -n tests/envtest/run.sh`, workflow YAML parse, and `python3 scripts/run-kind-api-compatibility.py --help` — PASS.
- `python3 scripts/check-doc-links.py` — PASS (86 Markdown files; local only); scoped `git diff --check` — PASS.

The workflow was not dispatched and no kind cluster or API lane was run locally; actual API acceptance and owned-cluster deletion remain pending a scheduled/manual hosted run. No files were staged, committed, or published. Pre-existing unrelated edits and temporary chart-cache artifacts were left untouched.

## PHASE 15 — rolling API runtime budget and optional HTTP evidence (2026-12-19)

Executor: devops-platform-engineer (senior). Addressed QA feedback on serial runtime budgeting and optional manual HTTP smoke. The rolling workflow now exposes an optional manual `http_image` input, accepted only as a fully qualified caller-approved `registry/path@sha256:<64 lowercase hex>` digest. Scheduled runs and manual runs without the input explicitly report every HTTP target as **NOT RUN** in a separate JSON artifact; the existing first-HTTP harness is invoked only after that target's API checks pass, against the same run-owned cluster, namespace, kubeconfig, and context. It does not create/delete a second cluster. The reused harness verifies the run owner marker and generated kind kubeconfig before deployment and again before namespace cleanup, installs the existing first-HTTP chart with its restricted pod profile, and uses the existing rootless local Podman preflight. For an HTTP-requested run, clusters are created with that same preflighted Podman provider; if the preflight or verified kubectl asset setup fails, API coverage continues but the HTTP evidence is **NOT RUN** and the manual run fails closed. No runtime is installed/configured/elevated. The verified envtest kubectl 1.36.0 asset is shared with API and HTTP checks, remaining within one minor of all currently runnable API servers. No new tool or image pins were added. HTTP reports the caller image spec and 2xx response separately; the pod runtime `imageID` is observed but not compared against the caller digest.

The serial job timeout is bounded at 359 minutes and checked in code. Per target: render 900s + kind create 900s + API run 1,500s + HTTP smoke 900s + cluster delete 300s + two kind-list commands 60s + four ownership verifications × four capped commands × 10s = 4,720s (78m40s). Four worst-case targets total 314m40s; setup/assets are budgeted 30m and report/artifact cleanup 4m, totaling 348m40s with about 10m20s slack. This raises the previous 120-minute serial cap and keeps a fixed upper bound; it does not rely on parallel cluster jobs.

Exact validation:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_kind_api_compatibility tests.test_kubernetes_release_discovery -v` — PASS (18 tests; no cross/newer-minor fallback, exact/manual digest input, scheduled/no-image NOT RUN, separate HTTP artifact, owner-bound API-then-smoke ordering, actual API version, rootless-preflight failure isolation, cleanup order, and four-target timeout budget).
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_e2e_kind -v` — PASS (12 tests; existing manual digest/provider gates plus mocked rootless-only preflight and fail-closed external-cluster target validation; no real cluster command).
- `GOTMPDIR="$PWD/.go-tmp" go test -mod=readonly ./...` from `tests/envtest` (workspace temporary directory removed after run) — PASS.
- Fixed-matrix contract test — PASS; `bash -n` for both modified shell harnesses, workflow YAML parse, and runner `--help` — PASS.
- `python3 scripts/check-doc-links.py` — PASS (87 Markdown files; local only); scoped `git diff --check` — PASS.

No workflow dispatch, Podman/kind host command, cluster action, dependency pin change, staging, commit, or publish occurred. The rootless preflight and external-cluster smoke path are tested with mocks/source checks only; hosted runtime/API/HTTP results remain unverified. If a hosted runner lacks the already-supported local rootless Podman profile, the manual HTTP report is NOT RUN rather than falling back to a rootful/remote runtime.

## PHASE 15 — local pre-commit verification handoff (2026-12-19)

Executor: software-engineer (middle). Removed trailing whitespace from `IMPLEMENTATION_PLAN.md` without changing its text content. The plan was already staged as a new file, so the unstaged edit now contains only whitespace cleanup; the staged index was not changed. Scope review found the pre-existing staged implementation and its related unstaged follow-up edits, plus unrelated untracked `charts/*/tmpcharts-*` archives/caches. Those temporary paths were left untouched and excluded; no additional files were staged.

Exact validation:

- `make validate` — PASS: 217 tests, 2 optional DNS runtime tests skipped because `HELM` and `COREDNS` were not configured; documentation links passed for 86 Markdown files; `sync-common.py --check` passed; pinned Gateway API / Envoy CRDs verified.
- `make render` — PASS: `tests/render.py` reported `Offline renders passed`.
- `python3 scripts/version-charts.py --base HEAD --check` — PASS (`Chart version graph consistent`).
- `python3 scripts/platform-release.py --check --base HEAD` — PASS (exit 0, no output).
- Unstaged `git diff --check` — PASS. Staged `git diff --cached --check` still reports trailing whitespace in `IMPLEMENTATION_PLAN.md` because the pre-existing staged addition retains the original whitespace; the cleanup is an unstaged worktree diff and coordinator must include it when committing.

Evidence is local/offline only; no cluster, network, dependency resolution, staging, commit, or publishing action was performed. Existing staged index and unrelated untracked `tmpcharts-*` artifacts were preserved. Coordinator owns staging/commit.

## PHASE 15 — GitHub manual acceptance fallback (2026-12-19)

Executor: devops-platform-engineer (senior). Follow-up to the independent QA finding that provider choice plus executable presence did not establish rootlessness. The manual workflow now fixes the provider to Podman rather than presenting Docker/nerdctl choices; the caller still supplies only the workload digest. Before any kind command, `tests/e2e-kind.sh` requires a non-root caller and accepts Podman only when local `podman info --format json` reports `security.rootless=true`, `cgroupVersion=v2`, and `serviceIsRemote=false`. It does not install/configure Podman, use `sudo`/`systemd-run`, or fall back to rootful execution. Context7 resolution for Podman/kind documentation was unavailable due to quota; used the official [Podman info reference](https://docs.podman.io/en/latest/markdown/podman-info.1.html) and [kind rootless](https://kind.sigs.k8s.io/docs/user/rootless/) / [quick-start](https://kind.sigs.k8s.io/docs/user/quick-start/) documentation as the exact-source fallback. The docs describe the exact manual workflow/ref/image inputs and provenance-approval boundary. Existing PostgreSQL recovery remains available through manual `Catalog validation` (`ci.yaml`) dispatch; it was not duplicated. No workflow was dispatched.

Validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_e2e_kind -v` — PASS (10/10; workflow contract, digest/provider gates, mocked rootful Podman rejection before any kind command, cgroup-v2/local-service/non-root negatives, and verified-rootless mock path reaching only a stubbed `kind create`). `bash -n tests/e2e-kind.sh`, `python3 scripts/check-doc-links.py` (86 Markdown files; local only), and targeted `git diff --check` — PASS. Actual cgroup delegation remains a kind-created-runtime prerequisite and can still fail cluster creation; no privileged fallback is attempted. Hosted execution/runtime availability remains unverified. No publishing path was added. Existing unrelated staged and unstaged work was preserved; no staging, commit, dispatch, or publishing performed.

## PHASE 08 — public first-application route opt-in (2026-12-19)

Executor: software-engineer (middle). Source inspection found existing offline private-route coverage in `tests/test_documentation.py::test_existing_private_route_targets_rendered_application_service` and existing networking tests for explicit public routing, but no complementary contract joining the actual first-application Service to a public route. Added that focused case: it renders the existing first-HTTP example, feeds the emitted Service name/port into the networking chart, confirms the public route fails while `routing.publicEnabled` is false even with the public Gateway enabled, then enables that opt-in and verifies the HTTPRoute targets that Service and parents to the public Gateway. Expanded the networking README contract: public routing requires route exposure, explicit `routing.publicEnabled`, and enabled public Gateway; LoadBalancer exposure also needs reviewed `sourceRanges`. No chart behavior, policy, infrastructure, or runtime changes.

Exact validation:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_public_route_requires_explicit_opt_in_and_targets_rendered_application_service tests.test_documentation.DocumentationContracts.test_existing_private_route_targets_rendered_application_service -v` — PASS (2/2; local Helm renders).
- `python3 scripts/check-doc-links.py` — PASS (86 Markdown files; local-only).
- `git diff --check -- tests/test_documentation.py charts/capabilities/networking/v0/README.md` — PASS (no findings).
- `git write-tree` — `4792dac891f86942aa643979c41a70c63c89350d` (pre-existing staged index tree preserved).

## PHASE 08 / PHASE 15 — independent public/private routing QA (2026-12-19)

Executor: QA engineer (middle). Independently verified both route controls and ran the complete local validation target. The public-route regression has a meaningful negative control: public exposure and the public Gateway are configured, but rendering must fail while the separate `routing.publicEnabled` opt-in remains false. Its positive control enables that opt-in and asserts the resulting HTTPRoute targets the actual Service name/port emitted by the first-application example and parents to the public Gateway. The paired private-route regression independently asserts private Gateway parent, exact rendered Service backend, and absence of public Gateway/redirect resources.

Exact validation:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_public_route_requires_explicit_opt_in_and_targets_rendered_application_service tests.test_documentation.DocumentationContracts.test_existing_private_route_targets_rendered_application_service -v` — PASS (2/2; local Helm renders).
- `make validate` — PASS. Scope: `python3 -m unittest discover -s tests -v` ran 212 tests, passed with 2 optional DNS runtime tests skipped (`HELM` and `COREDNS` not configured); documentation links passed for 86 Markdown files (local-only); `sync-common.py --check` passed; pinned Gateway API / Envoy CRDs verified. Unit-suite duration: 54.046s.
- Staged index tree before and after validation: `4792dac891f86942aa643979c41a70c63c89350d` (preserved).

Evidence is local/offline rendering and repository checks only; it does not establish Gateway controller attachment, external reachability, DNS, authentication, Service endpoints, application readiness, cluster/API acceptance, hosted CI, or runtime results. No network, cluster, staging, staging/index mutation, commit, or publishing action was performed.

This establishes rendered object wiring and fail-closed opt-in behavior for this fixture only. It does not establish Gateway controller attachment, externally reachable routing, DNS, authentication, Service endpoints, or application readiness. No network, cluster, staging, dependency resolution, staging/index mutation, commit, or publishing action was performed.

## PHASE 12 / PHASE 15 — Independent portable overlay and validate gates (2026-12-19)

Executor: QA engineer (middle). Independently reran the latest portable public-base overlay contract test and the repository's complete local validation target. Exact results:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_portable_public_base_keeps_environment_bindings_in_overlays -v` — PASS (1/1; 0.012s).
- `make validate` — PASS. `python3 -m unittest discover -s tests -v`: 211 tests, OK, 2 skipped because `HELM` and `COREDNS` were not configured for optional DNS runtime verification; documentation links passed for 86 Markdown files (local-only); `sync-common.py --check` passed; pinned Gateway API / Envoy CRDs verified. Total unit-suite duration: 52.145s.

These are local/offline checks and do not establish cluster, network, staging, hosted CI, or runtime results. Existing index was preserved; no staging, commit, cluster, or network action was performed.

## PHASE 12 — TASK-12.04 portable public base contract (2026-12-19)

Executor: software-engineer (middle). Added a focused contract test for `examples/02-portable-application/base-values.yaml` and its two overlays. The actual base contains only a generic `database-credentials` Secret key reference and generic `app-data` PVC reference; it does not specify a namespace or `DATABASE_HOST`, `DATABASE_PORT`, or `DATABASE_NAME`. The test verifies environment-a supplies namespace `environment-a`, in-cluster endpoint `postgresql-rw.database.svc.cluster.local`, and its Secret/PVC references, while environment-b supplies namespace `environment-b`, external placeholder `postgres.example.invalid`, and its distinct Secret/PVC references; both overlays supply port/name too. Existing standard Kubernetes inputs (Secret/PVC references, container image, Deployment spec) are intentionally allowed; this is not a broad ban on standard inputs or an assertion that referenced resources exist. These fixtures demonstrate configuration separation only, not endpoint discovery, resource provisioning, TLS, runtime portability, or successful cross-environment operation.

Exact validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_portable_public_base_keeps_environment_bindings_in_overlays -v` PASS (1/1). Offline static YAML contract only; no cluster, network, staging, index mutation, commit, or publishing action.

## PHASE 15 — TASK-15.05 partial artifact/version review (2026-12-19)

Executor: QA engineer (middle). Read-only review of the current candidate and previously recorded isolated envtest evidence. `python3 scripts/platform-release.py --check --base HEAD` exited 0 (no output); `python3 scripts/version-charts.py --base HEAD --check` exited 0 (`Chart version graph consistent`). These are local-source/HEAD checks only; no fetch, remote-base check, hosted CI, publication, or release claim. The release-note candidate `release-notes/platform-apps/0.1.3.md` exists and names version 0.1.3; its content is one summary bullet. This does not establish remote publication eligibility, complete changelog/artifact review, migration safety, or exact-SHA hosted checks.

Correction to the TASK-15.04 matrix above: its blanket “Missing” Kubernetes API column understates one narrow result from the isolated envtest run recorded under TASK-05.04. In the 1.36 API-server run, the specific first-application rendered `v1/Service` and `apps/v1/Deployment` passed strict server-side dry-run with no rejection or unvalidated record. This is API acceptance evidence for those two rendered objects only, not full acceptance of US-001 or adjacent scenarios, not runtime/controller/workload evidence, and not corpus-wide coverage. The overall run remained `result=partial`: 16 objects / 7 custom kinds unvalidated due to unavailable CRD schemas; 136 strict dry-runs, 0 rejected. TASK-15.04 was not globally accepted by this correction.

Whitespace gate: unstaged `git diff --check` produced no findings. Staged `git diff --cached --check` reports trailing whitespace in staged `IMPLEMENTATION_PLAN.md` lines 3–6, 36–37, 88, 157–158, 380–381, 418, 450, 453–455, 537–538, 565, 591, 605, 628–629, 682, 723–724, 728–729, 764–765, 786, 852, 886, 910–911, 998–999, 1023–1024, 1101, 1126, 1189–1190, 1234, 1335–1336, 1439, 1464–1465, 1547–1548, 1663–1664, 1770–1771, 1870–1871, 1986–1987, 1999, 2151, 2205, and 2266–2267. The findings are staged content and were not altered; staged index tree remains `4792dac891f86942aa643979c41a70c63c89350d`. No remote, commits, cluster, staging, or index mutation performed.

## PHASE 15 — TASK-15.04 scenario support/evidence matrix (2026-12-19)

Executor: QA engineer (middle). Source of scenario IDs and declared support is [user scenarios](../03-user-scenarios.md). This matrix separates the source's support label from evidence: a declared `Current`/`Partial` label is not qualification. IDs are verified against the scenario table (US-001–US-008, US-010–US-023, US-030–US-039, US-040–US-052, US-060–US-072, US-080–US-094; 73 unique IDs). Grouped rows apply to every listed ID.

| Scenario IDs | Source-declared support | Offline render/source evidence | Kubernetes API acceptance | Runtime/integration | Restore/recovery |
| --- | --- | --- | --- | --- | --- |
| US-001, US-010, US-011, US-015, US-048, US-082 | Current/Partial (per scenario table) | Present for the bounded checks in `scripts/scenario-evidence.py` (6/6 PASS); scope is render-only and does not accept the full scenario. | Missing: no API-server acceptance evidence for these full scenarios. | Missing: no corresponding live scenario execution; `make validate` skipped two optional DNS runtime tests. | Missing/not applicable to the bounded render checks; no scenario restore evidence. |
| US-002–US-008, US-012–US-014, US-016–US-023, US-030–US-039, US-040–US-047, US-049–US-052, US-060–US-072, US-080–US-081, US-083–US-094 | Current/Partial/Planned as individually recorded in [user scenarios](../03-user-scenarios.md) | Missing as scenario-mapped evidence in the bounded evidence report. Other local tests/examples may cover component contracts but are not evidence of full scenario acceptance. | Missing. | Missing. | Missing for recovery scenarios; other scenarios: no recovery evidence claimed. |

Evidence dimensions are intentionally independent. `scenario-evidence.py` covers six mapped local render checks, not all 73 scenarios. Repository-local unit/contract/schema checks and offline Helm renders do not prove Kubernetes API acceptance, controller reconciliation, workload behavior, provider compatibility, portability, or recovery. The matrix records missing evidence rather than inferring it from a support label, docs, or adjacent tests. The two optional DNS runtime tests were skipped (HELM/COREDNS not configured); no network or cluster was used. TASK-15.04 is recorded as this bounded evidence inventory, not as completion of the overall plan; TASK-15.02, TASK-15.03, and TASK-15.05 remain open.

Validation: scenario ID set and local links checked; `python3 scripts/check-doc-links.py` and `git diff --check -- specs/implementation/progress.md` recorded below after execution. No staging, index mutation, commit, network, cluster, or publishing.

## PHASE 15 — TASK-15.01 beginner offline walkthrough (2026-12-19)

Executor: QA engineer (middle). Starting from the root README, followed the beginner first-application route through `docs/getting-started/first-application.md` and ran its documented offline preview exactly: `helm template first-http charts/capabilities/applications/v0 --namespace examples --values examples/01-first-application/values.yaml`. Local Helm was v3.19.0, matching the guide's stated prerequisite. The command exited successfully and emitted one `apps/v1` Deployment and one `v1` ClusterIP Service in namespace `examples`; the Deployment uses the documented `example.invalid` placeholder and declares HTTP readiness/liveness probes. No ambiguity or small documentation defect was demonstrated, so no docs repair was made.

Exact stop boundary: stopped after offline rendering, before any runtime or install action. Did not run kubectl, contact a cluster/network, install the placeholder, or assert image availability, readiness, service routing, API-server acceptance, or live HTTP. Index preservation: `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`; this progress entry is an unstaged worktree edit. No staging, commit, or publishing.

## PHASE 05 — TASK-05.07 bounded scenario evidence report (2026-12-19)

Executor: QA engineer (middle). Added `scripts/scenario-evidence.py` to run existing public applications scenario render checks and emit bounded JSON evidence. Each check maps to its closest existing scenario ID (US-001, US-010, US-011, US-015, US-048, US-082), with a scope note that the linked full scenario is not thereby accepted. Report records source commit, dirty/clean/unknown worktree state, per-check outcome, offline-render level, and explicit runtime/API limitations. The Git SHA identifies HEAD only and is explicitly not a digest of dirty worktree contents; a render pass is never represented as runtime evidence.

Exact validation: report command PASS (6/6 checks); targeted report regression PASS (1/1; parses JSON, checks scenario mapping, result/level, worktree state, HEAD scope, and limitations). `make validate` PASS: 210 tests run, 208 passed and 2 DNS runtime tests skipped because HELM/COREDNS were not configured; local docs links passed (86 Markdown files); sync-common check passed; pinned Gateway API/Envoy CRD check passed. Index tree remains `4792dac891f86942aa643979c41a70c63c89350d`. Phase 15 remains open: TASK-15.01 novice sequential walkthrough; TASK-15.02 disposable end-to-end journey (HTTP, secret, PostgreSQL, telemetry, update, persistence, backup/restore, portability and safe deletion); TASK-15.03 full suite still requires dependency, lint, API, runtime, integration, GitOps, security, portability, upgrade, recovery and release verification beyond this local validate gate; TASK-15.04 actual evidence-backed support matrix; TASK-15.05 final artifact/version/docs/migration/release/security review. The two optional DNS runtime tests also remain unexecuted. No network, cluster, staging, index mutation, commit, or publishing action.

## PHASE 10 — application and portable scenario guide navigation (2026-12-19)

Executor: technical-writer (middle). Added the existing application-autoscaling guide and portable application scenario guide to the documentation index under application-developer navigation; linked the portable scenario from the task-oriented scenario map. Existing index content and source guides were preserved. No new guide or product claim was added.

Validation: `python3 scripts/check-doc-links.py` and `git diff --check -- docs/README.md specs/implementation/progress.md`. No remote, network, cluster, staging, index mutation, or publishing action.

## PHASE 15 — broker and scheduled CronJob local regression gates (2026-12-19)

Executor: QA engineer (middle). After the broker-binding and scheduled-CronJob render additions, ran the requested repository-local gates.

- `make validate`: PASS. `unittest discover -s tests -v` ran 209 tests: 207 passed and 2 DNS runtime tests were skipped because `HELM` and `COREDNS` were not configured. `scripts/check-doc-links.py` passed for 86 Markdown files (local-only); `sync-common.py --check` passed; `update-gateway-crds.py --check` passed (`Pinned Gateway API / Envoy CRDs verified`).
- `make render`: PASS — `tests/render.py` reported `Offline renders passed`.
- Original index preserved: `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`. Progress update is unstaged.
- Gate limits: these checks provide unit/contract/schema and offline Helm render evidence only. They do not establish Kubernetes API acceptance, CronJob controller timing or workload execution, live broker discovery/connectivity, credentials or TLS, persistence, or recovery. The two optional DNS runtime tests were skipped; no live runtime, cluster, remote/staging environment, or network gate was exercised.
- No network, cluster, dependency resolution, staging, index mutation, commit, or publishing action was performed.

## PHASE 03/07 — scheduled Job public render example (2026-12-19)

Executor: software-engineer (middle). Added public `examples/05-scheduled-job/` using the existing `applications.cronJobs` interface, catalog entry and deterministic offline Helm regression. The regression asserts the CronJob schedule, concurrency/deadline fields, Job retry setting, and Pod restart/grace/image settings. No chart interface or runtime behavior was changed; the example image and schedule are illustrative placeholders.

Exact evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_scheduled_job_example_renders_schedule_and_job_pod_settings -v` PASS (1/1; local Helm render); `python3 scripts/check-doc-links.py` PASS (86 Markdown files; local-only); `git diff --check` PASS; `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`. This is render-only schema and manifest evidence, not cluster API acceptance, controller timing, image availability, or workload execution. No network, runtime, staging, index mutation, commit, or publishing action.

## PHASE 09 — TASK-09.03 broker binding evidence (2026-12-19)

Executor: software-engineer (middle). Added a focused offline contract that renders the existing `tests/fixtures/kafka.yaml` and `tests/fixtures/rabbitmq.yaml` through their indexed instance charts, verifies the fixture-named custom resources in `platform-ci-data`, and independently renders an application Deployment bound to illustrative broker addresses with passwords referenced only by existing Secret names/keys. The application render is asserted not to create Kafka/RabbitMQ resources. Updated each broker chart README to distinguish independent/existing broker binding from managed operator-instance rendering and state TLS, credentials, connectivity, data and recovery evidence limits. No broker installation, provisioning, runtime execution, API, fixture change or dependency change.

Exact validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_existing_and_managed_broker_bindings_are_separate -v` passed 1/1; both instance charts and the applications chart rendered locally with Helm. `git diff --check -- charts/instances/kafka/v4/README.md charts/instances/rabbitmq/v0/README.md tests/test_documentation.py specs/implementation/progress.md` passed. This proves render/schema contracts only; the illustrative endpoints are not live service discovery. It does not verify Secret presence or authority, TLS negotiation, operator/CRD installation or reconciliation, broker accessibility, send/receive, persistence across restart, or recovery. `git write-tree` remains the pre-existing staged index tree; no network, cluster, staging, commit or publishing action.

## PHASE 15 — object-storage offline validation rerun (2026-12-19)

Executor: QA engineer (middle). After the object-storage ownership-separation documentation and test changes, reran the requested local gates.

- `make validate`: PASS. `unittest discover -s tests -v` ran 207 tests: 205 passed and 2 DNS runtime tests were skipped because `HELM` and `COREDNS` were not configured. Documentation links passed for 85 Markdown files; `sync-common.py --check` passed; `update-gateway-crds.py --check` passed (`Pinned Gateway API / Envoy CRDs verified`).
- `make render`: PASS — `tests/render.py` reported `Offline renders passed`.
- Index preservation: `git write-tree` reports `4792dac891f86942aa643979c41a70c63c89350d`, the original recorded index tree. The progress update is unstaged. No cluster, remote/staging environment, network, dependency resolution, staging, commit, or publishing action was performed.
- Concrete remaining priorities: TASK-00.04 remote/hosting validation and independent locked-dependency/archive integrity verification in an authorized CI/release environment; Phase 13 actual isolated recovery/upgrade/failover execution in its run-owned disposable Kubernetes CI lane; Phase 14 chart-quality review remains partial/open. These gates are not evidenced by local validation/rendering. The two optional DNS runtime tests also remain unexecuted without their configured inputs.

## PHASE 09 — TASK-09.05 external and managed object bucket separation (2026-12-19)

Executor: software-engineer (middle). Added a focused offline scenario grounding the separation in the existing application and object-storage schemas/templates: application configuration can refer to an externally managed bucket identifier without rendering an ObjectBucketClaim, while the object-storage chart independently renders its schema-defined managed claim in a separate namespace. The scenario asserts actual Helm output, claim naming/default generated name, storage class, and existing Helm keep / Argo CD confirmation annotations. README now records the two ownership paths and the safeguard's limited meaning. No new API, provisioning, application integration, or lifecycle automation was introduced.

Exact validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_application_lifecycle_is_separate_from_external_and_managed_buckets -v` PASS (1/1; local Helm rendered both charts); `git diff --check -- charts/capabilities/object-storage/v0/README.md tests/test_documentation.py specs/implementation/progress.md` PASS; `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`. This is local schema validation and Helm rendering only; it does not verify ObjectBucketClaim API availability/acceptance, provisioner operation, actual bucket creation/deletion, credentials, application connectivity, or lifecycle/reclaim behavior in a cluster. No cluster, network, dependency resolution, installation, index mutation, staging, commit, or publishing.

## PHASE 09 — TASK-09.04 storage/PVC binding separation (2026-12-19)

Executor: software-engineer (middle). Documented that application Pods refer to an independently existing PVC by claim name; the application does not infer a StorageClass or provider default from the storage capability. Clarified environment/provider-bound StorageClass parameters and the distinct deletion/reclaim risks, including that this chart's keep/prune protections do not manage application PVC data. Added an offline contract scenario that Helm-renders an application Deployment referencing `shared-data` and separately renders the storage chart's `fast-rwo` StorageClass with a synthetic CSI provisioner and Retain policy. Assertions verify each rendered contract independently and that neither chart output creates a PVC. This is render evidence only; it proves no PVC exists/binds, no provisioner works, and no persistence/reclaim behavior at runtime. No chart behavior, infrastructure, provider defaults, or runtime changes.

Exact validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_application_pvc_reference_is_independent_of_storage_class_defaults -v` passed 1/1 using local Helm; `python3 scripts/check-doc-links.py` passed for 85 Markdown files (local-only); `git diff --check -- charts/capabilities/storage/v1/README.md tests/test_documentation.py specs/implementation/progress.md` passed. Staged index tree remains `4792dac891f86942aa643979c41a70c63c89350d`; no staging/index mutation, network, cluster, dependency resolution, installation, or publishing.

## PHASE 15 — partial offline gate rerun (2026-12-19)

Executor: QA engineer (middle). Following the latest private application routing, application/autoscaling composition, and Helm/Argo CD/Flux delivery parity changes, ran the requested local gates.

- `make validate`: PASS. `unittest discover -s tests -v` ran 205 tests: 203 passed and 2 DNS runtime tests were skipped because `HELM` and `COREDNS` were not configured. The local documentation link scan passed for 85 Markdown files; `sync-common.py --check` passed; `update-gateway-crds.py --check` passed (`Pinned Gateway API / Envoy CRDs verified`).
- `make render`: PASS — `tests/render.py` reported `Offline renders passed`.
- Runtime gate: NOT RUN / NOT VERIFIED. These commands exercise automated local unit, contract, schema, and offline Helm render checks; they do not establish controller behavior, live DNS/routing, autoscaling, GitOps reconciliation, API-server acceptance, or cluster/runtime readiness. No live cluster or network action was performed.
- Index preservation: staged index tree remains `4792dac891f86942aa643979c41a70c63c89350d` (`git write-tree`). Progress update is unstaged; no staging, commit, dependency resolution, or publication was performed.

## PHASE 08 — TASK-08.03 private application route evidence (2026-12-19)

Executor: software-engineer (middle). Added an offline contract test that first renders the existing first-HTTP application and obtains its actual Service name/port, then renders the existing networking chart with a private route targeting those exact values, `routing.publicEnabled: false`, and the public Gateway disabled. Assertions verify the HTTPRoute parent is the private Gateway, backendRef matches the actual Service and port, and no public Gateway or HTTP redirect route is emitted. Added a concise networking README values snippet; its generated Service-name placeholder must be replaced with output from the application render. No chart behavior, policy, infrastructure, or runtime interface changed.

Validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_existing_private_route_targets_rendered_application_service -v` passed 1/1 using local Helm and offline chart inputs. This proves render-time object wiring and absence of public route resources in this fixture only; it does not prove controller attachment, external reachability, DNS, authentication, or application readiness. Documentation link scan and `git diff --check` are pending in this task result. No network, cluster, staging, dependency resolution, staging-index mutation, commit, or publication.

## PHASE 10 — TASK-10.03 application/autoscaling composition (2026-12-19)

Executor: software-engineer (middle). Added `docs/application-autoscaling.md` as a public guide slice composing the existing applications Deployment capability with the existing autoscaling ScaledObject capability. The documented target is the Deployment `metadata.name` emitted by the applications renderer, not an assumed app key; the guide describes fixed/manual versus KEDA replica ownership, min/max bounds, competing replica writers, conflict-detection limitations, separate KEDA operator dependency, disable/removal uncertainty, and offline/runtime evidence limits. Added `DocumentationContracts.test_application_autoscaling_uses_rendered_deployment_identity`, which offline-renders applications, extracts actual Deployment name and namespace, feeds the actual name into autoscaling values, and verifies the rendered ScaledObject target and namespace match.

Exact validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_documentation.DocumentationContracts.test_application_autoscaling_uses_rendered_deployment_identity -v` passed 1/1; `python3 scripts/check-doc-links.py` passed for 85 Markdown files; `git diff --check -- docs/application-autoscaling.md tests/test_documentation.py specs/implementation/progress.md` passed. This is render-only evidence, not CRD/operator availability or scaling/runtime verification. No chart index change, live cluster, publication, dependency resolution, staging, or commit.

## PHASE 12 — TASK-12.02 portable app renderer parity (2026-12-19)

Executor: software-engineer (middle). Added an offline regression to `tests/test_documentation.py` using the published portable application's `base-values.yaml` plus `environment-a.yaml` as the application values. The test renders these values directly with the applications chart, embeds the same values in existing mixed-topology Argo and Flux inputs and renders the existing platform-apps chart, extracts Argo `spec.source.helm.values` and Flux `spec.values`, verifies exact equality with the source values, and renders each extracted map through the applications chart. All three resulting Kubernetes document sets compare equal. This verifies values/workload parity only; it does not demonstrate controller reconciliation, source retrieval, cluster resources, secret/PVC existence, scheduling, readiness, or runtime portability.

Exact validation: `python3 -m unittest tests.test_documentation.DocumentationContracts.test_portable_values_parity_across_helm_argocd_and_flux tests.test_documentation.DocumentationContracts.test_portable_application_renders_shared_base_with_environment_refs -v` passed 2/2. Offline local Helm only; no network, cluster, dependency, index, staging, commit, or publishing action. TASK-11.03 readiness documentation was already recorded complete in this progress file under PHASE 11 (operator checkpoints in `docs/lifecycle.md`; link scan and diff-check reported passing). No additional TASK-11.03 change made.

## PHASE 13 — runtime feasibility after independent review (2026-12-19)

Executor: devops-platform-engineer (senior). Decision: do not run the live recovery lane in this local session. The repository pins Helm v3.22.1, kind v0.33.0, and kubectl v1.35.10; only Helm is present locally and it is v3.19.0. `kind` and `kubectl` are unavailable on `PATH`, and the repository-local `.tools/bin` has no installed tools. The CI lane is a GitHub Actions `ubuntu-24.04` job, not this runtime: it requires the current Actions run/attempt and matrix identity, a private `RUNNER_TEMP` kubeconfig, and its ownership marker. Those target variables and `KUBECONFIG` are unset here. The exact CI tool installer was not run because it downloads executables and writes them into the checkout by default; no host install, network fetch, workflow dispatch, push, cluster, SQL, or ambient-context access was attempted.

Rootless Podman (crun) and Docker are available, but this only establishes that rootless container runtimes exist; no approved kind-compatible disposable profile was verified that would run the three-node pinned kind stack and PostgreSQL recovery without runtime-socket exposure or privilege expansion. Thus current evidence does not meet the requested isolation/privilege boundary. Required runtime pins also cannot be met locally. No live cleanup result is claimed.

Smaller safe check: with `KUBECONFIG` and `KIND_EXPERIMENTAL_PROVIDER` unset, `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery tests.test_provider_selection -v` passed 25/25 mocked/offline tests. `bash -n tests/e2e-kind.sh scripts/ci-install-tools.sh` passed. The recovery tests verify wrong kubeconfig identity stops before kubectl/Helm/SQL and assert identity-gated cleanup ordering in workflow source; they do not execute kind, database operations, or deletion. The workflow cleanup has no post-delete cluster-absence assertion, so actual deletion is unverified. `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`; no staging/index mutation was made.

## PHASE 13 — QA ownership and kubeconfig binding fixes (2026-12-18)

Executor: devops-platform-engineer (senior). Supersedes the prior static `platform-ci` cluster and marker-only cleanup description. The Kubernetes CI job now derives the kind cluster, dedicated kubeconfig, owner marker, recovery namespace, PostgreSQL Cluster/release, and SQL database names from the GitHub run/attempt plus sanitized Kubernetes matrix version. It checks the run-scoped cluster name is absent before creation and creates no ownership marker until kind creation succeeds and the dedicated kubeconfig is independently compared with `kind get kubeconfig --name <run-cluster>`. The comparison checks the one expected context, cluster/user identities, API server, CA, client certificate and key in memory without logging credentials. The workflow aliases the verified context for existing CI steps, re-verifies it, and only then writes the `owned` marker. Cleanup requires that post-verification marker and repeats the independent kind/kubeconfig identity check before deleting; a failed create or identity mismatch cannot authorize deletion. If creation partially succeeds without verified identity, cleanup deliberately skips deletion and relies on the disposable hosted-runner teardown.

Recovery ownership checks bind to the same run/matrix cluster and dedicated kubeconfig before any Kubernetes resource writes. The offline mismatch regression changes the dedicated kubeconfig API endpoint while the independent kind-generated identity remains unchanged and proves the helper stops before any kubectl, Helm, or SQL command. Existing negative checks also cover wrong context/namespace/Cluster/run marker, ambient kubeconfig, and pre-existing SQL database names.

Verification: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery -v` passed 11/11 mocked recovery tests; `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_provider_selection -v` passed 14/14. Python syntax compilation, Kubernetes-job `bash -n` checks, workflow YAML parsing, `git diff --check`, and the touched-file whitespace/final-newline scan passed. No live cluster or SQL action, staging/index mutation, commit, or publication was performed. Remaining runtime gap: the GitHub kind-create, `kind get kubeconfig`, context-alias, cleanup, Helm, PVC, and recovery flow was not run against the pinned CI runtime; the failed-identity path intentionally leaves any unverified partial cluster for disposable runner teardown. Context7 lookup for the kind kubeconfig command was unavailable due quota, so its runtime behavior is not verified here.

## PHASE 13 — run-owned logical recovery in Kubernetes CI (2026-12-18)

Executor: devops-platform-engineer (senior). Added an opt-in logical recovery step under the existing `databases` CI runtime condition, after the byte-pinned CloudNativePG operator and PostgreSQL fixture are ready. The job now allocates a unique `RUNNER_TEMP` kubeconfig and ownership marker, checks for a pre-existing `platform-ci` kind cluster before creation, creates the cluster with the explicit kubeconfig, and deletes it only when the marker proves this job created it. Kubernetes, Helm, the existing failover smoke, and recovery use the dedicated kubeconfig; recovery additionally verifies the exact CI run/attempt, marker, kind cluster list, sole kubeconfig context, default `standard` StorageClass/provisioner, CNPG CRD/operator readiness, and absence of its run-scoped namespace before creating resources.

The recovery helper is a test-only module with no CLI entry point. It derives unique namespace, Cluster/release, and PostgreSQL database names from the GitHub run/attempt, applies the fixed synthetic PostgreSQL fixture with an owner label, waits for the Cluster and both PVCs, verifies namespace/Cluster/primary-pod ownership, and checks both generated database names are absent before SQL writes. The custom-format dump remains in memory and restore targets a separate run-owned synthetic database. Existing failover smoke calls now require the same job kubeconfig, run identity, and owner marker with fixed namespace/Cluster names.

Offline verification: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery -v` passed 10/10 mocked safety/correctness tests; `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_provider_selection -v` passed 14/14. Python syntax compilation, CI workflow YAML parsing, `git diff --check`, and the touched-file whitespace/final-newline scan passed. No live cluster, SQL, host install, staging, index mutation, commit, or publication was performed. Remaining runtime gap: the actual GitHub kind/Helm/PVC/readiness/logical-restore path has not been executed; it remains to be verified by the opt-in database CI lane.

## PHASE 09/13 — PostgreSQL CI operator bootstrap regression (2026-12-18)

Executor: devops-platform-engineer (middle). Corrected the PostgreSQL runtime lane to install the existing `platform-apps` catalog CloudNativePG pin (`cloudnative-pg` 0.29.2) directly, rather than installing the controller-free local databases chart. CI validates the disabled catalog recipe against the approved source allowlist, pulls exactly the pinned version, requires exactly one chart archive, verifies SHA-256 `9df3f074ecaa8af10277ad155899470618ea9a565d7c7c48187bdc7887655964`, then installs that archive. The checksum was supplied as verified against the official index, GitHub release asset, and downloaded bytes; signature verification was not performed. All operator install/wait checks use explicit `kind-platform-ci` context. Added an offline workflow regression asserting catalog/source/version, approved source validation, checksum-before-install ordering, explicit context, and no databases-chart bootstrap.

Validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_provider_selection -v` passed 14/14; `git diff --check -- .github/workflows/ci.yaml tests/test_provider_selection.py specs/implementation/progress.md` passed. No cluster, staging, publishing, or commit action performed.

## PHASE 13 — run-owned recovery path feasibility (2026-12-18)

Executor: devops-platform-engineer (senior). Rechecked the newly authorized separate-path option against the exact repository CI bootstrap and fixed fixture. The CI runtime uses the existing CloudNativePG 0.29.2 pin and PostgreSQL instance chart; the fixture requires `storageClass: standard`. The earlier conclusion that kind/CI did not provide that class or a provisioner is superseded by the source-level verification below: pinned kind v0.33.0 installs the default class during normal cluster creation. The remaining recovery blocker is the static CI target and lack of recovery-run ownership proof, not a missing StorageClass installer. No recovery path was added; `scripts/ci-postgres-recovery.py` remains fail-closed pending a reviewed, reproducible run-owned target.

## PHASE 13 — kind default StorageClass source verification (2026-12-18)

Executor: devops-platform-engineer (senior). Verified the exact repository runtime pins rather than inferring behavior from `ci/kind.yaml`: `ci/versions.conf` pins kind `v0.33.0`; `ci/matrix.json` pins Kubernetes 1.36 to `kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed`; `.github/workflows/ci.yaml` creates the CI cluster with that matrix image and `ci/kind.yaml`. The upstream [kind v0.33.0 release](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0) lists the same v1.36.4 image digest.

Upstream source confirms this is not supplied by `kind.yaml`: in [kind v0.33.0 cluster creation](https://github.com/kubernetes-sigs/kind/blob/v0.33.0/pkg/cluster/internal/create/create.go), ordinary Kubernetes setup schedules `installstorage.NewAction()`. The [install action](https://github.com/kubernetes-sigs/kind/blob/v0.33.0/pkg/cluster/internal/create/actions/installstorage/storage.go) applies `/kind/manifests/default-storage.yaml` when present; its fallback also defines a `standard` StorageClass annotated `storageclass.kubernetes.io/is-default-class: "true"`. The [v0.33.0 node-image source](https://github.com/kubernetes-sigs/kind/blob/v0.33.0/pkg/build/nodeimage/const_storage.go) defines the embedded manifest with a `standard` default StorageClass using `rancher.io/local-path`, plus the provisioner and helper images. Therefore the exact pinned kind creation path provides both the `standard` default class and its local-path provisioner by default; no additional storage installation is necessary for disposable CI. This corrects the prior storage-prerequisite statement. This is source/release evidence only; no cluster was created and runtime PVC binding was not tested.

Next safe recovery implementation option (intended executor: devops-platform-engineer, senior; no downstream session assigned): use a dedicated run-owned recovery harness based on the isolation mechanics in `tests/e2e-kind.sh`, not the static `platform-ci` name/context or fixed `platform-ci-data/ci-postgres` target. Keep the pinned kind/node inputs, private temporary kubeconfig, and internally generated unique cluster, namespace, and PostgreSQL resource names; reuse the already reviewed CloudNativePG 0.29.2 source/checksum and the PostgreSQL instance chart. Before exercising backup/restore, assert the run's `standard` class/default annotation and local-path provisioner, then wait for the run-owned PVC to bind. Limit the `standard`/local-path storage use to disposable CI data and cleanup to that unique cluster and its namespace. Keep `scripts/ci-postgres-recovery.py` fail-closed until this ownership-bound path and its negative target-isolation tests are implemented and reviewed; no installation, cluster, or recovery execution was performed for this verification.

Context7 library resolution was attempted but returned a quota error; the conclusion above is based on the exact pinned upstream kind release and source, not a secondary summary.

Validation: `python3 scripts/check-doc-links.py` passed for 84 Markdown files (local-only); progress formatting had a final newline and no trailing whitespace. `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`; `specs/implementation/progress.md` remains unstaged. No kind/kubectl invocation, cluster, installation, dependency resolution, or index mutation was performed; upstream source was read-only.

Offline safety validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery -v` passed 2 tests, including 6 rejected context/namespace/cluster/kubeconfig/run-id override subcases. Mock `kubectl`, `kind`, `helm`, `psql`, `pg_dump`, and `pg_restore` executables were not invoked despite ambient and claimed run-owned kubeconfig environment values. Script syntax and whitespace/final-newline scans passed. Context7 resolution for a prospective new Kubernetes local-volume API returned a quota error; no new API was adopted. No SQL, live cluster action, host install, staging, index mutation, commit, or publishing was performed.

## PHASE 13 — PGREC run-owned harness feasibility review (2026-12-18)

Executor: devops-platform-engineer (senior). Rechecked whether recovery can be attached directly to the existing disposable kind harness and fixed fixture. `tests/e2e-kind.sh` creates a unique kind cluster and dedicated kubeconfig but installs only the first-HTTP application; it does not install a PostgreSQL operator or PostgreSQL cluster. `tests/fixtures/postgresql.yaml` targets fixed `platform-ci-data/ci-postgres`; the database capability chart has no CloudNativePG controller, and the PostgreSQL instance chart renders operator custom resources only. Direct attachment therefore requires a new operator-bootstrap/runtime path rather than wiring recovery into the existing harness and fixture. Kept recovery fail-closed; no ambient kubeconfig or free target override is enabled.

Mocked offline validation: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery -v` passed 2 tests, including 6 rejected target/harness-option subcases. The test process provides mock `kubectl`, `kind`, `helm`, `psql`, `pg_dump`, and `pg_restore` executables, an ambient `KUBECONFIG`, and claimed run/kubeconfig environment values; no mock tool was invoked. No SQL or live cluster action; no staging, index mutation, commit, or publishing.

## PHASE 13 — PGREC-001/002 recovery target isolation (2026-12-18)

Executor: devops-platform-engineer (senior). Review confirmed the prior context-name check relied on ambient kubeconfig resolution and allowed caller-selected namespace and PostgreSQL Cluster names; neither the static `kind-platform-ci` alias nor fixture defaults proved target ownership. No recovery-specific run-scoped disposable harness is integrated: the CI PostgreSQL job uses shared/static target names, while `tests/e2e-kind.sh` is a separate HTTP-only harness. The safe fallback is applied: `scripts/ci-postgres-recovery.py` now has no kubectl/SQL execution path, always fails closed with a run-scoped ownership requirement, and accepts no context, namespace, or cluster options. Recovery execution remains unavailable until harness integration proves ownership.

Offline negative safety checks: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_postgres_recovery -v` passed 2 tests (including 4 context/namespace/cluster override subcases). Default invocation with an ambient `KUBECONFIG` exits 2 with the disabled-harness reason; each override attempt exits 2 as an unrecognized argument; the fake `kubectl` marker remains absent in all cases. Syntax-only `compile()` check passed; trailing-whitespace/final-newline scan passed for the script, test, and progress log. No SQL, kubectl/cluster, staging, index mutation, commit, or publishing was performed.

## PHASE 13 — TASK-13.02 initial logical recovery draft (superseded, 2026-12-18)

An initial explicitly invoked dump/restore script used a context-name allowlist and fixed fixture defaults. Those were not sufficient ownership controls: the context name resolved through ambient kubeconfig, and namespace/Cluster values were caller-overridable. The script's execution path was removed under PGREC-001/002; do not treat the initial draft as runnable or recovery evidence. It did not perform Barman/object-storage, scheduled backup, cluster disaster recovery, or production recovery validation.

## PHASE 07/15 — TASK-05.04 latest harness and offline validation review (2026-12-18)

Executor: QA engineer (middle). Independently reviewed `tests/e2e-kind.sh` and `tests/test_e2e_kind.py` without invoking a cluster. Fail-closed checks reject missing/mutable/malformed image references and missing/implicit runtime selection before cluster creation; require existing pinned kind/kubectl/Helm CLIs; isolate kubeconfig and Helm homes; check unique cluster name; bound readiness/diagnostics; and scope cleanup to the generated namespace/cluster. The three deterministic preflight tests pass. No harness run proceeded past safe preflight in this review.

Validation evidence: `make validate` PASS. `unittest discover -s tests -v`: 188 tests run, 186 passed, 2 DNS runtime tests skipped because `HELM` and `COREDNS` were not configured. Documentation link scan passed for 84 Markdown files (local only); `sync-common.py --check` passed; `update-gateway-crds.py --check` passed (`Pinned Gateway API / Envoy CRDs verified`).

QA finding addressed: the harness now distinguishes the caller-requested immutable image in the live Deployment/Pod spec from the runtime-reported Pod `imageID`; a digest-shaped `imageID` alone is not equivalence evidence. By default it reports runtime digest as an observation only. Optional `HTTP_TEST_RUNTIME_DIGEST` is independently caller-supplied and compared exactly against digest tokens parsed from `imageID`; documentation explicitly warns not to derive it from the requested image or equate an OCI index digest with a platform-specific runtime imageID. Offline regressions cover matching and mismatch. No live image pull, rollout, HTTP request, or cleanup was exercised; no cluster, network, staging environment, install, or index mutation was attempted.

## PHASE 05/15 — TASK-05.04 scoped render verification (2026-12-18)

Executor: QA engineer (middle). Independently verified the targeted-render regression: `tests.test_render_scope.TargetedRenderScope.test_applications_bundle_can_be_empty_but_other_charts_stay_required` passes and asserts that empty applications bundle entries are tolerated while non-applications entries retain required rendering. `tests.test_render_scope.TargetedRenderScope.test_full_api_corpus_rejects_missing_example_resource` also passes, confirming the required first-HTTP resources are still asserted rather than bypassed.

Validation: `make validate` ran 184 unit tests: 182 passed and 2 DNS runtime tests were skipped because `HELM` and `COREDNS` were not configured. The command then FAILED in `scripts/check-doc-links.py`: `specs/implementation/progress.md:26: missing file: corpus`. This is a progress-log path parsing/link-check failure, not a unit-test failure; validate is not green. `make render` passed: `Offline renders passed`. `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`; no staging/index change, cluster, network, or commit.

Remaining gates: correct/review the existing progress-log `corpus` false-positive and rerun `make validate`; no live cluster/runtime or remote/network qualification was attempted or implied.

## PHASE 05/15 — TASK-05.04 applications targeted-render regression (2026-12-18)

Executor: software engineer (middle). Fixed `tests/render.py` targeted rendering so `applications` entries in bundle configurations are allowed to produce no resources and are recorded through the existing known-empty inventory path. The first rerun showed this applies not only to `bundle-shared` but also `bundle-workload`: these inputs enable the chart without configuring any workload. This exception is limited to applications bundle entries; concrete selected fixtures still use `required=True`, and other chart bundle entries remain strict. Added regression coverage for empty applications bundle entries and strict non-applications bundle rendering.

Validation: `python3 -m unittest tests.test_render_scope -v` passed 7/7. Actual targeted render command for the exact `applications` root (`--minor 1.36 --targets-json ...`) passed: `Targeted chart renders passed (1 roots, strict corpus=/tmp/k8s-platform-render-fix/render/1.36)`, generating strict known-empty and known-unvalidated inventories in `/tmp`. `git diff --check -- tests/render.py tests/test_render_scope.py specs/implementation/progress.md` passed. `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`; no staging, commit, index change, production, network, staging-environment, or cluster action.

## PHASE 05 — TASK-05.XX first HTTP example API-corpus regression (2026-12-18)

Executor: QA engineer (middle). Inspected `tests/render.py` and the native harness `tests/envtest/run.sh` / `tests/envtest/main.go`: Helm output becomes envtest input only when written into the 1.36 render directory consumed by the harness. Added the existing first-HTTP example values to the applications targeted-render fixture map, with a Deployment/Service pair assertion, and explicitly rendered/asserted it in the full 1.36 corpus. Extracted the full-corpus call into `render_first_http_corpus` and added deterministic unit checks for inclusion arguments and missing-resource rejection. No new test interface or dependency.

Validation: `python3 -m unittest tests.test_render_scope -v` passed 6/6, including a deterministic assertion that the full-corpus helper renders the real example values as Kubernetes 1.36 applications input under the envtest corpus filename and rejects a missing Service. Prior actual render evidence: `python3 tests/render.py --minor 1.36 --quick` passed (`Offline renders passed`); inspected `build/render/1.36/first-http-application-api-corpus.yaml` and verified exactly a Service and Deployment sharing the generated release-scoped name. `git diff --check -- tests/render.py tests/test_render_scope.py` passed; `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`. Native envtest was not feasible in this turn: host Go is 1.26.9, while `run.sh --native` requires exactly 1.26.12; container execution also requires a cached pinned Go image (`--pull=never`) and then downloads the locked envtest asset, and no asset/image availability was established. No downloads were executed. Evidence proves deterministic corpus inclusion plus a prior real Helm render, not envtest API-server validation. No cluster, staging environment, host install, index mutation, commit, or publication.

## PHASE 05/15 — TASK-05.04 rootless Kubernetes API-server gate follow-up (2026-12-18)

Executor: devops-platform-engineer (senior). This follow-up supersedes the earlier availability note above: the host `--native` Go mode remains unavailable (`go1.26.9`, while `tests/envtest/run.sh --native` requires exactly `go1.26.12`), but the repository-pinned rootless container path was available. No host installation was attempted.

Sandbox and supply-chain evidence: `podman info --format '{{.Host.Security.Rootless}} {{.Host.Arch}}'` returned `true amd64`. Cached runner images were inspected against the script's exact references: Go `docker.io/library/golang:1.26.12-bookworm@sha256:e3f6547f673c938b5f12db74f18a76c619f4c424cdd2939a56fd8b49d18e169c` and Python `docker.io/library/python:3.11.18-slim-bookworm@sha256:0f6686ddd2ccdb042d2b5b15f1cc6f015b2fdf5dc159fcccd9d4ad9d70904898`. The rootless container probe reported uid 1000, `CapEff=0`, `CapPrm=0`, `NoNewPrivs=1`. `go mod verify` and `go test -mod=readonly ./...` passed in the pinned Go image. The asset downloader reported envtest 1.36.0, SHA-256 `d84f910bcefa3f6ab0205a49a7255672150c73b14bca3c36ac627db65040edf0`, and verified `etcd`, `kube-apiserver`, and `kubectl`. The exact-version advisory fallback queried all 49 module/version rows in `tests/envtest/go.mod` against `https://api.osv.dev/v1/querybatch` at 2026-12-18T17:26:35Z; 49 responses, zero OSV matches (not a claim of database completeness). The preinstalled `govulncheck -test ./...` could not provide a scan: its binary is built with Go 1.25.7 and reports that Go 1.26 source packages cannot be parsed by its Go 1.25 source-processing packages.

Render/API commands and outcomes:

1. `python3 tests/render.py --minor 1.36 --quick` → `Offline renders passed`; the output included `first-http-application-api-corpus.yaml` (one Service and one Deployment).
2. Initial `bash tests/envtest/run.sh --render-dir /vscode/workspace/GITHUB/k8s-platform/build/render/1.36` completed Go tests and asset verification, then stopped before starting the API server: `known-empty fixture is missing from corpus: bundle-minimal-single-node-secrets.yaml`. The quick corpus is not the complete default `known-empty-fixtures.json` inventory.
3. The targeted-render attempt `python3 tests/render.py --minor 1.36 --targets-json '[{"name":"applications","line":"","path":"charts/capabilities/applications/v0"}]' --output-root /tmp/k8s-platform-first-app-envtest.eyjytRf4/render --known-empty-output /tmp/k8s-platform-first-app-envtest.eyjytRf4/known-empty-fixtures.json --known-unvalidated-output /tmp/k8s-platform-first-app-envtest.eyjytRf4/known-unvalidated.json` failed with `AssertionError: applications/bundle-shared rendered no resources`; this is a targeted-render helper limitation, not an API-server rejection.
4. Generated scoped inventories with this command: `python3 -c 'import json,runpy; from pathlib import Path; import yaml; corpus=Path("build/render/1.36"); full=json.loads(Path("tests/envtest/known-empty-fixtures.json").read_text(encoding="utf-8")); empty={name:value for name,value in full.items() if (corpus/name).is_file() and not any(doc for doc in yaml.safe_load_all((corpus/name).read_text(encoding="utf-8")))}; unvalidated=runpy.run_path("tests/render.py",run_name="render_helpers")["targeted_unvalidated_inventory"](corpus); temp=Path("/tmp/k8s-platform-first-app-envtest.eyjytRf4"); (temp/"known-empty-fixtures.json").write_text(json.dumps(empty,sort_keys=True,indent=2)+"\n",encoding="utf-8"); (temp/"known-unvalidated.json").write_text(json.dumps(unvalidated,sort_keys=True,indent=2)+"\n",encoding="utf-8"); print("quick_corpus_yamls="+str(len(list(corpus.glob("*.yaml"))))+" scoped_empty="+str(len(empty))+" scoped_unvalidated_gvks="+str(len(unvalidated)))'` → `quick_corpus_yamls=23 scoped_empty=7 scoped_unvalidated_gvks=7`.
5. Ran `bash tests/envtest/run.sh --render-dir /vscode/workspace/GITHUB/k8s-platform/build/render/1.36 --known-empty /tmp/k8s-platform-first-app-envtest.eyjytRf4/known-empty-fixtures.json --known-unvalidated /tmp/k8s-platform-first-app-envtest.eyjytRf4/known-unvalidated.json` → exit 0. Envtest 1.36.0 started as a fresh API server in the rootless internal/no-egress network; output: `fixtures=16 empty=7 objects=152 crds_available=25 crds_registered=6`, `strict_dry_runs=136 rejected=0`, and `result=partial unvalidated_objects=16 unvalidated_kinds=7`. Both first-application resources (`v1/Service`, `apps/v1/Deployment`) were accepted by strict server-side dry-run; no rejection or unvalidated record was reported for them.

The partial result is bounded by the 7 inventoried custom GVKs (including Argo Application, OpenTelemetryCollector, ExternalSecret/SecretStore, Cluster, and SealedSecret) whose CRDs are not vendored/locked for this corpus. Upgrade path: add reviewed, version-pinned CRD schemas to the repository's existing input boundary and refresh the unvalidated inventory before claiming full schema coverage. The temporary inventory directory and runner scratch/network were cleaned. No production kubeconfig, external/customer cluster, host install, repo source change, staging, index/ref change, commit, or publication occurred; `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`.

## PHASE 10 — TASK-10.02 application-to-external OTLP example (2026-12-18)

Executor: platform-engineer (middle). Added a public offline example using the existing `applications.deployments` values contract and ordinary application SDK environment configuration for an external OTLP/HTTP protobuf endpoint. Authentication is a reference to an existing Secret; no secret values, collector dependency, new chart option, or dependency was added. The example explicitly states that generated bindings/collector configuration are optional and that the protocol does not mandate a backend. It is an application integration example, not collector provisioning or proof of export.

Validation/evidence: `python3 -m unittest tests.test_documentation -v` passed 6/6, including Helm schema/render coverage and assertions for endpoint/protocol/Secret reference and absence of collector/backend coupling. `python3 scripts/check-doc-links.py` passed for 84 Markdown files (local only); `git diff --check` passed. Offline Helm render validates schema and generated Deployment env/Secret reference only; external TLS trust, egress, receiver compatibility, SDK instrumentation, image behavior, credential presence, and signal delivery remain runtime/environment gaps. No cluster or external receiver contacted. `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`; no staging performed.

## PHASE 14 — TASK-14.01–14.03 documentation increment (2026-12-18)

Executor: technical-writer (middle). Added [production readiness and environments](../14-production-readiness.md) and linked it from the preserved specification index.

| Task | Status | Result |
| --- | --- | --- |
| TASK-14.01 | Complete (documentation scope) | Added local, existing-cluster, single-node, bare-metal, k0s, managed, multi-node and production-reference profiles; explicitly leaves unsupported combinations unverified and avoids invented sizing. |
| TASK-14.02 | Complete (tier guidance; support not claimed) | Described six restricted-network tiers and required dependency/image inventories, registry/mirror preparation, integrity and unexpected-egress evidence. Fully disconnected support remains unverified/not claimed. |
| TASK-14.03 | Complete (checklist guidance) | Added infrastructure, capacity, availability, networking, storage, identity/MFA/RBAC/isolation, secrets, observability, recovery, upgrade, incident, release, ownership and service-risk checks; separated automated checks, installation-owner checks and organizational decisions. |

Validation: `python3 scripts/check-doc-links.py` and `git diff --check -- specs/README.md specs/14-production-readiness.md specs/implementation/progress.md`. This is documentation acceptance only; it does not qualify an environment, network tier or production deployment. No specification-index rows were removed; no live environment, network installation, cluster or publishing action was performed.

## PHASE 14 — TASK-14.04 chart review inventory (2026-12-18)

Status: partial/open. Added [indexed chart quality review](../chart-quality-review.md) as a source-documentation inventory of all 24 roots from `scripts/chart_paths.py --list`. Recorded actual artifact gaps (none has chart-local tests; only 9 have Chart.lock), root-specific lifecycle/dependency evidence gaps, and limits of the presence-only scan. All roots currently have Chart.yaml, values.yaml, values.schema.json, README.md and templates; presence is not a semantic quality pass. Centralized test coverage exists for selected contracts but is not mapped against all criteria for each root. Exact supported-version/prerequisite/security/lifecycle/portability claims and install/update/removal behavior still need criterion-level source/test review. No deviation is marked resolved and no runtime evidence is claimed.

Validation: `python3 scripts/chart_paths.py --list` enumerated 24 roots; `python3 scripts/check-doc-links.py` passed for 82 Markdown files (local-only); `git diff --check` run for the review and progress files. No index change, network, dependency resolution, cluster, install, or runtime action. Phase 14 chart Definition of Done remains open.

## PHASE 14 — TASK-14.04 criterion evidence register (2026-12-19)

Executor: technical-writer (middle). Extended [indexed chart quality review](../chart-quality-review.md) with one evidence row for each of the 24 indexed roots. Each row links the chart README/schema source and names the most relevant existing centralized test or render/CI harness where one exists; the bounded result and residual deviation are stated separately. Added a cross-cutting disposition clarifying that README/schema presence is not semantic qualification, centralized render/mock checks are not runtime evidence, and chart-local test absence is a repository organization deviation rather than a pass. Existing index was preserved. No additional chart behavior was changed because no source-documentation defect was evidenced by the criterion mapping.

Validation: `python3 scripts/chart_paths.py --list` enumerated 24 roots; `python3 scripts/check-doc-links.py` passed for 85 Markdown files (local-only); `git diff --check -- specs/chart-quality-review.md specs/implementation/progress.md` passed. No runtime verification is claimed. No network, cluster, dependency resolution, installation, index change, commit or publishing action.

## Current offline integration verification (2026-12-18)

- Independent local integration rerun (2026-12-18): `make validate` PASS (177 tests run: 175 passed, 2 expected DNS runtime tests skipped because runtime inputs were not configured; documentation links passed for 83 Markdown files; common-contract sync and pinned Gateway API/Envoy CRD checks passed). `make render` PASS (`Offline renders passed`). GitOps smoke PASS: `bash tests/ci-gitops-generator.sh` and `bash tests/ci-platform-apps.sh` (including offline chart lint/render, topology, selection parity, exact pins and no-prune assertions). Candidate release checks PASS: `python3 scripts/platform-release.py --check --base HEAD`, `python3 scripts/platform-release.py --check --base origin/main`, and `python3 scripts/version-charts.py --base HEAD --check`.
- Independent applications adapter review: registry uses exact in-repository chart source identity and explicit opt-in; its projection is limited to clusterName/environment plus security/scheduling, excluding telemetry and credentials. Existing `app.values` overrides projection. This aligns with telemetry adapters' narrow allowlisted fields, reference-only secret handling, and explicit precedence. Applications chart keeps Kubernetes-native workload specs caller-owned; opt-in Deployment path activates existing user-namespace/runtime placement gates and release-scoped selectors. No new defect identified in this review; schema `spec` intentionally validates only object/nonempty shape, so Kubernetes API semantic validation remains outside Helm schema/render gates.
- Snapshot safety: staged index tree remained `4792dac891f86942aa643979c41a70c63c89350d` (`git write-tree`); no staging, commit, network, cluster, staging-environment, or publication action. Render and smoke temporary outputs were confined to local temporary paths. Pre-existing unrelated `tmpcharts-*` worktree directories were not changed by deliberate cleanup.
- Concrete next open gate: remote/hosting validation and dependency lock/archive integrity (TASK-00.04), which requires an authorized networked CI/release environment to verify the candidate against the actual remote base and independently resolve/rebuild locked dependencies. Keep publication and live cluster/runtime qualification gated; local results do not establish either.
- Platform readiness follow-up (2026-12-18): confirmed `helm` is available (`v3.19.0`); `kubectl` and `kind` are unavailable (`command -v` returned no paths). Docker and Podman clients and Go are present, but no host installation or runtime provisioning was attempted. Helm's configured cache/config locations are existing `/vscode` paths; no credentials or cache contents were inspected.
- Dependency readiness: the nine indexed Chart.lock files are present, but locks are resolution metadata, not prepared chart archives. The repository-wide `charts/**/charts/*.tgz` search found no dependency archives; the three existing untracked `tmpcharts-*` cache directories contain only seven archives across three charts (cloudnative-pg, cilium, gateway, helpers, clickstack, clickstack-operators), not the full locked dependency set. Those caches were left untouched. Thus prepared dependencies do not suffice to guarantee a real all-roots dependency build/lint/render offline. The shared all-roots command can attempt remote Helm repo/OCI dependency builds, so it was deliberately not run under the no-network constraint; no temp copy was needed because no safe existing fully prepared input set was identified.
- Runtime provisioning conclusion: a live disposable kind smoke cannot run with current tools because both `kind` and `kubectl` are absent. No host installs are authorized by this request, and none were attempted. The available container clients/Go do not by themselves establish that a pinned, reviewed, preloaded runtime image or a suitable ready container boundary is available; provisioning was not attempted. Runtime gate remains unverified, not passed.
- Checks performed for this follow-up: `helm version --short` → `v3.19.0+g3d8990f`; `helm env` (paths only); `command -v helm kubectl kind docker podman go python3`; inspected names of the three pre-existing tmpcharts directories; globbed for dependency archives and found none under chart `charts/` directories. No network, dependency resolution, cache mutation, host install, cluster, staging, or commit.
- `make validate`: PASS. `unittest` ran 173 tests: 171 passed, 2 expected DNS runtime tests skipped because `HELM` and `COREDNS` were not configured; documentation links passed for 81 Markdown files; common-contract sync and pinned Gateway API/Envoy CRD checks passed.
- `make render`: PASS — `tests/render.py` reported `Offline renders passed`.
- Release candidate checks: `python3 scripts/platform-release.py --check --base HEAD` and `python3 scripts/version-charts.py --base HEAD --check` both PASS (chart version graph consistent).
- Strict lock cleanliness gate: `bash scripts/check-locks.sh` FAILS as expected because 7 `Chart.lock` files differ from `HEAD`; this is the strict tree-cleanliness gate, not evidence that dependency resolution or digest recomputation failed. No lock regeneration or dependency build was run. Existing static lock checks are not a substitute for remote archive/digest verification.
- Outstanding task IDs / evidence: TASK-00.04 (remote/hosting validation, temporary archives and dependency lock verification); TASK-03.01/03.02/03.04 (planned example coverage); TASK-04.01/04.02 (full build-path inventory/consolidation); TASK-05.01/05.02/05.03/05.04 (suite classification, expanded contracts/examples/workflow checks and live kind smoke); TASK-07.02/07.04/07.05/07.06 (remaining application contract/lifecycle work); TASK-07.08 (live runtime portion); Phase 09 task scopes beyond example illustration; TASK-12.01/12.02 are offline-only and live portability evidence is outstanding. Hosted CI, cluster, network dependency resolution and publication were not exercised.
- No staging, dependency installation, production action, or publication was performed.

Status: OPEN (TASK-00.04 platform-release bootstrap stabilization implemented and validated; remaining network/hosting and temporary-artifact checks are still open)

## Task status

| Task | ID | Status | Evidence |
|------|-----|--------|----------|
| Study AGENTS.md | TASK-00.01 | complete | Read AGENTS.md (8 contributor rules) |
| Study README | TASK-00.01 | complete | README.md present at root |
| Study all active specifications | TASK-00.01 | complete | specs/00, 01, 02 present; specs/03–13 not yet created |
| Study ADR | TASK-00.01 | complete | docs/adr/ to be confirmed in baseline scan |
| Study directory structure | TASK-00.01 | complete | charts/, ci/, scripts/, tests/, build/, docs/, provisioning/, build/ |
| Enumerate all chart roots | TASK-00.01 | complete | 24 chart roots via `python3 scripts/chart_paths.py --list` |
| Enumerate all local dependencies | TASK-00.01 | complete | libraries/helpers/v0 referenced as file:// in locks |
| Enumerate external dependencies | TASK-00.01 | complete | oci://docker.io/envoyproxy, oci://quay.io/jetstack/charts, helm repos in Makefile |
| Determine existing versions and version lines | TASK-00.01 | complete | `python3 scripts/version-charts.py --base HEAD --check` passed |
| Study existing workflows | TASK-00.01 | complete | .github/workflows/ (ci.yaml, publish.yaml, observability.yaml, chart-publish.yaml added, bootstrap-locks.yaml deleted) |
| Study all build and test scripts | TASK-00.01 | complete | scripts/ audited; Makefile targets: validate, build, lock, render, refresh |
| Check list of modified, deleted, and new files | TASK-00.01 | complete | git status: D bootstrap-locks.yaml; A chart-publish.yaml, IMPLEMENTATION_PLAN.md; M ci.yaml, observability.yaml, publish.yaml, Makefile, README.md, CHANGELOG.md, many charts |
| Determine relationships between incomplete changes | TASK-00.01 | complete | 7 Chart.lock differences vs HEAD reported by check-locks.sh (expected dirty-tree gate); tmpcharts archives untracked |
| Check temporary tmpcharts-* directories | TASK-00.01 | complete | 6 untracked .tgz archives (see baseline.md) |
| Create baseline map | TASK-00.01 | complete | baseline.md |
| Determine presence/compatibility of environment tools | TASK-00.02 | complete | git 2.56.1, helm 3.19.0, python3 3.14.8, go 1.26.9, docker client present; kubectl/kind/kustomize absent |
| Compare with versions pinned in repository | TASK-00.02 | complete | No global pins file found for host tools; CI versions in ci/versions.conf |
| Run `make validate` | TASK-00.03 | complete | Coordinator executed: 147 total, 145 passed, 2 DNS skipped; sync-common/Gateway passed. NOT rerun in this session. |
| `python3 scripts/chart_paths.py --list` | TASK-00.03 | complete | PASSED — 24 chart roots listed |
| `python3 scripts/sync-common.py --check` | TASK-00.03 | complete | PASSED (EXIT: 0) |
| `python3 scripts/update-gateway-crds.py --check` | TASK-00.03 | complete | PASSED — "Pinned Gateway API / Envoy CRDs verified" (EXIT: 0) |
| `bash scripts/check-locks.sh` | TASK-00.03 | complete | EXIT: 1 — 7 Chart.lock differences vs HEAD reported; expected dirty-tree gate, does not by itself prove locks are stale or require regeneration |
| `python3 scripts/version-charts.py --base HEAD --check` | TASK-00.03 | complete | PASSED — "Chart version graph consistent" (EXIT: 0) |
| `python3 scripts/platform-release.py --check --base HEAD` | TASK-00.03 | complete | PASSED (EXIT: 0); current candidate 0.1.3 against HEAD 0.1.2 |
| Platform-release initial-history replay regression | TASK-00.04 | complete | `test_platform_release.py`: 12 passed; same-version source preparation is retained against the last released snapshot and must match the next exact patch transition |
| Platform-release local base checks | TASK-00.04 | complete | `platform-release.py --check --base HEAD`, `--base origin/main`, and `--check` all passed after the replay fix; origin/main is the local ref, not a fetched remote state |
| `python3 tests/render.py` | TASK-00.03 | complete | PASSED — "Offline renders passed" |
| `make build` / `make render` | TASK-00.03 | not run | Requires helm repo network access; deferred per "safe environment available" condition |
| Verify/complete ci-scope.py | TASK-00.04 | complete | Source reviewed; `test_ci_scope.py`: 22 passed |
| Verify/complete ci-chart-tests.py | TASK-00.04 | complete | Source reviewed; dependency build not run locally because it can resolve remote dependencies and write chart archives |
| Migration to tests/render.py | TASK-00.04 | complete | tests/render.py exists and passes ("Offline renders passed") |
| Publication workflows migration | TASK-00.04 | complete | Source review of ci.yaml, publish.yaml and chart-publish.yaml complete; no remote workflow or publish was run |
| Removal of old bootstrap-locks.yaml references | TASK-00.04 | complete | .github/workflows/bootstrap-locks.yaml deleted (git status D) |
| Common contract migration | TASK-00.04 | complete | scripts/sync-common.py --check passed in baseline validation |
| Security and sandboxing changes | TASK-00.04 | complete | Offline `test_foundation_render.py`: 20 passed; runtime node installation and cluster validation were not performed |
| platform-apps release metadata consistency | TASK-00.04 | complete | Bootstrap permits same-version source preparation only in historical replay; regression covers 0.1.1 → same-version prep → 0.1.2, pending candidate, skipped version, stale note and dropped line |
| parent version consistency | TASK-00.04 | complete | version-charts.py --base HEAD --check passed |
| lock file consistency | TASK-00.04 | open | Seven staged lock diffs vs HEAD are expected; static dependency tuple check passed for 9 charts; Helm digest recomputation/remote archive resolution not performed |

## Next concrete work (exact, no index changes, no commit proposed)

1. Confirm tmpcharts origin and safety before any disposition decision (6 untracked .tgz archives; do not delete without authorization).
2. Use the authorized CI/networked environment to validate Helm dependency builds and lock stability; no local remote resolution was run.
3. Verify external workflow protections and actual CI evidence before any publication claim; source review does not prove hosting configuration or publication history.

## Constraints honored
- No host installation performed.
- No index changes made.
- No cluster started.
- No chart, cluster or host baseline was altered; only scripts/platform-release.py, tests/test_platform_release.py and this progress file were edited for the requested stabilization.
- Index tree remained `4792dac891f86942aa643979c41a70c63c89350d`; no staging or history rewrite.
- No `make validate` rerun (already executed by coordinator).
- No secret values exposed.
- No commit, push, or regeneration proposed without user authorization.

## PHASE 01 — Product architecture and specifications

Scope: TASK-01.01–TASK-01.05 only, senior solution architect. Completion means specification delivery, not implementation or production qualification.

| Task | Status | Deliverable |
| --- | --- | --- |
| TASK-01.01 | Complete | [Architecture](../00-overview-and-architecture.md) separates current components, target layers, ownership and limitations. |
| TASK-01.02 | Complete | [Functional requirements](../01-functional-requirements.md) retain FR-01–FR-15 and add FR-16–FR-33. |
| TASK-01.03 | Complete | [Production requirements](../02-production-platform-requirements.md) retain PR-01–PR-25 and add operational qualification gates. |
| TASK-01.04 | Complete | [Scenarios](../03-user-scenarios.md) record all 73 IDs in the six agreed ranges, with acceptance and support status. |
| TASK-01.05 | Complete | [Application Contract](../04-application-contract.md) specifies proposed values and backward compatibility without a new runtime. |

The [specification index](../README.md) links the deliverables. Local documentation verification passed for TASK-01.01–TASK-01.05: exact FR/PR/US ID sets, preserved legacy ID definitions, scenario requirement references, and local Markdown links and anchors.

| Task | Status | Deliverable |
| --- | --- | --- |
| TASK-01.06 | Complete | Specs 05–13 added to the [index](../README.md), including exact PORT-01–PORT-12 coverage with an acceptance check per requirement. |
| TASK-01.07 | Complete | ADR-0005–0007 record product scope, configuration ownership, and delivery. ADR-0001–0004 retain their historical decisions; current applicability and delivery supersession are linked. |

Local verification for TASK-01.06–TASK-01.07: exact PORT IDs checked against the plan, local links and anchors checked across the specifications and ADRs, and diff whitespace checked. Phase 00 local release review passed after the replay fix; remote validation remains outstanding. Phase 01 performed no hosted, registry or cluster checks and made no index changes.

## PHASE 02 — Documentation and onboarding (TASK-02.01–02.06)

Executor: technical-writer (middle). Scope: README/docs index, link-preserving documentation structure, discrepancy correction, standardized user guides, evidence-based reference docs. No chart or script edits; no staging; all pre-existing links preserved (docs retained at root docs/*.md because chart READMEs, specs, tests, and CHANGELOG reference those paths).

| Task | ID | Status | Evidence |
|------|-----|--------|----------|
| Rewrite root README | TASK-02.01 | complete | Root README.md restructured per plan. First screen answers what/why/how/mandatory/optional/do-I-need-GitOps/can-I-use-existing-cluster/where-is-first-app. telemetry-agent not used as primary platform intro (uses applications chart). Runnable live HTTP quickstart explicitly marked "pending Phase 07 — not supported"; no live deploy support invented. Old doc links retained (docs/*.md still at root). |
| Create docs index | TASK-02.02 | complete | docs/README.md created: role navigation (Beginner, Application developer, Platform administrator, Operator, Repository developer) plus an "I want to…" scenario map. All links verified to resolve. |
| Reorganize documentation | TASK-02.03 | complete (link-preserving) | Target subfolders created under docs/: getting-started/ and concepts/ and reference/ populated with content; platform/, deployment/, environments/, contributing/, applications/ reserved. Existing docs retained at root docs/*.md so all chart README / specs / tests / CHANGELOG links to docs/lifecycle.md, docs/authentication.md, etc. keep working. No empty files created for structure compliance; internal links fixed where files moved within reference/settings/catalog. |
| Fix detected discrepancies | TASK-02.04 | complete | docs/catalog.md: telemetry-agent-standalone added to agents table; delivery version corrected from 3.0.2 to 3.0.3 (matches charts/capabilities/delivery/v3/Chart.yaml). docs/lifecycle.md: stale `apps[].fluxValues` and "generates a non-secret ConfigMap for values" replaced with accurate description (Flux render inlines resolved values into HelmRelease.spec.values; no apps[].fluxValues field, no chart-emitted values ConfigMap). platform-apps `--platform-lines`/`--line X/Y` confirmed real via scripts/chart_paths.py (not a discrepancy). |
| Standardize instructions | TASK-02.05 | complete (new guides) | docs/getting-started/overview.md and docs/getting-started/first-application.md follow the 14-section guide template (Goal…Related guides). first-application.md is grounded in offline render contract and US-004/US-060; live-cluster end-to-end procedure not yet supported (Phase 07). |
| Create reference documentation | TASK-02.06 | complete | docs/reference/compatibility.md: current inventory (24 chart roots), compatibility matrix (verified subset from Chart.yaml), provider matrix (from docs/operator-selection.md), mandatory dependencies table, supported delivery methods table, verification status table, configuration reference, glossary. Unverified items labeled "not verified" / "pending Phase 07"; no unsupported claims. |

Constraints honored:
- No host installation performed.
- No chart or script files edited (only docs/, README.md, specs/implementation/progress.md).
- No cluster started; no staging; no commit/push/regeneration proposed.
- All pre-existing links preserved (docs retained at root docs/*.md).
- No secret values exposed.
- runnable live HTTP quickstart NOT claimed; marked pending Phase 07.

## PHASE 04 — Build system and scripts (TASK-04.01–04.06)

Status: INCOMPLETE. The prior devops executor did not finish due to quota; this is a bounded continuation of the locked-build/source-policy portion. No implementation was inferred from the untrusted partial working-tree state.

| Task | Status | Evidence / remainder |
| --- | --- | --- |
| TASK-04.01 | Partial | Audited the active chart build path: `scripts/ci-chart-tests.py` indexes targets through `ci-scope.py`, topologically includes local `file://` dependencies, runs `check-locks.sh`, conditionally adds two literal remote repositories, runs `helm dependency build`, then repeats the lock check. `scripts/chart-order.py` independently orders local dependencies; `Makefile` independently loops over the order, adds the same repositories, and builds. Full per-script input/output/callsite inventory remains. |
| TASK-04.02 | Partial | Chart roots and target selection use bounded `chart_paths.py`/`ci-scope.py` in CI; Makefile build discovery independently uses `chart-order.py`. No new abstraction added pending a safe consolidation point. |
| TASK-04.03 | Partial | `make build` now delegates all indexed roots to `ci-chart-tests.py`'s explicit developer mode, reusing dependency ordering/build and strict lint logic. |
| TASK-04.04 | Partial | Added explicit `--all-roots-developer`: requires present, nonempty dependency locks but omits only the HEAD-cleanliness check. Existing default/CI invocation retains both `check-locks.sh` gates; release paths unchanged. |
| TASK-04.05 | Complete (offline policy coverage) | `ci-chart-tests.py` validates every selected dependency source against an exact allowlist: two approved HTTPS Helm repos and two approved OCI repositories; local `file://` edges remain constrained by the indexed dependency graph. Unknown/missing remote sources fail before repo setup/build. |
| TASK-04.06 | Complete (package exclusion policy) | Every indexed chart root's `.helmignore` excludes `tmpcharts-*/`, including telemetry-agent-standalone which had no ignore file. Existing untracked cache directories were neither opened nor modified. Regression checks cover all indexed roots. |

Validation for this continuation: `python3 -m unittest tests.test_ci_scope -v` passed (22 tests), `python3 -m unittest tests.test_render_scope -v` passed (4 tests), and the targeted `git diff --check` passed. No Helm build, dependency update, install, network, cluster, package, or lock regeneration was run. Existing staged and unstaged changes were preserved; Git index was not changed.

TASK-04.03–04.04 continuation: `make build` now invokes `python3 scripts/ci-chart-tests.py --all-roots-developer`. The explicit mode selects every indexed root, uses the existing topological dependency/build and lint paths, and permits dirty HEAD lock diffs only while enforcing nonempty lock files. Default targeted/CI operation still runs strict `check-locks.sh` before and after builds. Added mocked/unit coverage for developer lock behavior and unchanged strict default gate; no index or dependency changes made.

TASK-04.05–04.06 continuation, step log:
1. Reviewed current Chart.yaml dependency sources across indexed roots; policy allowlist contains the existing exact ClickStack/OpenTelemetry HTTPS repos and Envoy/Jetstack OCI repos only. Implemented pre-build source validation and repo alias setup from that allowlist; added offline accepted-source and arbitrary-source rejection tests.
2. Added `tmpcharts-*/` to every indexed chart root's `.helmignore` (added the missing ignore file for telemetry-agent-standalone). This changes package exclusion rules only; the pre-existing untracked tmpcharts directories and contents were not touched. Added all-roots regression and offline `helm package` verification on the existing databases chart: package archive excluded the cache directory; output was created in and cleaned from a temporary directory.
3. Verified mocked shared dependency-build/lint command parity, Makefile dry-run delegation, strict default pre/post lock gates, `sync-common.py --check`, and index tree identity. No dependency resolution/network, staging, publishing, or lock regeneration performed.

### TASK-04 — Library chart direct-render regression

The actual isolated `make build` reached lint successfully but failed when the shared test helper directly invoked `helm template` on `charts/libraries/helpers/v0`, which is metadata type `library`. The helper now keeps strict lint for every indexed root while skipping direct rendering only for library charts; application and other roots retain their direct-render check. Added offline regressions proving the helpers library is linted/not rendered and a non-library application root remains rendered. The chart index was not modified.

Validation: `python3 -m unittest tests.test_ci_scope -v` passed; `git diff --check` passed. Full `make build` was not rerun because it resolves chart dependencies and is not an offline-safe targeted test.

## PHASE 05 — Test infrastructure and CI/CD (TASK-05.01/05.02/05.03 increments)

| Task | Status | Evidence / remainder |
| --- | --- | --- |
| TASK-05.01 logical test suite launch | Partial | Added Make entry points without moving existing files: `test-unit` (scope/release logic), `test-contracts` (catalog/contracts/render-scope), `test-render` (render/provider suites), `test-runtime` (DNS runtime checks), `test-documentation`, and aggregate `test-all`; `validate` delegates to `test-all`. Existing runtime DNS checks skip without configured HELM/COREDNS. API, integration, e2e, security, portability, upgrades and recovery do not yet have dedicated launch targets; they remain covered partially by current tests/CI scripts and need explicit classification/coverage review. |
| TASK-05.03 local Markdown links and referenced files | Partial | Added `scripts/check-doc-links.py` and deterministic unit cases for heading anchors (including duplicate slugs), valid local/external links, existing directory links without fragments, missing files/anchors, repository path escapes, and GitHub-style source line fragments. `make validate` runs the offline checker after unittest discovery. Latest `make validate` passed: 165 tests (2 expected DNS runtime skips), local links across 77 Markdown files, `sync-common.py --check`, and Gateway CRD pin check. No external URL fetching is performed. |
| TASK-05.02 actual catalog inventory | Partial | Added `test_documented_catalog_matches_indexed_chart_inventory`: parses `docs/catalog.md`, rejects duplicate roles/names, derives role/name inventory from actual bounded chart index paths (including platform-apps latest line), and requires exact equality. |
| TASK-05.03 documentation CI invocation | Partial | Added local docs link and catalog inventory checks to the existing CI scope job after Python requirements setup. These checks do not modify chart target selection, release-note/version gates, or publish matrix logic. They run without network/cluster operations beyond the workflow's existing setup. |
| TASK-05.03 scenario traceability and public examples | Partial | Added `tests/test_documentation.py`: validates every user-scenario row has a unique ID, references defined FR/PR requirements from specs/01–02, and declares a support level; parses all YAML/YML files under `examples/` and `presets/` for the bounded chart index. Example checking is syntax/shape only (one or more mapping/list docs), not schema validation or rendering. Added these checks to `test-documentation` and CI scope job. |
| TASK-05.03 public example schema/render increment | Partial | `tests/test_documentation.py` invokes offline `helm template` (including Helm values-schema validation) for the standalone chart-owned telemetry-agent collector example and the three telemetry-agent-standalone backend values examples. It deliberately does not feed unrelated YAML, upstream Argo values, generator multi-file source fragments, platform-apps presets, or shared-contract/target-version examples to the wrong chart schema. Composition/assets still need chart-specific full validation beyond existing `tests/render.py` coverage. |
| TASK-05.04 disposable kind smoke harness | Partial | Added explicit `make test-e2e` → `tests/e2e-kind.sh`. Harness uses repository `ci/kind.yaml`, a unique per-run cluster name and temporary dedicated kubeconfig (never ambient context), bounded cluster/node waits, per-run namespace, progress logs, bounded pod/event diagnostics, and EXIT/INT/TERM cleanup limited to that cluster/namespace. No workload image is launched: no pinned reviewed HTTP image was available in the repository evidence. No installation fallback exists. Local prerequisite inspection found Helm only; `kind` and `kubectl` are unavailable, so live execution is not claimed. |

Validation for this increment: `make test-unit test-contracts` passed (29 + 12 + 36 + 22 + 4 tests); `make test-documentation` passed (5 link tests, 2 scenario/example tests, 36 catalog tests). `make validate` passed 165 tests (2 expected DNS runtime skips), local link scan passed for 77 Markdown files, `sync-common.py --check` and Gateway CRD pin check passed. `git diff --check` passed. The staged index tree remains `4792dac891f86942aa643979c41a70c63c89350d`. No staging, cluster, external-link request, or dependency change was performed.

Remaining TASK-05.01: classify the unrepresented API, integration, e2e, security, portability, upgrades and recovery suites/coverage and add dedicated launch targets only where practical. Remaining TASK-05.02: complete expanded contract coverage beyond catalog inventory. Remaining TASK-05.03: example schema conformance/rendering, script/workflow reference currency, supported-scenario documentation, obsolete-contract detection. The workflow addition was source-reviewed but not executed on hosted CI.

TASK-05.03 increment log: (1) broad probing with Helm revealed genuinely inapplicable direct inputs (e.g. companion cluster required, wrong upstream schema, missing global contract/Kubernetes version); these failures were kept visible and not reported as passing; (2) constrained automated coverage to four complete telemetry values examples and used `helm template` with no dependency/repository operation; (3) `python3 -m unittest tests.test_documentation -v` passed 3 tests, including all 4 renders; (4) `python3 -m unittest tests.test_doc_links -v` passed 5; (5) `git diff --check` passed; (6) `make validate` passed 166 tests (2 expected DNS skips), local link scan (77 files), common sync check and pinned Gateway CRD check. No staging, external fetch, cluster operation, or dependency changes. Remaining gap: schema/render validation for other public values examples and multi-file composition inputs; add only with chart-specific companion construction, keeping upstream values and Kubernetes manifests separate from chart-value schema validation.

## PHASE 03 — Public examples (first increment)

| Task | Status | Evidence / remainder |
|---|---|---|
| TASK-03.01 example catalog | Partial | Added `examples/README.md` and first concrete case `03-background-worker`; remaining planned examples are deferred until their supported chart contracts exist. |
| TASK-03.02 example support labels | Partial | Catalog and example label the Job `render-only`; placeholder image and non-deployment caveats are explicit. |
| TASK-03.04 demonstration application | Partial | Added a synthetic `applications.jobs` values input using the chart's existing Job contract. Offline `helm template` validates schema/render only; no container execution, cluster behavior, HTTP, secret, or readiness claim. |
| Navigation | Complete for increment | Linked example from application developer section in `docs/README.md`; example links back to public catalog, chart contract, first-application guide, and navigation anchor. |

Step log: inspected `charts/capabilities/applications/v0/values.yaml`, `values.schema.json`, Job template and README before reusing its existing API; no new API, dependency, chart, staging, or cluster work. `helm template background-worker charts/capabilities/applications/v0 --namespace examples --values examples/03-background-worker/values.yaml` passed and emitted one expected `batch/v1` Job. Existing `python3 tests/render.py` passed ("Offline renders passed"); `python3 -m unittest tests.test_documentation -v` passed 3/3; `python3 scripts/check-doc-links.py` passed on 79 Markdown files; `git diff --check` passed. No dependency resolution, staging, or cluster operation performed.

## PHASE 07 — Applications first bounded implementation increment

Status: partial; TASK-07.01 and the Deployment/internal Service slice of TASK-07.02/07.03 only. Existing Jobs, CronJobs, StatefulSets, PodSpec security/scheduling behavior, and defaults are retained. Added optional `deployments` map; each entry accepts Kubernetes-native Deployment `spec`, optional resource labels/annotations, and an explicitly enabled Service with port mappings. Resource names follow the map key; a stable `app.kubernetes.io/name` label is injected into the Deployment selector and Pod template, with conflicting supplied selector labels rejected. Services are always ClusterIP. No public exposure, new dependency, cluster, or runtime claim.

QA follow-up closed: `templates/validate.yaml` includes `deployments` in `$hasWorkloads`, so Deployment-only releases activate the existing Kubernetes 1.36 user-namespace gate and runtimeClassName/nodeSelector/runsc placement gates. Resource names now include the Helm release, and both Service and Deployment selectors include app name plus release instance; same-key workloads from distinct releases therefore do not share selectors. The combined release/name is rejected above Kubernetes' 63-character resource name bound.

Focused offline checks passed after the QA fixes: `python3 -m unittest tests.test_applications_deployment -v` (6/6), existing user-namespace/gVisor applications render regression (1/1), JSON schema parse, `python3 scripts/check-doc-links.py` (79 Markdown files), and `git diff --check`. Regressions include legacy Job output equality with omitted vs empty deployments, unknown-field/invalid-port schema rejection, disabled Service, selector conflict, release isolation, and Deployment-only user-namespace/runtime placement failures. Documentation calls out the deliberately limited native-spec boundary and render-only evidence. Remaining TASK-07.02 fields, TASK-07.04/05/06 features, expanded lifecycle coverage and live runtime verification are not implemented. No staging, index changes, cluster, dependency resolution, or runtime validation.

### TASK-07.08 — First HTTP application example and onboarding

Status: partial; offline example plus a gated live runner, but no live runtime result. The public values still use `example.invalid/http-app:replace-me`. Added `tests/e2e-kind.sh` support for an explicitly caller-approved digest reference, exact pinned CLI checks, the repository-pinned Kubernetes 1.36 kind node image, isolated kubeconfig/Helm state, a unique cluster and namespace, least-privilege Pod settings, readiness and image-identity checks, and one loopback-only HTTP GET through the internal Service. Updated the example README with the required boundary and caller-owned supply-chain approval/provenance step. No new dependency or chart API.

```yaml
executor: devops-platform-engineer-senior
phase: "07/15"
task: TASK-07.08
status: partial
objective: "Run one real first-HTTP workload test in an approved disposable isolated cluster, or safely advance the harness."
outcome:
  live_http_test: not_run
  reasons:
    - "kind is unavailable in PATH."
    - "kubectl is unavailable in PATH."
    - "The available Helm is v3.19.0+g3d8990f; ci/versions.conf pins v3.22.1."
    - "examples/01-first-application/values.yaml:15 is the example.invalid/http-app:replace-me placeholder; no caller-approved workload digest was supplied."
  cluster_created: false
  workload_image_pulled_or_executed: false
  envtest_run: false
  ambient_kubeconfig_used: false
  host_install_attempted: false
  staging_used: false
  privilege_expansion_attempted: false
changes:
  harness: "Requires HTTP_TEST_IMAGE as registry/path@sha256:<64 lowercase hex>, an explicit already-approved rootless KIND_EXPERIMENTAL_PROVIDER, and existing kind/kubectl/helm versions matching ci/versions.conf. It uses ci/matrix.json's kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed, task-only kubeconfig and Helm homes, a unique namespace/cluster, no imagePullSecrets, and cleanup restricted to resources created by this run."
  workload_guardrails: "Pod token automount disabled; host network/PID/IPC disabled; UID/GID 10001, RuntimeDefault seccomp, no privilege escalation, no privileged mode, read-only root filesystem, and all Linux capabilities dropped."
  runtime_assertions: "Requires one Deployment and one Service, rollout readiness, exact caller image string in the live Deployment, a runtime imageID with sha256 identity, and one successful 2xx GET / over a localhost-only port-forward."
  provenance_boundary: "Harness validates digest-reference syntax and checks the live Deployment/runtime identity; caller must independently verify approved registry, publisher/provenance, and digest using a trusted source. No digest is hard-coded or committed."
validation:
  tool_preflight:
    command: "command -v kind kubectl helm docker podman python3 (availability checked individually)"
    result: "kind unavailable; kubectl unavailable; helm/docker/podman/python3 available."
    helm_version: "v3.19.0+g3d8990f (project pin v3.22.1)."
    pins: "ci/versions.conf: Helm v3.22.1, kind v0.33.0, kubectl v1.35.10."
  syntax: "bash -n tests/e2e-kind.sh: PASS."
  harness_preflight_tests: "python3 -m unittest tests.test_e2e_kind -v: 3/3 PASS; missing image, mutable/malformed refs, and absent explicit runtime fail before cluster creation. The format-only test reference uses registry.example.invalid and was not pulled."
  offline_render: "helm v3.19.0+g3d8990f rendered exactly Deployment and Service with the format-only digest input; image override survived unchanged; runAsNonRoot=true, automountServiceAccountToken=false, readOnlyRootFilesystem=true, capabilities.drop=[ALL]. This is syntax/render evidence with a non-pinned local Helm, not a live test."
  documentation_links: "python3 scripts/check-doc-links.py: PASS, 84 Markdown files (local only)."
  resumed_worktree_recheck: "bash -n tests/e2e-kind.sh and targeted git diff --check passed; python3 -m unittest tests.test_e2e_kind tests.test_documentation -v passed 9/9; documentation-link checker passed for 84 Markdown files; git write-tree remained 4792dac891f86942aa643979c41a70c63c89350d."
security_references_read:
  - "ai-capability-registry security-core/SKILL.md"
  - "sandbox-security: Kubernetes, Linux containers, local image identity, filesystem/Git caches"
  - "supply-chain-security-check: OS packages/images, package identity"
  - "infrastructure-change-security: Kubernetes"
  - "Context7: kind v0.33 docs; kubectl current docs (v1.35.10 index unavailable); Helm closest indexed v3 docs (v3.22.1 not indexed)."
next_step: "Only in an approved rootless disposable runtime, provide the independently approved public digest reference and the exact pinned kind/kubectl/Helm tools, then run KIND_EXPERIMENTAL_PROVIDER=<provider> HTTP_TEST_IMAGE=<approved-registry/path@sha256:digest> make test-e2e and record actual pull, rollout, runtime imageID, HTTP status, and cleanup output."
```

The requested cluster attempt was not made because its pinned cluster CLIs and an approved workload image were unavailable. No tool was downloaded or installed, no registry was contacted by the harness, and no kubeconfig or existing cluster was inspected. Offline renders and Kubernetes API-corpus results remain distinct from image-pull, readiness, Service-routing, or live HTTP evidence.

### TASK-12.01 / TASK-12.02 — Offline portability example and test

Status: complete for offline rendering only. Added `examples/02-portable-application/` with a shared base workload and two environment-specific values overlays. Both environments render the same Deployment workload apart from namespace and the names of pre-existing Secret/PVC references. `tests/test_documentation.py::test_portable_application_renders_shared_base_with_environment_refs` renders both combinations with local `helm template`, asserts the distinct resource names and compares normalized Deployment output to prove workload parity. README explicitly distinguishes successful Helm rendering from runtime evidence: no Secret/PVC existence, secret-value access, binding/provisioning, image execution, scheduling, or readiness was tested. No dependency, cluster, staging, or runtime work.

## PHASE 06 — Common configuration model (bounded verification increment)

Status: partial; no canonical source relocation or contract/runtime change. Existing implementation keeps the packaged `gitops-repo` defaults/schema as source and synchronizes complete `platform-apps` contract plus explicit sparse standalone-consumer projections. Existing resolver applies chart/cluster → namespace → unit → application `global` precedence, with adapter projection followed by existing `app.values`; Argo and Flux use the same resolved child values. Updated `docs/settings.md` to state scalar/nested-object/list behavior, empty-object semantics, the scheduling clear exception, adapter boundary, and no propagation to independent releases.

Evidence: initial `python3 scripts/sync-common.py --check` identified only `charts/capabilities/applications/v0/values.schema.json`. The existing generator was run; its focused diff adds the additive `deployments` schema projection (including native `spec`, optional labels/annotations, and optional Service ports) and the corresponding `deployments: {}` default while preserving pre-existing Jobs/CronJobs/StatefulSets schema/defaults. No unrelated generated chart outputs changed. The post-generation sync check passed. Full `make validate` ran 172 tests: 169 passed, 1 failed, 2 expected DNS runtime tests skipped. The failure is `test_legacy_root_artifact_directories_are_removed` because the repository-root `examples/` directory is present in the existing worktree; it is unrelated to the generator/schema fix and was not removed. `tests/ci-platform-apps.sh` passes, verifying cluster/namespace/unit/application precedence, key-wise selector merge and empty selector/list clearing, application override, adapter sparse telemetry projection, legacy values retention, external chart isolation, and Argo/Flux equality. No new contract fields, dependency changes, index changes, staging, network, or cluster work.

Phase 05/07 gate reconciliation: `IMPLEMENTATION_PLAN.md` authorizes repository-root `examples/` as the public catalog (`TASK-03.01`) and names `examples/01-first-application/` as the onboarding path (`TASK-07.08`). Updated `tests/test_catalog.py` so the legacy-root check continues to forbid `catalog`, `integrations`, `profiles`, `schemas`, `values`, and `vendor`, but explicitly validates the public catalog and first-application README/values files instead of treating `examples/` as retired. `make validate` passed: 172 unit tests passed, with 2 expected DNS runtime tests skipped because `HELM` and `COREDNS` were not configured; documentation-link check passed for 80 Markdown files; common-contract sync and pinned Gateway API/Envoy CRD checks passed. `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`; no staging performed.

## PHASE 11 — GitOps runtime scenarios (TASK-11.01)

Bounded behavior-preserving implementation: moved the identical manual-application plus preset/catalog recipe selection logic into `platformApps.selectedApplications` and call it from both Argo and Flux render templates. Selection conditions, append shape/order, validation, and controller-specific rendering remain unchanged. `bash tests/ci-platform-apps.sh` passed, including secure-baseline selection, catalog/Argo/Flux smoke coverage and resolved values parity; `git diff --check` passed for the changed templates. No staging, dependency changes, or live cluster operation.

### TASK-11.02 — Conflict/ownership validation

Status: complete for compatible existing chart contracts; no dependency/default/circular-reference API exists, so none was invented. Existing `templates/validate.yaml` already rejects duplicate cluster names, duplicate application names (including catalog-selected recipes), repeated generated `cluster-release` resource names, overlong generated names, unsupported source/controller combinations, missing Git/Helm/OCI pins, and unknown platform adapters. Same app name under another namespace is still a duplicate within one cluster and is rejected; release ownership is cluster-scoped in the generated resource name. Focused offline smoke regressions now construct and reject (1) duplicate application names with a conflicting namespace and (2) distinct application names claiming the same generated release resource. Existing successful single- and mixed-controller renders are positive controls for valid non-conflicting ownership. Exact evidence: `bash tests/ci-platform-apps.sh` passed, including strict Helm lint and all offline render/assertion cases; no network or cluster. Initial test invocation exposed a missing shell `done`, corrected before the passing run. No index change or staging.

### TASK-11.03 — Operator readiness checkpoints (documentation increment)

Added `docs/lifecycle.md` operator prerequisites and concrete Argo CD and Flux checkpoint sequences, grounded in existing `platform-apps` and `gitops-repo` interfaces. Explicitly separates render/generation and ordering from observed source, Application/HelmRelease, CRD, controller, namespace, Secret, and stateful-service readiness. Documents that this composition has no dependency graph/Flux `dependsOn` input; Argo sync waves order but do not prove readiness; Flux source Ready is not release readiness and release deletion can uninstall. Also records one-owner and non-pruning/deletion review boundaries. No dependency API or readiness automation was invented; no runtime readiness scenario is claimed.

Validation: `python3 scripts/check-doc-links.py` passed (all Markdown links local and valid); `git diff --check -- docs/lifecycle.md specs/implementation/progress.md` passed. The first link scan found an invalid generated heading anchor, corrected to a stable file link before the passing scan. Documentation-only; no cluster, network, staging, or commit.

### TASK-11.04 — GitOps repository generator safe regeneration

Existing materialization safety confirmed in `charts/generators/gitops-repo/v0/materialize.sh`: it refuses an existing output path before writing. Extended `tests/ci-gitops-generator.sh` to exercise a nonempty existing destination and assert its consumer-owned sentinel remains the only file. Documented a staged regeneration workflow in the generator README: use a fresh destination outside the consumer tree, compare recursively, manually merge reviewed changes, preserve consumer-owned files, and never replace the consumer tree wholesale. Validation: `bash tests/ci-gitops-generator.sh` passed (generator/materialization and platform-apps offline smoke); `git diff --check` passed. No network, cluster, or index changes. Portability evidence previously labeled TASK-07.12 is correctly labeled TASK-12.01 / TASK-12.02.

## PHASE 09 — TASK-09.01 / TASK-09.02 bounded offline increment

Executor: platform-engineering (middle, delegated bounded implementation). This is an example-only contract illustration, not completion of either task's full scope.

- TASK-09.01: Extended the public portable-application example to show neutral application connection inputs (`DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, and credential reference), with one managed in-cluster endpoint and one external endpoint. The workload base remains shared; owner, lifecycle, readiness, TLS/trust, compatibility, and discovery remain explicit environment decisions and are not represented by a new universal binding API.
- TASK-09.02: The managed variant assumes the already-separately-provisioned PostgreSQL instance's read/write Service; external variant uses a reserved placeholder endpoint. Both refer to an existing Secret key and PVC. This does not implement operator installation, prerequisites, database creation, connectivity/read-write, restart/config update, persistence, backup, or restore. Instance/operator lifecycle separation is unchanged.
- Contract grounding: reused `charts/capabilities/applications/v0` native Deployment `spec` support (schema and README), and the existing PostgreSQL instance chart contract as a separately rendered instance. No app-specific chart API or binding controller introduced. Example-only names/values are synthetic, with no credential contents.
- Exact checks: `python3 -m unittest tests.test_documentation -v` passed 4/4 including both offline Helm renders and normalized workload equality; `python3 scripts/check-doc-links.py` passed (81 Markdown files); `git diff --check -- examples/02-portable-application/environment-a.yaml examples/02-portable-application/environment-b.yaml examples/02-portable-application/README.md examples/README.md tests/test_documentation.py` passed. No provisioning, dependency resolution, network, cluster, staging, or index update.

## PHASE 07 — TASK-07.04/07.05/07.07 focused offline contract evidence

Extended the focused applications-chart render test with two distinct Deployment
entries, simple environment values, existing ConfigMap/Secret key references,
HTTP readiness-probe declaration, and distinct existing PVC references. This
confirms the existing Kubernetes-native `spec` passthrough only; it does not add
a configuration/storage API or a PVC lifecycle. Chart/example documentation now
states that refs must be provided in workload namespaces, render evidence does
not verify resolution or runtime readiness, and release removal does not manage
existing data. Update/cleanup of persistent data remains the storage owner's
decision, separate from application lifecycle.

Validation: `python3 -m unittest tests.test_applications_deployment -v` and
`python3 -m unittest tests.test_documentation -v` passed; `git diff --check`
passed. Offline only; no staging, index changes, network, dependency resolution,
or cluster action.

### Phase07 — offline upgrade-shape regression (2026-12-18)

Inspected the applications Deployment/Service renderer and existing render suite;
no compatible renderer defect was found. Added a paired offline render regression
for explicit image-version and environment-config changes. It asserts stable
release-scoped Deployment/Service names and selectors across renders, while
existing PVC and Secret references remain references only (no PVC or Secret
objects are emitted/owned by this chart). This is render-shape evidence only: it
does not execute a Helm upgrade, Kubernetes rollout, image pull, persistent-data
continuity check, or runtime readiness test.

Validation: `python3 -m unittest tests.test_applications_deployment -v` passed
8 tests; `git diff --check -- tests/test_applications_deployment.py
specs/implementation/progress.md` passed. Offline/local rendering only; no
staging, dependency changes, network, or live infrastructure access. Runtime
upgrade and persistent-data continuity remain unverified.

### Phase07 — Deployment/Service identity collision fix (2026-12-18)

Confirmed the old generated name `release-key` is ambiguous: `(release=a-b,
key=c)` and `(release=a, key=b-c)` both rendered `a-b-c`. New opt-in
Deployment/Service resources now use a readable prefix plus a 12-hex SHA-256
digest over the JSON-encoded release/key tuple. The bounded output is at most
63 characters; digest disambiguates the structured pair even when readable
prefixes coincide. Existing Jobs, CronJobs and StatefulSets are untouched, and
the new Deployment API remains unreleased. Docs describe the naming contract.

The first rerun exposed a YAML document-boundary regression: template whitespace
trimming concatenated the two `---` separators, so YAML consumers saw one
document. Preserving the newline fixed multi-deployment parsing. The corpus
renderer's previous `endswith('-web')` name assertion was also updated to check
the new prefixed/hash shape. Names always begin with `app-`, including numeric
release names, are normalized to DNS-label characters, and stay at or below 63
characters.

Final focused validation (2026-12-18): `python3 -m unittest
tests.test_applications_deployment -v` passed 10/10;
`python3 -m unittest tests.test_documentation -v` passed 6/6;
`python3 -m unittest tests.test_render_scope -v` passed 6/6;
`python3 scripts/check-doc-links.py` passed for 84 Markdown files; targeted
`git diff --check` passed. A source scan found and corrected the full offline
corpus renderer assertion; the full `tests/render.py` matrix was not run. No
network, dependency resolution, cluster, staging, or index mutation.

## PHASE 13 — bounded documentation slice (TASK-13.01–13.05)

Executor: technical-writer (middle). Updated `docs/lifecycle.md` from existing lifecycle/spec gates, PostgreSQL/Kafka/RabbitMQ instance READMEs and examples, and the backup capability README. PostgreSQL's rendered three-instance/Barman/30-day example is explicitly configuration evidence only; isolated data-verified restore and application recovery remain pending. Velero templates are distinguished from product-consistent database backups. Kafka/RabbitMQ and other listed stateful packages have no tested recovery/upgrade claims. Upgrade boundaries distinguish chart, operator/CRD, dependency, and data changes; decommission guidance preserves source data/backups and requires review of ownership, namespaces, reclaim, finalizers, and external storage before deletion. No chart/API, index, runtime, staging, live action, or publishing change.

Validation: `python3 scripts/check-doc-links.py` passed (81 Markdown files; local-only). `git diff --check -- docs/lifecycle.md specs/implementation/progress.md` passed. Documentation-only scope: no PHASE 13 operational test or Definition of Done is claimed complete. No index change, live action, or publishing.

## PHASE 05 — TASK-05.03 CI cold-run correction (2026-12-18)

Status: partial; the docs checks remain docs-only, and their CI prerequisites are now ordered correctly. The `scope` job invokes `tests/test_documentation.py`, which executes `helm template` for public chart examples. The job previously ran those tests after Python requirements setup but without installing Helm; unlike chart-checks and other Helm jobs, its runner was cold and had no Helm binary. Added the existing pinned/checksummed `scripts/ci-install-tools.sh helm` step immediately before the documentation checks. No dependency build is required by these direct example renders, and no release/scope or publish target logic changed.

Validation: `python3 -m unittest discover -s tests -p test_documentation.py -v` passed 4/4 with local Helm 3.19.0; `git diff --check -- .github/workflows/ci.yaml specs/implementation/progress.md` passed. This did not execute the installer, use network, or run hosted CI. Exact task status: TASK-05.01 partial; TASK-05.02 partial; TASK-05.03 partial (this CI prerequisite regression corrected; workflow-hosted execution and remaining coverage gaps open); TASK-05.04 partial (live kind smoke unavailable/not run). No staging, network, or cluster action.

## PHASE 08 — TASK-08.05 offline tenant/application composition increment (2026-12-18)

Executor: platform-engineering (middle). Added an offline cross-chart scenario to the documentation contract suite. It renders an opted-in `example-tenant` Namespace with public-gateway opt-in disabled and the first-application Deployment/ClusterIP Service into that namespace, then asserts namespace agreement, Service selector match to pod labels, and absence of Ingress/Gateway/HTTPRoute in the application output. Example documentation records scope and limits: independent Helm renders do not prove installation order/existence, NetworkPolicy enforcement, cross-namespace isolation, routing, or readiness. No chart behavior, security policy, or provisioning changed.

Validation: `python3 -m unittest tests.test_documentation -v` passed 5/5 (including the new cross-chart scenario); `python3 scripts/check-doc-links.py` passed (83 Markdown files, local-only); targeted `git diff --check` passed. `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`. Offline/local charts only; no network, cluster, staging, or index mutation.

## PHASE 00 — TASK-00.04/15 locked-build gate readiness (2026-12-18)

Executor: devops-platform-engineer-senior. Status: locked dependency build passed in a disposable scratch container; the strict candidate-vs-HEAD lock-cleanliness gate remains open/failing.

- Read and followed `security-core`, `supply-chain-security-check`, `infrastructure-change-security` (Helm), and `sandbox-security` (Linux containers, local image identity, mounts/caches, and build execution). Per the user's current instruction, the prior no-network deferrals were not treated as a prohibition on approved public reads.
- Runtime evidence: rootless Podman 5.7.1 with `crun` was available and used. Rootless Docker 27.5.1 was also reachable, but its daemon could not bind-mount the task scratch path, so Docker was not used for the build. The preloaded Podman image was launched by immutable local image ID `sha256:85ce4c600e8721508cc659765cd58560e8174678ea504d6f7120a4b04b031578` (`docker.io/library/python@sha256:0f6686ddd2ccdb042d2b5b15f1cc6f015b2fdf5dc159fcccd9d4ad9d70904898`); the local tag and provenance beyond this identity were unknown. No image was pulled.
- Used project-pinned Helm `v3.22.1` from `ci/versions.conf`, fetched to task scratch (not installed on the host) and verified with the upstream `get.helm.sh` checksum file: archive SHA-256 `896cf63684a42a723d61c980369d6e588330927deb13676ca0d85006dd6da0ea`. Runtime probe reported `uid=1000`, `CapEff=0000000000000000`, `NoNewPrivs=1`. The executable was copied from a read-only mount into task-local container tmpfs before execution.
- The container used `--pull=never`, `--userns=keep-id`, non-root UID/GID 1000, all capabilities dropped, `no-new-privileges`, read-only rootfs, task-only `/tmp` tmpfs and read-only mounts of a minimal scratch input and Helm binary. It had no `.git`, host home, credentials, or kubeconfig. Rootless default networking was used only for the public chart reads; it was not an egress allowlist. No cluster command/context or registry write was used.
- Scratch input contained only `Chart.yaml`/`Chart.lock` for the nine dependency-bearing chart roots and the local helpers chart. Helm `v3.22.1` `dependency build` and `dependency list` succeeded for all nine roots. Resolved statuses: `opentelemetry-collector` `0.184.3` (two aliases), `cert-manager` `1.21.3`, `gateway-helm` `1.10.0`, `clickstack` `3.8.0`, and local `helpers` `0.1.1` (six roots). OCI digests returned by Helm: cert-manager `sha256:e482675aec32862d323a9218293ff7de81192337998615e4378c56498473f240`; gateway-helm `sha256:62fe8cca72a8770bb33900dd5c0990011ab98f2d6f4420c449ce44b1ca4eebe6`. Scratch Chart.lock hashes matched source before the build and remained unchanged after it.
- Strict gate was not bypassed or edited: `bash scripts/check-locks.sh` exited 1 because these seven candidate locks differ from `HEAD`: `charts/capabilities/networking/v0/Chart.lock`, `charts/capabilities/security/v0/Chart.lock`, `charts/capabilities/tenants/v0/Chart.lock`, `charts/instances/kafka/v4/Chart.lock`, `charts/instances/postgresql/v18/Chart.lock`, `charts/instances/rabbitmq/v0/Chart.lock`, and `charts/integrations/cloudflared/v2026/Chart.lock`. The build pass confirms locked resolution/packaging, not HEAD-cleanliness; do not treat it as passing the strict gate.
- Validation and cleanup: `git diff --check` passed; `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`; no build output entered the worktree or index. Task scratch and its downloaded Helm artifact were removed. No host install, staging, commit, cluster access, or registry write.
- Remaining integrity limit: `Chart.lock` pins the dependency selection but not each remote chart archive digest. The OCI digests above were observed from registry responses; HTTPS chart packages were resolved through their HTTPS repository indexes. The Helm checksum file came from the same upstream source; no independent signature/signer verification was recorded for Helm or the chart artifacts. No chart lint/render, full test suite, hosted CI, runtime/cluster, or publication gate is claimed complete.

## PHASE 05 — TASK-05.03 first HTTP example API validation confirmation (2026-12-18)

Executor: qa-engineer-middle. The public `examples/01-first-application/values.yaml` was already included in `tests/test_documentation.py::test_public_chart_values_examples_validate_and_render`, which runs offline `helm template` against the indexed applications chart and therefore exercises its values schema and rendered Kubernetes API objects. The existing tenant/application composition case additionally asserts that the example emits a Deployment and ClusterIP Service in the tenant namespace, that the Service selector matches pod labels, and that no public ingress/routing resources are emitted. No duplicate test wiring was needed.

Validation: `python3 -m unittest tests.test_documentation tests.test_applications_deployment -v` passed 14/14 using local Helm; includes example schema/render, composition assertions, focused Deployment/Service and schema-negative cases. Tests were offline and made no cluster calls. The staged index was preserved (`git write-tree` baseline `4792dac891f86942aa643979c41a70c63c89350d` before the progress-only edit); no staging, production/staging cluster, host install, network, or publishing.

Exact unmet runtime gate: TASK-05.04's disposable-kind smoke was not run because `kind` and `kubectl` are unavailable locally. Do not substitute ambient cluster access. To close it, provision those tools through the approved pinned/checksummed project tooling in an authorized disposable environment, then explicitly run `make test-e2e`; this task did not download/install them or create a cluster. Hosted CI and live workload readiness also remain unverified; the example image is a placeholder (`example.invalid/http-app:replace-me`), not a pullable runtime fixture.

## PHASE 04 — TASK-04.03/04.04 real `make build` scratch validation (2026-12-18)

Executor: devops-platform-engineer-senior. Status: `make build` failed during render validation; no fixes were made, as requested.

- Re-read `security-core` and reused the previously assigned supply-chain and sandbox guidance. No additional skill was loaded for the existing build API.
- Ran the actual `make build` target from a scratch copy of the current `Makefile`, scripts, requirements, and chart sources. The copy omitted `.git`, secret/private filename patterns, ignored nested `charts/` package outputs, and `tmpcharts-*` caches. The source mount was read-only; generated artifacts were confined to container tmpfs.
- Runtime: rootless Podman 5.7.1/netavark with `crun`; preloaded image ID `sha256:85ce4c600e8721508cc659765cd58560e8174678ea504d6f7120a4b04b031578` (`docker.io/library/python@sha256:0f6686ddd2ccdb042d2b5b15f1cc6f015b2fdf5dc159fcccd9d4ad9d70904898`), `--pull=never`, UID/GID 1000, all capabilities dropped, `no-new-privileges`, read-only rootfs and source/tool mounts. No host home, credentials, or kubeconfig was mounted; no live cluster command or registry write was used.
- Tooling was scratch/container-local only: GNU Make `4.3-4.1` was fetched through the image's signed Debian Bookworm indexes and extracted to tmpfs (not installed); the `requirements.txt` pin PyYAML `6.0.4` wheel was hash-checked against PyPI metadata (`622aa875fa6533f25fedcffe23079357d65a690d462200afed5d8e9d0e01ebee`, uploaded 2026-11-20) and installed to tmpfs; Helm `v3.22.1` was verified with the upstream checksum (`896cf63684a42a723d61c980369d6e588330927deb13676ca0d85006dd6da0ea`). APT index/package retrieval succeeded; APT emitted a permission-denied cleanup warning against the read-only container image cache path, with no host effect.
- `make build` ran `python3 scripts/sync-common.py --check` successfully, then the existing `python3 scripts/ci-chart-tests.py --all-roots-developer` path. Locked dependency builds passed for all nine lock-bearing roots. Resolved dependencies were `gateway-helm` `1.10.0`, `cert-manager` `1.21.3`, `clickstack` `3.8.0`, `opentelemetry-collector` `0.184.3` (two aliases), and local `helpers` `0.1.1` (six roots). OCI digests: gateway-helm `sha256:62fe8cca72a8770bb33900dd5c0990011ab98f2d6f4420c449ce44b1ca4eebe6`; cert-manager `sha256:e482675aec32862d323a9218293ff7de81192337998615e4378c56498473f240`.
- The index contained 24 roots. `helm lint --strict --kube-version 1.35.0` passed for the first 22 roots; render validation passed for the first 21. At `charts/libraries/helpers/v0`, strict lint passed but `helm template ... --include-crds` failed with `Error: library charts are not installable`. The entry point unconditionally renders this indexed library chart. `make build` exited 2 before reaching `charts/compositions/platform-apps/0/1` and `charts/generators/gitops-repo/v0`; those two roots are untested by this run.
- Nine scratch Chart.lock files had the same aggregate SHA-256 before and after: `65e0748f337bdff2d2ab4ff1f2736f85411a212a89bb10ca1e70961429b4a0a5`. This is not a strict candidate-vs-HEAD lock-gate pass: the actual Makefile target selects `--all-roots-developer`, which enforces nonempty locks but deliberately omits `scripts/check-locks.sh`'s HEAD-cleanliness comparison. The separate strict check remains open/failing as recorded above; it was not changed or bypassed in code.
- Cleanup/guardrails: task scratch and downloaded tooling were removed; `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`. No code fixes, staging, commit, publish, host installation, live cluster access, or registry write occurred. Only this requested progress record was updated.

## PHASE 04 — TASK-04.03/04.04 rerun after library-render handling (2026-12-18)

Executor: devops-platform-engineer-senior. Status: actual `make build` passed in the isolated scratch boundary.

- Re-read canonical `security-core` and reused the same applicable supply-chain and sandbox guidance and the prior scoped runtime/package evidence. No additional skill was loaded; no new dependency version or chart source was selected.
- Ran the current real `make build` from a clean scratch snapshot of `Makefile`, scripts, requirements, and chart sources. The snapshot excluded `.git`, secret/private filename patterns, ignored nested `charts/` outputs, and `tmpcharts-*`; source/tool input was read-only and build outputs stayed in container tmpfs.
- Reused rootless Podman 5.7.1/netavark with `crun`, the same immutable local image ID and repo digest recorded above, `--pull=never`, UID/GID 1000, all capabilities dropped, no-new-privileges, read-only rootfs and mounts, no credentials/kubeconfig, and no host network. Only existing public chart sources were read; no cluster or registry write occurred.
- Tooling was scratch/container-local: GNU Make `4.3-4.1` was fetched from signed Debian Bookworm indexes and extracted to tmpfs (not installed); existing project pin PyYAML `6.0.4` was installed from the previously verified PyPI wheel hash to tmpfs; Helm `v3.22.1` was verified against the same upstream checksum. APT metadata/package retrieval succeeded; it again printed a denied cleanup attempt against the read-only container cache, with no host effect.
- `make build` ran `scripts/sync-common.py --check` successfully and then the actual shared `ci-chart-tests.py --all-roots-developer` target. All nine locked dependency builds succeeded with the same versions/OCI digests recorded in the prior Phase 04 run. The indexed root set contained 24 charts: `helm lint --strict --kube-version 1.35.0` passed for all 24, including the `helpers` library chart; render/YAML validation passed for all 23 non-library roots. As implemented in the shared build API, the library chart was linted but not directly templated. The final message was `Targeted chart dependency, lint, and render checks passed`; `MAKE_BUILD_EXIT=0`.
- The nine scratch `Chart.lock` files had unchanged aggregate SHA-256 before/after: `65e0748f337bdff2d2ab4ff1f2736f85411a212a89bb10ca1e70961429b4a0a5`.
- `--all-roots-developer` still intentionally omits the strict candidate-vs-HEAD lock comparison. This `make build` pass does not close the separate strict `scripts/check-locks.sh` failure for seven staged lock differences recorded above.
- Cleanup/guardrails: task scratch and downloaded artifacts were removed; `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`; `git diff --check` passed. No source fixes, staging, commit, publish, host installation, live cluster access, or registry write occurred. Only this requested progress record was updated.

## PHASE 06 — TASK-06.04 adapter registry increment (2026-12-18)

Executor: platform-engineering (middle). Added a version-1 registry to `docs/settings.md` describing adapter IDs, exact component chart paths, projected/ignored fields, precedence and security boundaries. Preserved both telemetry adapters. Added opt-in `applications` adapter only for the existing `charts/capabilities/applications/v0` Git Helm source; it projects cluster/environment plus the chart-consumed security and scheduling contract. Schema enum and source-path validator constrain the adapter identity; no chart-name inference or external-chart projection was added. Existing application values remain highest priority. No new contract fields or deployment API.

Validation: `bash tests/ci-platform-apps.sh` passed, including telemetry adapter/legacy behavior, Argo/Flux parity, application values projection and offline applications chart lint/render. `python3 scripts/sync-common.py --check` and `git diff --check` passed. `git write-tree` remained `4792dac891f86942aa643979c41a70c63c89350d`. No cluster, network, staging, or index mutation. Registry expansion to other components remains unimplemented pending per-component API/source validation.

## PHASE 00 — TASK-00.04/15 CI checkout lock-gate correction (2026-12-18)

Executor: devops-platform-engineer-senior. The candidate checkout form of the strict lock gate was reproduced in a disposable repository; it passed.

## Kubernetes compatibility render lane and CI pin-file rename (2026-12-19)

Executor: devops-platform-engineer (middle). Added a separate compatibility job which discovers the four latest stable minor releases/latest patches from the official Kubernetes releases page, prepares locked chart dependencies via `make build`, and runs the existing deterministic render corpus at each exact patch version. A separate runner validates the four-release payload, attempts all four renders, and reports aggregate failures only after completion. Discovery is fixture-tested and fails closed if fewer than four release lines are found. Rolling compatibility is not included in the fixed `checks-passed` release gate; `ci/matrix.json` and existing fixed eligibility remain unchanged. No exact latest-patch kind image digests are pinned for the discovered versions; CI explicitly reports that runtime validation is unavailable and does not fall back to older images. The tool pin file is now `ci/versions.conf` and callers/documentation use the new path.

Validation: official release discovery returned 1.38.0, 1.37.4, 1.36.8, and 1.35.12; release/runner and CI-scope tests pass 35/35; docs render tests pass 17/17; exact-patch 1.36.4 corpus probe passes; workflow YAML parses; Python compilation and `git diff --check` pass. The runner regression proves all four versions are attempted before aggregate failure. Exact 1.37 corpus probing fails as the security chart's declared range ends at `<1.37.0-0`; broader chart `kubeVersion`/SemVer/parent-pin updates were not in scope and were not inferred. The rolling job is excluded from `checks-passed` and the existing fixed runtime matrix remains unchanged. No cluster, dependency build/resolution, staging, commit, or publish operation performed.

- Correction to the prior isolated test: it placed candidate files over a checkout whose `HEAD` remained the original base, then ran `git diff --exit-code HEAD -- <Chart.lock paths>`. That correctly reported seven candidate lock changes relative to the base, but it did not model CI checking out the candidate SHA. In the CI checkout model, `HEAD` is the candidate commit, so the gate compares the checkout's lock files to that candidate `HEAD`.
- Method: exported the current staged-index snapshot (candidate tree `4792dac891f86942aa643979c41a70c63c89350d`) to task scratch, initialized a disposable Git repository, and created a synthetic candidate commit there as `HEAD` (`9d7aab2688191d451cc2247a54e51259cece2755`). The scratch repo had only `refs/heads/candidate`; no original refs were copied. The unstaged and untracked worktree content was not part of this candidate snapshot.
- Exact gate: `bash scripts/check-locks.sh` exited 0. The scratch checkout was clean before and after the command. Thus the candidate's dependency locks were tracked, nonempty, and unchanged from candidate `HEAD` in this checkout. The seven changes compared with the original base explain the earlier failure; they do not make a clean candidate checkout fail this HEAD-cleanliness check.
- Scope limit: this establishes the gate's clean-checkout behavior only. It does not establish that lock selections are correct/current, verify remote archive digests, or constitute hosted CI, publication, or runtime evidence. The separate locked dependency build evidence remains recorded above.
- Cleanup/guardrails: disposable repository removed. No original ref or index was changed and no commit was made in the actual repository; this requested progress record is the only actual-worktree edit for this rerun.

## PHASE 15 — Partial local integration gate after application naming fix (2026-12-18)

Status: partial gate only; the implementation plan and specification index remain open and unchanged. Ran the requested repository commands after the release-scoped Deployment/Service naming correction.

- `make validate`: PASS. `unittest` ran 183 tests: 181 passed and 2 DNS runtime tests were skipped because `HELM` and `COREDNS` were not configured. Documentation-link validation passed for 84 Markdown files (local only); `sync-common.py --check` and the pinned Gateway API/Envoy CRD check passed.
- `make render`: PASS — `python3 tests/render.py` reported `Offline renders passed`.
- These are local deterministic/unit, contract, documentation, and offline-render results only. They are not API-server/envtest, runtime, integration, recovery, hosted-CI, or publication evidence. The two DNS skips are not counted as passes.
- Scope safeguards: no host installation, cluster, staging environment, dependency resolution, staging/index mutation, commit, or publishing. The index snapshot was preserved (`git write-tree`: `4792dac891f86942aa643979c41a70c63c89350d`).

## Repo chart Kubernetes metadata ceilings (2026-12-19)

Executor: software-engineer-middle. Removed default `kubeVersion` upper bounds from every repo-owned chart declaring a constraint (22 charts), preserving each `>=1.34.0-0` minimum. Updated their chart SemVer versions and propagated the shared helpers bump into local dependency pins. Regenerated the six real dependency locks with Helm; only the local helpers version changed in lock selections, and networking's existing `gateway-helm` pin remains 1.10.0. No upstream dependency version was changed. Updated the compatibility policy/table, platform-apps compatibility note, and added a contract regression asserting repo constraints preserve the minimum and contain no upper limit. Rolling workflow remains unchanged.

Validation: `scripts/version-charts.py --base HEAD --check` passed; `scripts/platform-release.py --check --base HEAD` fails with `Line (0, 1) must have version 0.1.4`; this release-metadata transition remains unresolved because the shared platform-apps source also contains changes outside this task, and no release summary/changelog text was invented. Lock generator was Helm v3.19.0 (Context7 documentation lookup unavailable due quota). `tests.test_contract.Contract.test_repo_charts_have_no_default_kubernetes_upper_bound` passed. `tests/render.py --minor 1.38.0 --quick` passed (offline renders). `tests.test_kubernetes_release_discovery` passed 4 tests; its intentional fake-run failure diagnostic for 1.37.4 is expected and confirms aggregate failure handling. `scripts/check-locks.sh` reports expected working-tree lock diffs against current `HEAD` and therefore requires candidate-commit review; no stage/commit performed. No live cluster or release publish.

### Concrete remaining work for PHASE 05–15

- **PHASE 05 (TASK-05.01–05.07):** complete test-category/coverage classification (API, runtime, integration, security, portability, upgrade and recovery); expand chart contracts beyond inventory checks; finish docs checks for script/workflow references and obsolete contracts; run the isolated kind smoke in an explicitly disposable environment; finish CI scope/cost review and machine-readable requirement/scenario/result traceability. Hosted CI remains unverified.
- **PHASE 06 (TASK-06.01–06.04):** finish the parameter-by-parameter common-contract ownership/inheritance audit and canonical-source decision; expand the adapter registry/projections beyond the applications adapter (tenants, networking, security, PostgreSQL, messaging, storage, backup) only with explicit contracts and tests.
- **PHASE 07 (TASK-07.02–07.08):** extend beyond the bounded native Deployment/Service passthrough to the specified explicit application contract (configuration and secret references, storage ownership modes, controlled workload features), complete compatibility/update/rollback/deletion coverage, and execute a supported quickstart with real runtime readiness. Current placeholder example and render tests do not establish deployment/runtime support.
- **PHASE 08 (TASK-08.01–08.05):** complete tenant ownership/quota/RBAC/isolation and security profile contracts, consistent private/public/authenticated exposure and secret delivery/rotation/recovery review; add isolated integration tests for tenant, route, isolation and secret-reference behavior. Current cross-chart render assertions are not isolation proof.
- **PHASE 09 (TASK-09.01–09.06):** turn service-binding illustrations into verified provider-agnostic contracts; verify PostgreSQL prerequisites, connection, data read/write, persistence, backup/restore; verify broker send/receive, credentials/TLS and persistence; define storage/object-storage lifecycle/deletion behavior and evidence for any additional services. Preserve operator/instance lifecycle separation.
- **PHASE 10 (TASK-10.01–10.04):** verify signal generation, collection and backend receipt/identity, including the external OTLP scenario; finish autoscaling ownership/conflict behavior and supported load-triggered runtime checks. Existing example proves only offline values/render shape.
- **PHASE 11 (TASK-11.01–11.05):** finish dependency/readiness graph and documented controller differences, then run isolated Argo and Flux runtime lifecycle/config-change/bad-config/suspension scenarios against both standalone platform-apps and generated repositories. Existing offline parity, conflict and regeneration-safety tests do not prove reconciliation.
- **PHASE 12 (TASK-12.01–12.04):** complete the full portability matrix and accidental-binding audit; verify the same app in two real environments and, where supported, perform a controlled data/config transfer with route, secret, availability and rollback checks. Present evidence covers offline rendering and references only.
- **PHASE 13 (TASK-13.01–13.05):** implement and execute product-consistent PostgreSQL backup/independent restore with data verification; establish supported recovery levels for other stateful services; run applicable chart/operator/CRD/data upgrade tests and prove deletion preserves separately owned data. Current lifecycle document explicitly marks these unverified.
- **PHASE 14 (TASK-14.01–14.04):** qualify environment profiles and restricted-network tiers through actual evidence (do not claim fully disconnected support); complete per-chart criterion-level review for all 24 roots, resolving or registering each deviation. Current environment guidance is documentation, and the chart-quality inventory is presence-level, not a semantic audit.
- **PHASE 15 (TASK-15.01–15.05):** perform sequential novice documentation walkthrough; execute the complete end-to-end user journey in a disposable environment (including HTTP, secret, database, telemetry, update, persistence, backup/restore, portability and safe deletion); run the full regression list; publish an evidence-backed support matrix and limitations; final review of artifacts, versions, docs, migration and release metadata. Current `make validate`/`make render` satisfy only a subset of TASK-15.03 and do not close this phase.

No phase or global Definition of Done is marked complete by this partial gate.
## PHASE 15 — TASK-15 documentation checker inline-code regression (2026-12-18)

Executor: QA engineer (middle). Diagnosed `progress.md:34: missing file: corpus` as a checker false positive: the Python example contains `` `targeted_unvalidated_inventory`](corpus) `` inside inline code, not an actual link. Updated the existing local Markdown checker to mask inline-code spans while preserving source offsets, with regression coverage for single- and double-backtick code spans and a real missing link remaining detected. No documentation link was fabricated and the chart index was preserved.

Validation: `python3 -m unittest tests.test_doc_links -v` passed; `make validate` passed (184 tests, 2 expected DNS runtime skips; documentation link check passed). `git diff --check` passed. No staging, index mutation, network, cluster, or commit.

## PHASE 07/13 — external application storage/Secret lifecycle evidence (2026-12-19)

Executor: Software engineer (middle). Confirmed duplicate coverage exists for external PVC/Secret reference preservation in `tests/test_applications_deployment.py`: `test_explicit_image_and_config_upgrade_preserves_resource_identity_and_external_ownership` compares render revisions, stable Deployment/Service identity and absence of chart-rendered PVC/Secret; `test_native_config_refs_existing_pvc_readiness_and_multiple_deployments` checks references across deployments. Because neither test executes Helm upgrade/removal or observes a cluster, added a narrowly scoped operator verification guide to `docs/lifecycle.md` instead of duplicating a render-only regression. It distinguishes existing offline evidence from required owner-controlled post-action verification. No application chart behavior changed. Exact focused test passed (1/1); `python3 -m unittest tests.test_applications_deployment -v` passed (10/10); `python3 scripts/check-doc-links.py` passed (85 Markdown files, local only); `git diff --check -- docs/lifecycle.md specs/implementation/progress.md` passed. `git write-tree` remains `4792dac891f86942aa643979c41a70c63c89350d`. Limit: no actual Helm upgrade/uninstall, cluster-state retention, or usability verification was performed. No live changes, staging, or index edits.
