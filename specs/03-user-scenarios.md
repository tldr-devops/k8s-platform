# User scenarios

Each row specifies a goal and target acceptance, not an instruction to apply changes. Read the group defaults and row together: group defaults provide the user, starting state, prerequisites, documentation and example policy unless overridden by the row. The **Check** column is the test to perform; it is not evidence that the test passed. See [functional requirements](01-functional-requirements.md), [production gates](02-production-platform-requirements.md) and the [proposed contract](04-application-contract.md).

**Support:** `Current` = source interface exists for the stated scope; `Partial` = supporting pieces exist but do not cover the full scenario; `Planned` = no established product path. No row implies runtime qualification. Record render, API, runtime, integration, upgrade and recovery separately for the exact versions and target. Synthetic fixtures and charts' `.invalid` inputs are render-only, not deployable references. Unless an existing example is named, use a planned disposable sample for the row; no shipped runnable example is asserted.

## Getting Started

User: newcomer or platform operator. Start with a chosen package or empty target namespace; except offline, require an authorized disposable cluster or existing approved cluster, basic CNI/DNS and package access. Documentation/examples: [project README](../README.md) (offline preview), [catalog](../docs/catalog.md) and [lifecycle](../docs/lifecycle.md); topology samples are planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-001 · P0 · Preview offline | Use README Helm preview with local telemetry-agent package. | Inspect rendered inventory; no cluster writes. | Missing inputs → supply documented dependencies; discard output. | FR-02, FR-27 · Current |
| US-002 · P0 · Local test platform | Prepare disposable cluster, deploy sample HTTP workload, change config. | Request succeeds and shows new config. | Scheduling failure → inspect events; remove sample then disposable cluster. | FR-16, PR-24 · Partial |
| US-003 · P0 · Connect existing cluster | Confirm target context, versions and RBAC; install namespace smoke workload. | Only chosen namespace changes; app is ready. | Access denied → stop and request scoped access; remove smoke release. | FR-05, PR-12 · Partial |
| US-004 · P0 · Install one component | Select verified standalone package and prepare only its prerequisites. | Render inventory and smoke-test only selected capability. | Missing CRD → stage owner/controller; remove only test release. | FR-01, FR-27 · Current |
| US-005 · P0 · Deploy minimal platform | Select only required add-ons; stage foundation then app. | App responds without optional components. | Missing prerequisite → stop next stage, revert last safe stage. | FR-05, PR-13 · Partial |
| US-006 · P1 · Single-node platform | Review resource budget and local storage; stage chosen charts on one node. | Workloads fit; node loss is explicitly not HA. | Unschedulable → reduce footprint or add capacity; retain data. | FR-05, PR-19, PR-22 · Partial |
| US-007 · P1 · Prepare HA | Start with multiple failure domains; select replicated providers and placement. | Exercise approved failure and measure recovery. | Shared failure domain → redesign; restore test topology. | FR-32, PR-19 · Partial |
| US-008 · P0 · Reuse infrastructure services | Inventory existing services, bind compatible ones instead of installing duplicates. | App transaction succeeds; source inventory unchanged. | Incompatible endpoint → revert binding; do not delete provider. | FR-17, PR-12 · Partial |

## Applications

User: app developer. Start with an approved namespace and scoped deployer; supply a pinned image or chart/source and prior release for changes. Documentation/examples: [contract](04-application-contract.md) (proposed), [catalog](../docs/catalog.md) and [lifecycle](../docs/lifecycle.md) for current packages; portable workload samples are planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-010 · P0 · Deploy container image | Configure image and runtime inputs in applications chart. | Pinned image starts, readiness stabilizes. | Pull fails → verify pin/access; remove test release. | FR-16 · Partial |
| US-011 · P0 · HTTP API | Declare named port, Service, readiness and optional route. | Healthy request reaches ready backend. | Wrong port → correct mapping or revert. | FR-16, FR-22 · Partial |
| US-012 · P0 · Frontend | Deploy image and bind nonsecret API config. | Load page and exercise API path. | Wrong API origin → revert config; remove route first. | FR-16, FR-30 · Partial |
| US-013 · P0 · Background worker | Deploy worker bound to test queue; no public route. | Fixture message processed; no exposure. | Retry loop → pause worker and preserve queue. | FR-18, FR-28 · Planned |
| US-014 · P0 · One-off job | Submit named batch workload with completion criteria. | Verify terminal success and output. | Failed job → preserve logs; correct inputs before safe retry. | FR-28 · Planned |
| US-015 · P0 · Scheduled job | Configure schedule, time zone and concurrency. | Observe due run and non-overlap. | Unexpected runs → suspend schedule and inspect events. | FR-28 · Planned |
| US-016 · P1 · Stateful app | Bind CSI storage and declare retention. | Write/read fixture after restart. | Claim pending → correct storage binding; keep existing data. | FR-29, PR-17 · Planned |
| US-017 · P0 · External Helm chart | Review upstream schema/source and exact pin; select native Helm or supported delivery adapter. | Inventory matches approved values; smoke-test upstream app. | Unsupported inputs → revert pin/values; follow upstream removal. | FR-04, PR-11 · Current |
| US-018 · P0 · App from Git | Pin a reviewed commit and supported source path in composition. | Render source pin; test controller sync in sandbox. | Path/auth failure → restore last good desired state. | FR-04, PR-09 · Current |
| US-019 · P1 · Related microservices | Deploy independent app units and configure named dependencies. | Cross-service request succeeds without overlapping owners. | Dependency not ready → stop dependent rollout, revert change. | FR-18, FR-20 · Partial |
| US-020 · P0 · App update | Change approved image pin and stage rollout. | Verify health and app transaction before promotion. | Regression → restore last compatible desired state. | FR-33, PR-13 · Partial |
| US-021 · P0 · App rollback | Start after failed update; select last healthy inputs and check data compatibility. | Prior behavior returns without integrity loss. | Irreversible schema → stop rollback and use approved restore. | FR-33, PR-14 · Partial |
| US-022 · P0 · Resize or scale | Change requests/limits or replica configuration. | Observe target resource settings and ready replicas. | Quota/scheduling failure → revert safely. | FR-30, PR-22 · Partial |
| US-023 · P1 · Autoscale | With a metrics provider, configure scaling bounds and one replica owner. | Induce test load; observe bounded scale up/down. | Missing metrics → restore fixed scaling under one owner. | FR-30, PR-22 · Planned |

## Infrastructure Dependencies

User: application developer with platform operator. Start with a test app and an approved endpoint, instance or CSI capability; require scoped access, network reachability and Secret references as applicable. Documentation/examples: [catalog](../docs/catalog.md), [settings](../docs/settings.md), [lifecycle](../docs/lifecycle.md); generic binding examples are planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-030 · P0 · Existing PostgreSQL | Bind endpoint, database, TLS and credentials. | Test read/write; no database resource created. | Auth/TLS failure → restore previous binding; keep database. | FR-17, PR-02 · Partial |
| US-031 · P0 · Platform PostgreSQL | Stage controller, deploy separate instance, then bind app. | Controller ready; authenticated read/write. | CR not ready → stop app rollout; retain instance storage. | FR-05, FR-18, PR-17 · Partial |
| US-032 · P1 · Kafka | Select compatible Kafka provider, bind bootstrap endpoint and credentials. | Produce and consume fixture on test topic. | Protocol/ACL error → revert client binding, preserve broker. | FR-18, PR-02 · Partial |
| US-033 · P1 · RabbitMQ | Stage operator/instance or use approved broker; bind queue access. | Publish and consume test message. | Unready broker → stop clients and preserve queued data. | FR-18, PR-12 · Partial |
| US-034 · P1 · Redis-compatible cache | Verify protocol and semantics, bind endpoint and auth. | Set/get test key with expected expiry. | Incompatible commands → revert binding; remove test keys only. | FR-17 · Planned |
| US-035 · P1 · S3-compatible storage | Bind endpoint, bucket, trust and scoped credentials. | Write/read fixture; unrelated access denied. | Region/signing mismatch → revert binding; remove test object only. | FR-17, PR-02 · Planned |
| US-036 · P0 · New persistent disk | Select storage class and declare size/access requirements. | Claim binds; fixture survives restart. | Provisioning fails → correct class before promotion. | FR-29, PR-22 · Planned |
| US-037 · P0 · Existing PVC | Reference compatible claim in same namespace; verify owner and access. | Mount existing data; claim survives app removal. | Mount conflict → stop rollout; leave claim untouched. | FR-25, FR-29 · Planned |
| US-038 · P1 · Switch service supplier | Stage alternate provider, verify compatibility, rehearse data cutover. | Same app base; fixture and service behavior preserved. | Integrity mismatch → stop writes and use rehearsed rollback. | FR-19, FR-32, PR-20 · Planned |
| US-039 · P0 · External service | Bind approved endpoint, trust and Secret; allow scoped egress. | Expected transaction succeeds; denied paths remain blocked. | DNS/egress error → diagnose path; revert binding. | FR-17, PR-08 · Partial |

## Networking & Security

User: platform security operator or delegated app owner. Start with scoped namespace and test workload; require policy authority and enforcing CNI, and approved Gateway, DNS, certs or identity provider when applicable. Documentation/examples: [security](../docs/security.md), [connectivity](../docs/connectivity.md), [authentication](../docs/authentication.md); portable app security samples are planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-040 · P0 · Cluster-only service | Select internal Service; omit external route. | Allowed internal request succeeds; external access absent. | Exposure found → remove external mapping and review inventory. | FR-22, PR-06 · Partial |
| US-041 · P0 · Private publication | Bind private Gateway/Tailnet and internal name. | Approved private client reaches service; public path fails. | Wrong gateway → withdraw route and correct binding. | FR-11, PR-07 · Partial |
| US-042 · P0 · Internet publication | Bind approved public gateway/tunnel, DNS, TLS and auth. | External HTTPS works only as approved. | Unintended exposure → remove route/tunnel association. | FR-10, FR-11, PR-07 · Partial |
| US-043 · P0 · TLS | Bind certificate or issuer and configure hostname. | Verify chain, hostname and renewal readiness. | Invalid certificate → rollback or remove route; no insecure fallback. | FR-22, PR-07 · Partial |
| US-044 · P1 · SSO protection | Configure explicitly supported OIDC integration and groups. | Authorized sign-in works; anonymous and wrong groups denied. | Lockout → use approved break-glass and revert config. | FR-09, PR-04, PR-05 · Partial |
| US-045 · P1 · Existing identity provider | Register client and configure trust/redirects and group mapping. | Approved login and rejected unassigned user. | Claim or redirect mismatch → revert and retire unused client. | FR-09, PR-04 · Partial |
| US-046 · P0 · Deliver secrets | Provision Secret outside app values; map named key. | Workload consumes fixture; no value in values/logs. | Missing key → correct reference; do not expose payload. | FR-08, FR-21, PR-02 · Partial |
| US-047 · P1 · Rotate secrets | Stage replacement, reload client, verify before revocation. | New credential works; obsolete credential rejected. | Reload fails → use approved overlap or recover with new credential. | FR-21, PR-02 · Partial |
| US-048 · P0 · Tenant isolation | Create namespace/roles and apply supported admission/network policies. | Authorized actions succeed; cross-tenant actions denied. | Selector gap → block rollout; correct labels and retest. | FR-07, PR-01, PR-06 · Partial |
| US-049 · P1 · Limited developer access | Bind scoped role and review all effective grants. | Allowed namespace actions pass; cluster mutations denied. | Excess privileges → revoke binding and review audit. | FR-07, PR-05 · Partial |
| US-050 · P1 · Restrict egress | Apply deny plus explicit approved destinations/DNS. | Positive and negative traffic tests pass. | Required path blocked → review scoped exception, not blanket allow. | FR-07, PR-08 · Partial |
| US-051 · P2 · Sandbox workload | Select approved isolation runtime and test policy. | Workload runs under selected isolation; disallowed access fails. | Runtime incompatible → reject deployment; remove sandbox test only. | FR-06, FR-26, PR-01 · Planned |
| US-052 · P1 · Separate node pools | Bind selectors/tolerations to prepared pools. | Workload lands only on authorized nodes. | No matching node → revert overlay or add approved capacity. | FR-03, PR-22 · Partial |

## Delivery & Portability

User: platform/release operator. Start from verified packages and target inventory; require authorized target contexts and, for GitOps, a ready controller with scoped credential and destination. Documentation/examples: [catalog](../docs/catalog.md), [settings](../docs/settings.md), [lifecycle](../docs/lifecycle.md); Argo/Flux and generator chart examples are synthetic; portability drill samples are planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-060 · P0 · Native Helm | Install standalone package with explicit values and prerequisites. | Correct release owns inventory and passes smoke. | Bad values → fix or roll back; inspect retained data first. | FR-04, FR-27 · Current |
| US-061 · P0 · Argo CD | Render Application from supported pins and approved destination; reconcile. | Expected revision and health, no second owner. | Source/health failure → revert desired state; inspect orphan behavior. | FR-04, PR-14 · Current |
| US-062 · P0 · Flux | Render source and HelmRelease, resolve refs and reconcile. | Expected revision and health, no second owner. | Source/ref failure → revert values; review deletion effects before removal. | FR-04, PR-14 · Current |
| US-063 · P1 · Generate GitOps repo | Materialize scaffold and inspect cluster-default wiring before adoption. | Generated output contains editable defaults and pinned composition, no apply. | Wrong topology → discard generated output and regenerate. | FR-03, FR-04 · Current |
| US-064 · P0 · Existing GitOps repo | Add composition or standalone chart definitions without scaffold. | Only selected target reconciles the pinned release. | Duplicate ownership → stop rollout and remove conflicting intent safely. | FR-04, FR-13 · Current |
| US-065 · P0 · Dev/stage/prod | Use shared base and per-target overlays and credentials. | Stage override changes no other target. | Overlay leak → halt promotion and revert affected change. | FR-24, PR-13 · Partial |
| US-066 · P1 · Multiple clusters | Declare separate destinations and least-privilege registrations. | Update one target; no change in second inventory. | Wrong target → suspend reconcile, audit and revert. | FR-31, PR-03 · Partial |
| US-067 · P1 · Mixed GitOps controllers | Choose different reconcilers in distinct clusters with same intent. | Verify equivalent workload behavior and separate owners. | Ownership overlap → pause affected controller and correct target. | FR-20, FR-31 · Partial |
| US-068 · P0 · Move app across clusters | Prepare new bindings; test unchanged base and separately migrate state. | App works at destination; data validated before cutover. | Target mismatch → keep source serving and revert cutover. | FR-19, FR-32, PR-20 · Planned |
| US-069 · P1 · Move across providers | Replace only environment/provider bindings after compatibility review. | Equivalent app behavior; compare data and base input. | Capability mismatch → reject change and retain source. | FR-19, PR-20 · Planned |
| US-070 · P1 · Helm to GitOps without data loss | Inventory state/owner, rehearse pause and controlled handoff. | One active owner and integrity confirmed. | Ambiguous adoption → stop both writers as planned and restore designated owner. | FR-13, FR-25, PR-14 · Planned |
| US-071 · P1 · Internal registry/mirrors | Inventory chart/image sources and configure supported authenticated mirrors. | Identify same verified artifacts; test with upstream access disabled. | Unmapped reference → stop rollout; fix vetted mirror mapping. | FR-19, PR-09, PR-11 · Partial |
| US-072 · P2 · Fully isolated network | Pre-stage approved artifacts, trust, and internal services in isolated test target. | Install and operate with no external reachability. | External dependency → block promotion; qualify local replacement. | FR-19, PR-11, PR-24 · Planned |

## Operations

User: SRE/operator with scoped change authority. Start with running service and known owners/pins (or clean authorized restore target); require runbook, approved maintenance and verified backup for changes affecting data. Documentation/examples: [lifecycle](../docs/lifecycle.md), [release guide](../docs/release-and-security-updates.md), [production gates](02-production-platform-requirements.md); operate on disposable fixtures before production, with runnable drill examples planned.

| ID / priority / goal | Steps and components | Expected result / check | Error → recovery or removal | Requirements / support |
| --- | --- | --- | --- | --- |
| US-080 · P0 · App logs | Generate fixture event; read workload stream or configured collector. | Correlate event without exposing secrets. | Missing stream → check app output/RBAC; remove only temporary diagnostic config. | FR-23, PR-15 · Partial |
| US-081 · P0 · Metrics | Configure approved scrape/export and emit fixture traffic. | Query expected series for app/target. | Missing series → check endpoint, auth and labels; revert collector change. | FR-23, PR-15 · Partial |
| US-082 · P1 · Traces | Configure instrumented app and optional OTLP backend. | Find trace for fixture request end to end. | Export fails → check trust/endpoint; revert telemetry binding. | FR-23, PR-15 · Partial |
| US-083 · P1 · Alerts | Define consumer thresholds and escalation route. | Test trigger, routing and acknowledgement. | Misroute → remove test alert and correct ownership. | FR-23, PR-16 · Partial |
| US-084 · P0 · Diagnose outage | Inspect workload events, recent changes, dependencies and signals. | Reproduce symptom with safe smoke and identify failing layer. | Inconclusive evidence → preserve diagnostics, escalate, revert only verified change. | FR-26, PR-21 · Partial |
| US-085 · P0 · Backup | Configure provider capture, access and retention; take fixture backup. | Verify completeness, readability and metadata. | Failed capture → keep previous verified backup and investigate. | FR-12, PR-17 · Partial |
| US-086 · P0 · Restore data | Restore verified backup into isolated clean target in provider order. | Integrity and app read/write pass; record recovery measurements. | Restore fails → retain source/backup; retry only after diagnosis. | FR-32, PR-18 · Partial |
| US-087 · P0 · Upgrade chart | Verify artifact, diff versions and rehearse compatible upgrade. | Target version healthy; rollback or restore demonstrated. | Regression → stop promotion and follow recovery plan. | FR-33, PR-25 · Partial |
| US-088 · P1 · Upgrade operator and instances | Inventory CRDs/instances and stage operator/provider changes per supported order. | Controller ready and all representative data transactions pass. | API/storage incompatibility → stop next stage; use provider recovery. | FR-05, FR-33, PR-13 · Partial |
| US-089 · P1 · Survive node loss | Exercise controlled failure in qualified multi-node topology. | Measure service/data outcome against approved targets. | Failure exceeds threshold → restore node/service and reject qualification. | FR-32, PR-19 · Planned |
| US-090 · P1 · Recover in another cluster | Prepare clean target, restore data/config then verify and cut over. | Service integrity and approved recovery criteria met. | Target restore fails → preserve source and avoid split-brain. | FR-32, PR-20 · Planned |
| US-091 · P0 · Remove app, retain data | Review ownership/reclaim rules, remove workload only. | Retained claim or external data remains readable. | Unsafe prune → stop deletion and fix retention first. | FR-25, PR-14 · Partial |
| US-092 · P1 · Decommission app | Inventory routes, identities, workloads and data; obtain deletion approval. | No abandoned active resources; retained evidence and data match policy. | Unknown owner/reference → stop destructive steps; preserve state. | FR-25, PR-23 · Partial |
| US-093 · P1 · Upgrade Kubernetes | Review API/controller/CSI compatibility and rehearse upgrade. | API validation and runtime smoke pass on target version. | Incompatible API → stop upgrade and follow infrastructure recovery plan. | FR-33, PR-24, PR-25 · Partial |
| US-094 · P1 · Recover access after SSO loss | Exercise authorized break-glass in a test outage; restore SSO and close emergency access. | Admin access and audit trail verified; no lingering bypass. | Recovery identity fails → use approved escalation, retain audit. | FR-09, PR-05, PR-21 · Partial |
