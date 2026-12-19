# IMPLEMENTATION PLAN

**Repository:** k8s-platform
**Goal:** Transform into a universal, modular, portable application platform for Kubernetes
**Source:** Approved plan from platform-engineering discovery (session `ses_d7b422cc1ffey9JKVPoJoeLuc7`)
**Phases:** 16 (PHASE 00 – PHASE 15)
**Milestones:** 7 (M0 – M7)

---

## EXECUTOR ROLE-LEVEL MAPPING BY PHASE

| Phase | Primary Executor | Seniority | Supporting Roles |
|-------|------------------|-----------|------------------|
| PHASE 00 | platform-engineer | senior | security-auditor (review), devops-engineer (env validation) |
| PHASE 01 | platform-architect | senior | technical-writer (specs), security-architect (threat model) |
| PHASE 02 | technical-writer | middle | platform-engineer (review), ux-engineer (navigation) |
| PHASE 03 | platform-engineer | middle | technical-writer (examples), qa-engineer (validation) |
| PHASE 04 | devops-engineer | senior | platform-engineer (chart logic), security-auditor (supply-chain) |
| PHASE 05 | qa-engineer | senior | devops-engineer (CI), platform-engineer (test fixtures) |
| PHASE 06 | platform-architect | senior | platform-engineer (implementation), security-architect (config boundaries) |
| PHASE 07 | platform-engineer | senior | qa-engineer (tests), technical-writer (quickstart) |
| PHASE 08 | security-engineer | senior | platform-engineer (integration), platform-architect (contracts) |
| PHASE 09 | platform-engineer | senior | security-engineer (bindings), qa-engineer (recovery tests) |
| PHASE 10 | platform-engineer | middle | observability-engineer (signals), qa-engineer (runtime) |
| PHASE 11 | platform-engineer | senior | gitops-engineer (Argo/Flux), qa-engineer (runtime) |
| PHASE 12 | platform-architect | senior | platform-engineer (implementation), qa-engineer (portability matrix) |
| PHASE 13 | sre-engineer | senior | platform-engineer (charts), security-engineer (credentials) |
| PHASE 14 | platform-engineer | senior | sre-engineer (checklists), security-auditor (compliance) |
| PHASE 15 | platform-architect | senior | all roles (acceptance), release-engineer (verification) |

---

## PHASE 00. Инвентаризация и стабилизация

**Priority:** P0
**Dependencies:** None
**Executor:** platform-engineer (senior)

### Goal
Obtain authoritative understanding of current project state and prepare a safe baseline for changes.

### Tasks

#### TASK-00.01. Инвентаризация
- [ ] Study `AGENTS.md`
- [ ] Study README
- [ ] Study all active specifications
- [ ] Study ADR
- [ ] Study directory structure
- [ ] Enumerate all chart roots
- [ ] Enumerate all local dependencies
- [ ] Enumerate external dependencies
- [ ] Determine existing versions and version lines
- [ ] Study existing workflows
- [ ] Study all build and test scripts
- [ ] Check list of modified, deleted, and new files
- [ ] Determine relationships between incomplete changes
- [ ] Check temporary `tmpcharts-*` directories

Create baseline map:
```
Chart
  → dependencies
  → consumers
  → shared settings
  → examples
  → documentation
  → tests
  → release process
```

#### TASK-00.02. Проверка окружения
Determine presence and compatibility of:
- Git
- Helm
- Python
- Python dependencies
- Go
- Docker or available container runtime
- kubectl
- kind
- Kustomize
- CoreDNS
- envtest
- other tools used by CI

Compare with versions pinned in repository.
Do not install optional tools globally without necessity and approval.

#### TASK-00.03. Первичные проверки
Run existing available checks:
```bash
make validate
python3 scripts/chart_paths.py --list
python3 scripts/sync-common.py --check
python3 scripts/update-gateway-crds.py --check
bash scripts/check-locks.sh
python3 scripts/version-charts.py --base HEAD --check
python3 scripts/platform-release.py --check --base HEAD
```
If dependencies and safe environment available:
```bash
make build
make render
```
Plus targeted GitOps component checks.

Do not update dependencies to mechanically fix initial check errors.

Classify results:
- Current implementation errors
- Incomplete migration errors
- Version mismatches
- Expected uncommitted state check errors
- Missing dependencies
- Network constraints
- Real regressions

#### TASK-00.04. Стабилизация незавершённых изменений
Verify and complete if needed:
- `ci-scope.py`
- `ci-chart-tests.py`
- migration to `tests/render.py`
- publication workflows migration
- removal of old `bootstrap-locks.yaml` references
- common contract migration
- security and sandboxing changes
- platform-apps release metadata consistency
- parent version consistency
- lock file consistency

Delete temporary files only after confirming origin and safety of deletion.

### Definition of Done
- [ ] All existing changes classified
- [ ] Baseline created
- [ ] All initial errors registered
- [ ] No unexplained behavior changes
- [ ] Checks reproducible
- [ ] Blockers list formed
- [ ] User changes preserved

### Constraints
- No host installation without explicit approval
- Use existing approved sandboxes for package installation
- Preserve audit trails
- Do not disable required checks

### Handoff
Baseline state documented, blocker list registered, user changes preserved. Ready for PHASE 01.

---

## PHASE 01. Продуктовая архитектура и спецификации

**Priority:** P0
**Dependencies:** PHASE 00
**Executor:** platform-architect (senior)

### Goal
Define normative platform architecture and measurable capability requirements.

### Tasks

#### TASK-01.01. Обновить архитектурную спецификацию
Modify: `specs/00-overview-and-architecture.md`

Define:
- Project mission
- Target audiences
- Supported scenarios
- Responsibility boundaries
- Architectural layers
- Independent components
- Interaction contracts
- Provider selection rules
- Portability rules
- Resource ownership rules
- Automation boundaries

Separate:
- Current architecture
- Target architecture
- Known limitations
- Non-goals
- Open decisions

Remove from normative part: temporary local test results, dirty workspace info, current incomplete changes.

#### TASK-01.02. Обновить функциональные требования
Modify: `specs/01-functional-requirements.md`

Preserve existing FR-IDs.

Add requirements for:
- stateless workloads
- background workers
- scheduled workloads
- stateful workloads
- application configuration
- application secrets
- application networking
- service bindings
- external services
- multi-environment
- multi-cluster
- portability
- ownership
- observability
- recovery
- upgrades
- independent chart adoption
- usability without repository internals

Each requirement must contain:
```
ID
Title
Requirement
Rationale
Applicable components
Acceptance criteria
Verification method
Implementation status
Limitations
```

#### TASK-01.03. Обновить production requirements
Modify: `specs/02-production-platform-requirements.md`

Preserve existing PR-IDs.

Add:
- Verifiable production readiness criteria
- Platform-owned vs consumer-owned requirements separation
- Minimum operational artifacts
- Upgrade requirements
- Restore requirements
- Backup requirements
- Migration requirements
- Compatibility checks
- Data loss prevention requirements
- Supply chain requirements
- Support status confirmation rules

Do not invent universal SLO, RTO, RPO, capacity for all users.

#### TASK-01.04. Создать каталог пользовательских сценариев
Create: `specs/03-user-scenarios.md`

Transfer and develop agreed scenario registry:

| Group | IDs |
|-------|-----|
| Getting Started | US-001–US-008 |
| Applications | US-010–US-023 |
| Infrastructure Dependencies | US-030–US-039 |
| Networking & Security | US-040–US-052 |
| Delivery & Portability | US-060–US-072 |
| Operations | US-080–US-094 |

For each scenario specify:
- User
- Goal
- Prerequisites
- Initial state
- Steps
- Expected result
- Used components
- Possible errors
- Recovery/deletion procedure
- Related FR/PR
- Documentation
- Examples
- Tests
- Actual support status

#### TASK-01.05. Создать Application Contract
Create: `specs/04-application-contract.md`

Define portable contract:
- identity
- workload type
- image
- command
- arguments
- configuration
- secret references
- resources
- ports
- networking
- probes
- scaling
- persistence
- service dependencies
- security
- scheduling
- observability
- lifecycle

Explicitly define:
- Required fields
- Optional fields
- Default values
- Inheritance
- Override precedence
- Compatibility strategy
- Platform and provider-specific fields
- Rejection on unsupported configuration

Do not introduce new runtime component.

#### TASK-01.06. Создать остальные спецификации
```
specs/
├── 05-configuration-and-inheritance.md
├── 06-capabilities-and-providers.md
├── 07-portability-and-compatibility.md
├── 08-delivery-and-ownership.md
├── 09-lifecycle-and-recovery.md
├── 10-security-model.md
├── 11-testing-and-acceptance.md
├── 12-release-and-versioning.md
└── 13-documentation-requirements.md
```

Mandatory portability requirements:

| ID | Requirement |
|----|-------------|
| PORT-01 | Application independence from specific cluster endpoint |
| PORT-02 | Application/environment configuration separation |
| PORT-03 | No credentials in portable config |
| PORT-04 | Storage selection at environment level |
| PORT-05 | DNS/Gateway selection at environment level |
| PORT-06 | Support for external and managed services |
| PORT-07 | Workload contract independence from GitOps controller |
| PORT-08 | Registry reassignment for declared components |
| PORT-09 | Provider-specific overrides isolation |
| PORT-10 | Documented data portability limitations |
| PORT-11 | Automated portability verification |
| PORT-12 | Explicit diagnostic errors for unsupported combinations |

#### TASK-01.07. Актуализировать ADR
Analyze existing ADR. Create new if needed:
```
docs/adr/
├── 0005-application-first-platform.md
├── 0006-portable-application-contract.md
├── 0007-shared-configuration-ownership.md
├── 0008-capability-provider-boundaries.md
├── 0009-delivery-and-reconciliation-ownership.md
└── 0010-supported-reference-examples.md
```
Numbers chosen after checking actual directory contents.

### Definition of Done
- [ ] Architecture described independent of current implementation
- [ ] Existing FR/PR-IDs preserved
- [ ] User scenarios registered
- [ ] Measurable portability criteria established
- [ ] Application Contract established
- [ ] Shared configuration boundaries fixed
- [ ] Obsolete ADR correctly classified
- [ ] Each target requirement distinguishable from existing functionality

### Constraints
- Separate user-facing claims from internal-only details
- Do not document unsupported behavior as guaranteed
- Follow security-core routing for supply-chain, sandbox, integration, infrastructure, credentials, sensitive changes

### Handoff
Complete normative specifications with measurable criteria. Ready for PHASE 02–04 parallel start.

---

## PHASE 02. README и пользовательская документация

**Priority:** P0
**Dependencies:** PHASE 01
**Executor:** technical-writer (middle)

### Tasks

#### TASK-02.01. Переписать корневой README
Target structure:
```
# k8s-platform
What is k8s-platform?
What can I build with it?
Who is it for?
How it works
Supported environments
Choose your starting point
Quickstart
Deploy your first application
Add platform services
Deployment options
Components and capabilities
Configuration and portability
Security and production readiness
Documentation
Development and contributing
License
```

First screen must answer:
- What is this?
- Why do I need it?
- How to start?
- What is mandatory?
- What is optional?
- Do I need GitOps?
- Can I use existing cluster?
- Where is first app instruction?

Do not use `telemetry-agent` as primary platform introduction scenario.
Before full first app implementation, use only real working example and explicitly mark limitations.

#### TASK-02.02. Создать индекс документации
Create: `docs/README.md`

Provide navigation for:
- Beginner
- Application developer
- Platform administrator
- Operator
- Repository developer

Add "I want to…" scenario map.

#### TASK-02.03. Реорганизовать документацию
Target structure:
```
docs/
├── README.md
├── getting-started/
├── concepts/
├── applications/
├── platform/
├── deployment/
├── environments/
├── operations/
├── reference/
├── contributing/
└── adr/
```

Do not create empty files for structure compliance.
Reuse, rework, or move existing useful documents preserving navigation and fixing internal links.

**Getting started:** overview, prerequisites, choosing deployment, offline preview, local playground, first application, existing cluster.
**Concepts:** architecture, workloads, capabilities, providers, configuration, deployment ownership, portability, lifecycle, glossary.
**Deployment:** Helm, Argo CD, Flux, GitOps repository generation, existing GitOps repository, environments, multiple clusters, restricted networks.
**Operations:** health checks, troubleshooting, upgrades, rollback, backup, restore, migration, disaster recovery, decommissioning.

#### TASK-02.04. Исправить обнаруженные расхождения
Priority fixes:
- `telemetry-agent-standalone` catalog entry
- `delivery` versions
- Old `apps[].fluxValues`
- Flux ConfigMap description
- Obsolete provider-specific composition references
- `applications → application` dependency description
- `platform-apps` version lines
- References to deleted scripts
- References to deleted workflows
- Obsolete shared settings versions
- Documentation vs actual chart ownership consistency
- GitOps presets vs user-ready profiles distinction
- Examples with synthetic endpoints

#### TASK-02.05. Стандартизировать инструкции
Each user guide must contain:
```
Goal
What you will get
Prerequisites
Required permissions
Required resources
Configuration
Installation
Verification
Expected result
Common problems
Updating
Cleanup
Limitations
Related guides
```
For stateful services additionally:
```
Data ownership
Persistence
Backup
Restore
Upgrade risks
Deletion consequences
```

#### TASK-02.06. Создать reference documentation
Prepare:
- Current inventory
- Compatibility matrix
- Provider matrix
- Mandatory dependencies table
- Supported delivery methods table
- Verification status table
- Configuration reference
- Glossary

Prefer deriving dynamic info from primary sources, not manual maintenance in multiple docs.

### Definition of Done
- [ ] README is entry point, not internal architecture retelling
- [ ] User can choose suitable scenario
- [ ] Clear learning sequence exists
- [ ] Links match current structure
- [ ] No old instructions presented as current
- [ ] User and contributor documentation separated
- [ ] Unimplemented capabilities explicitly marked
- [ ] Internal test fixtures are not user interface

### Constraints
- Separate user-facing claims from internal details
- No unsupported behavior documented as guaranteed
- Protect secrets, credentials, PII

### Handoff
User-facing documentation complete and navigable. Ready for PHASE 03.

---

## PHASE 03. Пользовательские примеры и reference-конфигурации

**Priority:** P0
**Dependencies:** PHASE 01, PHASE 02
**Executor:** platform-engineer (middle)

### Tasks

#### TASK-03.01. Создать каталог examples
```
examples/
├── README.md
├── 01-first-application/
├── 02-http-api/
├── 03-background-worker/
├── 04-scheduled-job/
├── 05-application-with-postgresql/
├── 06-application-with-messaging/
├── 07-private-application/
├── 08-public-application/
├── 09-application-with-sso/
├── 10-multi-tenant/
├── 11-observable-application/
├── 12-backup-and-restore/
├── 13-multi-environment/
├── 14-argocd/
├── 15-flux/
├── 16-multi-cluster/
└── 17-portability/
```
Create concrete examples as corresponding functionality is implemented.
Do not add non-working configurations as acting examples.

#### TASK-03.02. Разделить типы примеров
Each example marks its type:
| Type | Purpose |
|------|---------|
| `render-only` | Generated resources demo only |
| `runnable-local` | Full local demo |
| `runnable-configured` | Works after user params provided |
| `production-reference` | Reference config requiring adaptation |
| `experimental` | Unstable functionality |

#### TASK-03.03. Reference profiles
Prepare agreed user example sets:
- playground
- minimal
- development
- single-node
- private
- public
- secure-baseline
- external-services
- multi-cluster
- production-reference

Each profile = set of separate public chart contracts, NOT new mandatory orchestration system.
Do not create second dependency version source.

#### TASK-03.04. Создать эталонное демонстрационное приложение
Select or prepare small safe demo app to verify:
- HTTP
- Configuration
- Secret references
- Readiness
- Version update
- PostgreSQL connection
- Test data read/write
- Basic telemetry

Do not develop complex business app inside platform.
Pin demo component versions.

### Definition of Done
- [ ] User examples separated from internal tests
- [ ] Each example has clear readiness level
- [ ] Every acting example has instruction
- [ ] No hidden dependency on internal test structure
- [ ] Examples usable by automated checks
- [ ] Single demo application defined

### Constraints
- Use existing chart public contracts
- No new dependency version source
- Protect credentials in examples

### Handoff
Runnable examples with clear status markers. Ready for PHASE 07 integration.

---

## PHASE 04. Система сборки и скриптов

**Priority:** P0
**Dependencies:** PHASE 00, PHASE 01
**Executor:** devops-engineer (senior)

### Tasks

#### TASK-04.01. Аудит ответственности скриптов
For each `scripts/` file determine:
- Purpose
- Input data
- Output data
- Dependencies
- Modified files
- Calling workflows
- Used tests
- Duplicate implementation
- Reuse potential

Special attention:
```
chart_paths.py
chart-order.py
ci-scope.py
ci-chart-tests.py
check-locks.sh
sync-common.py
version-charts.py
platform-release.py
refresh-dependencies.sh
```

#### TASK-04.02. Унифицировать внутреннюю логику
Eliminate duplication in:
- Chart discovery
- Dependency resolution
- Graph building
- Build order selection
- External source preparation
- Version selection
- Target scope formation
- Local dependency handling
- Metadata validation

Extract internal Python modules if needed:
```
scripts/lib/
├── catalog.py
├── dependencies.py
├── build.py
├── configuration.py
├── validation.py
├── versioning.py
└── reporting.py
```
Preserve existing script call compatibility.
Do not create library for library's sake — extract only with real reuse.

#### TASK-04.03. Унифицировать Makefile
Unified developer interface:
```
make help
make doctor
make list
make validate
make lint
make build
make render
make test
make test-unit
make test-contract
make test-api
make test-integration
make test-e2e
make test-docs
make test-portability
make package
make verify-release
make lock
make refresh
make clean
make ci
```
Implement only meaningful targets. No dummy targets always returning success.

For each target define:
- Prerequisites
- Required tools
- Network usage
- Check scope
- Possible file changes
- Expected result
- Single chart selection
- Version line selection

#### TASK-04.04. Разделить build, update и release
**Build:** Uses given versions, no declarative dep updates, no tracked file changes, verifies lock availability, reproducibly builds selected components.
**Update:** Explicit execution, updates deps, generates valid locks, updates parent deps, provides changes for review.
**Release:** Verifies specific Git commit, release metadata, versions, package integrity, strict lock contract, no source modifications.

#### TASK-04.05. Устранить hardcoded repositories
Eliminate duplicate Helm repository lists in Makefile and CI scripts.
Use existing chart metadata and allowed source policy.
New mechanism must NOT: allow arbitrary unverified sources, auto-update versions, bypass allowlist, require unrelated repo access for targeted build.

#### TASK-04.06. Обработка временных файлов
Ensure:
- Isolated temp directories
- Correct interrupted build cleanup
- Temp files not detected as charts
- Temp files not in packages
- Safe cleanup of known artifacts only

### Definition of Done
- [ ] Local build and CI use common logic
- [ ] No independent discovery algorithms
- [ ] No unnecessary repository duplication
- [ ] Build does not update declarative versions
- [ ] Release gates not weakened
- [ ] Single chart check possible
- [ ] All supported lines checkable
- [ ] Errors have clear diagnostic messages
- [ ] Changes covered by tests

### Constraints
- Supply-chain security checks for new/changed deps
- Prefer existing approved sandboxes
- Preserve audit trails
- Do not install into main working environment without approval

### Handoff
Unified, reproducible build system with clear phase separation. Ready for PHASE 05.

---

## PHASE 05. Тестовая инфраструктура и CI/CD

**Priority:** P0
**Dependencies:** PHASE 01, PHASE 04
**Executor:** qa-engineer (senior)

### Tasks

#### TASK-05.01. Классифицировать существующие тесты
Split test categories:
```
unit
contracts
render
api
runtime
integration
e2e
security
portability
upgrades
recovery
documentation
```
Implement logical launch separation first.
Physical file reorganization only with benefit and all references updated.

#### TASK-05.02. Улучшить контрактные проверки
Verify for each discovered chart:
- Identity correctness
- Name and version line uniqueness
- Path conformance
- Required files presence
- Values/schema conformance
- Dependency correctness
- Pin correctness
- Local dependency conformance
- Shared settings applicability
- No accidental nested roots
- Minimal example correctness
- No unwanted resources in disabled state

Do not rely exclusively on fixed chart count.

#### TASK-05.03. Добавить документационные тесты
Verify:
- Local Markdown links
- Referenced file existence
- Chart path existence
- Inventory consistency
- YAML example correctness
- Example/schema conformance
- Example rendering
- Script reference currency
- Workflow reference currency
- Documentation for supported scenarios
- No references to obsolete user contracts

Separate external link checks from mandatory deterministic checks.

#### TASK-05.04. Создать E2E-контур
Create reusable single-use isolated cluster testing mechanism.
Requirements:
- Explicit test context
- No accidental user cluster access
- Isolated namespaces
- Limited timeouts
- Diagnostic data collection
- Own resource cleanup only
- No real secrets
- No secrets in logs/artifacts
- Repeatable launch
- Correct error handling

#### TASK-05.05. Обновить CI scope
Ensure correct check selection for changes in:
- Individual chart
- Local library
- Parent dependencies
- Shared settings
- Generator
- Composition
- User examples
- Documentation
- Specifications
- Test infrastructure
- Provisioning
- CI workflows
- Multiple version lines

Infrastructure-only changes should not trigger all expensive checks unnecessarily.
However, shared implementation changes affecting generation or check selection must activate related checks.

#### TASK-05.06. Разделить CI по стоимости
| Category | PR | Main | Schedule | Release |
|----------|-----|------|----------|---------|
| Documentation | Yes | Yes | Yes | Yes |
| Unit | Yes | Yes | Yes | Yes |
| Contracts | Yes | Yes | Yes | Yes |
| Render | Targeted | Targeted | Full | Required |
| API | Targeted | Targeted | Full | Required |
| Runtime | Targeted | Targeted | Full | Required |
| E2E | Targeted | Basic | Full | Required |
| Portability | Targeted | Basic | Full | Required |
| Upgrade | Relevant | Relevant | Full | Relevant |
| Recovery | Relevant | Relevant | Scheduled | Relevant |

Preserve existing Git SHA verification and publication mechanisms.

#### TASK-05.07. Ввести отчёт о покрытии
For each result record:
```
Requirement ID
Scenario ID
Chart
Chart version
Git SHA
Kubernetes version
Environment
Verification level
Result
Evidence
Known limitations
```
Create mechanism for machine-analyzable report.
Do not count skipped tests as successful.

### Definition of Done
- [ ] Checks classified
- [ ] Documentation verified automatically
- [ ] Doc changes activate corresponding CI
- [ ] Safe E2E testing primitives exist
- [ ] Targeted checks don't miss affected deps
- [ ] Requirements/scenarios/tests traceability exists
- [ ] Report captures actual execution results

### Constraints
- Sandbox for untrusted code execution
- Do not disable TLS or security controls
- Preserve audit trails

### Handoff
Classified, cost-aware CI with traceability. Ready for PHASE 06.

---

## PHASE 06. Общая модель конфигурации

**Priority:** P0
**Dependencies:** PHASE 01, PHASE 04, PHASE 05
**Executor:** platform-architect (senior)

### Tasks

#### TASK-06.01. Аудит common contract
Study:
```
charts/generators/gitops-repo/v0/values.yaml
charts/generators/gitops-repo/v0/values.schema.json
charts/compositions/platform-apps/0/1/
scripts/sync-common.py
docs/settings.md
```
For each shared parameter determine:
- Owner
- Default value
- Consumers
- Reading templates
- Reading helper functions
- Inheritance mechanism
- Adapters
- Constraints
- Compatibility

#### TASK-06.02. Определить независимого владельца контракта
Evaluate keeping canonical contract inside optional generator.

Preferred target model:
```
Canonical platform contract
    ├── gitops-repo projection
    ├── platform-apps projection
    ├── standalone chart projections
    └── documentation reference
```
Move source contract to neutral location if needed.

Mandatory conditions:
- Single source of truth
- No manual duplication
- Sparse projections preserved
- No runtime dependency on source repo
- Existing supported values preserved
- Standalone chart autonomy preserved

Do not move solely for file relocation.

#### TASK-06.03. Реализовать строгие правила наследования
Target logical model:
```
Platform
  → Environment
    → Cluster
      → Namespace / Tenant
        → Application
          → Explicit workload values
```
Define exact behavior for:
- Missing field
- Empty object
- Empty array
- `null`
- `false`
- Numeric zero
- List inheritance
- Dict merging
- Inherited value clearing
- Conflicting parameters
- Forbidden overrides
- Unknown parameters

Do not auto-propagate `platform-apps` mechanism to independent Helm releases without separate compatible mechanism.

#### TASK-06.04. Создать реестр адаптеров
For each adapter define:
```
Adapter ID
Component
Supported versions
Input fields
Projected fields
Ignored fields
Priority rules
Security restrictions
Tests
```
Preserve existing telemetry adapters.
Expand support in order: applications, tenants, networking, security, PostgreSQL, messaging, storage, backup.
External charts must not receive shared `global` without explicit support.

### Definition of Done
- [ ] Canonical contract has single owner
- [ ] Every parameter has clear scope
- [ ] Inheritance defined
- [ ] Value clearing defined
- [ ] Supported overrides tested
- [ ] No implicit user credential passing
- [ ] Standalone chart autonomy intact

### Constraints
- Credential binding through configured runtime/secret provider
- Never put secrets in source, Git, model context, logs, URLs, user output
- Verify sensitive recipients and destinations

### Handoff
Single-source configuration model with typed projections. Ready for PHASE 07.

---

## PHASE 07. Универсальный чарт applications

**Priority:** P0 — main product phase
**Dependencies:** PHASE 01, PHASE 05, PHASE 06
**Executor:** platform-engineer (senior)

### Goal
Make `applications` a full-featured means to deploy user apps from container images without writing custom Helm charts.

### Tasks

#### TASK-07.01. Аудит текущего контракта
Study: `charts/capabilities/applications/v0/`

Preserve existing:
- Jobs
- CronJobs
- StatefulSets
- Custom PodSpec settings
- runtimeClassName
- Scheduling
- User namespaces
- Conflict checking mechanisms
- Existing security defaults

Determine extension strategy without breaking existing values.

#### TASK-07.02. Поддержка Deployment
Implement:
- Application name
- Labels
- Annotations
- Container image
- Image version
- Image registry
- Command
- Arguments
- Replicas
- Environment variables
- ConfigMap references
- Secret references
- Container ports
- Startup checks
- Readiness checks
- Liveness checks
- Resource requests
- Resource limits
- Security context
- ServiceAccount
- Image pull secrets
- Volumes
- Volume mounts
- Scheduling
- Update strategy

Support multiple independent apps within chart contract, preserving separate release capability.

#### TASK-07.03. Поддержка Service
Implement:
- Explicit enable
- Port selection
- Stable selectors
- Predictable names
- Multiple ports
- Annotations
- Internal access by default
- No automatic public exposure

Verify no conflicts between multiple releases.

#### TASK-07.04. Конфигурация и секреты
Implement unified rules for:
- Simple variables
- Existing ConfigMaps
- Existing Secrets
- Individual keys
- Config files
- Read-only mounts
- Mutable configuration

No real secrets in public examples.
No universal plaintext credential storage schema.

#### TASK-07.05. Подключение хранилища
Support:
- Ephemeral storage
- Existing PVC
- Managed PVC with explicit mode selection
- StorageClass selection via environment settings
- Read-only and read-write mounts
- Documented deletion consequences

Separate application lifecycle from persistent data lifecycle.

#### TASK-07.06. Расширенные workload-возможности
After base contract stabilization, add as needed:
- Init containers
- Sidecars
- Affinity
- Topology spread
- Disruption budget
- Lifecycle hooks
- Autoscaling integration
- Workload-specific policies

Do not replicate every Kubernetes API field.
Provide controlled contract extension path.

#### TASK-07.07. Тесты applications
Mandatory checks:
- Empty config
- Minimal Deployment
- HTTP application
- Worker
- Multiple applications
- Job
- CronJob
- StatefulSet
- Configuration
- Secret references
- Existing PVC
- Security defaults
- Overrides
- Scheduling
- Sandboxing
- Runtime incompatibility
- Conflicting settings
- Update
- Rollback
- Deletion
- Old values compatibility

#### TASK-07.08. Завершить первый Quickstart
Update:
```
README.md
docs/getting-started/
docs/applications/
examples/01-first-application/
examples/02-http-api/
examples/03-background-worker/
examples/04-scheduled-job/
```

### Definition of Done
- [ ] User deploys container image without own chart
- [ ] App accessible via internal Service
- [ ] Configuration and secret references work
- [ ] Readiness checks work
- [ ] Existing storage supported
- [ ] Old Jobs, CronJobs, StatefulSets still work
- [ ] Application updates
- [ ] Minimal user scenario runtime-verified
- [ ] Quickstart reproducible without repo internals knowledge

### Constraints
- No host installation without approval
- Use approved sandboxes
- Preserve existing security defaults
- Do not disable required checks

### Handoff
Working `applications` chart with runtime-verified quickstart. Ready for PHASE 08.

---

## PHASE 08. Tenants, security, networking и secrets

**Priority:** P0
**Dependencies:** PHASE 06, PHASE 07
**Executor:** security-engineer (senior)

### Tasks

#### TASK-08.01. Tenants
Update: `charts/capabilities/tenants/v0/`

Standardize:
- Namespace creation
- Ownership
- Labels
- Quota
- Limits
- RBAC
- Network isolation
- Security profile application
- Existing namespace usage
- Deletion rules

Prepare scenarios:
- Single developer
- Dev team
- Multiple isolated teams
- System namespaces
- Separate environments

#### TASK-08.02. Security
Update: `charts/capabilities/security/v0/`

Define agreed profiles:
- baseline
- restricted
- sandboxed
- infrastructure

For each specify:
- Affected resources
- Cluster requirements
- Prohibitions
- Exception process
- Actually verified mechanisms
- Environment-dependent limitations

Preserve fail-closed for explicitly chosen incompatible sandbox settings.
Do not add isolation without required prerequisites.

#### TASK-08.03. Networking
Update:
```
charts/capabilities/networking/v0/
charts/crds/gateway-crds/v1/
charts/integrations/cloudflared/v2026/
```

Implement consistent user model:
- internal
- private
- public
- authenticated

Separate user intent from implementation:
```
Application exposure
    → Route binding
    → Gateway
    → DNS
    → TLS
    → Optional identity
    → Optional tunnel
```

Do not allow:
- Implicit public exposure
- Conflicting routes
- Dual resource ownership
- Automatic auth bypass

Preserve centralized platform route control.

#### TASK-08.04. Secrets
Update:
```
charts/capabilities/secrets/v0/
docs/sealed-secrets.md
docs/openbao.md
docs/security.md
```

Define unified user secret reference contract independent of retrieval method.

Prepare instructions:
- Existing Kubernetes Secret
- Sealed Secrets
- OpenBao
- Rotation
- Recovery
- Secret delivery to application
- External secret backend for declared implementations

Analyze all charts for credential leakage into:
- Git
- Values
- Generated ConfigMap
- Helm release data
- CI logs
- Test artifacts
- Generated manifests

For exceptions, define constraints and remediation plan.

#### TASK-08.05. Интеграционные тесты
Verify:
- Tenant creation
- User app launch
- Internal access
- Isolation
- Allowed route
- Forbidden route
- Secret reference handling
- Missing dependency handling
- Implicit public exposure protection
- Required system exceptions preservation

### Definition of Done
- [ ] App launches in isolated namespace
- [ ] App not published without explicit choice
- [ ] Route conflicts handled correctly
- [ ] App gets required secret references
- [ ] Security doesn't depend on user knowing internals
- [ ] Security mechanisms have checks and limits

### Constraints
- Credential access only through approved channels
- Respect classification, retention, privacy, tenant boundaries
- Never put secrets in source, Git, logs, URLs, user output
- Report suspected exposure promptly

### Handoff
Integrated security, tenancy, networking, secrets with runtime verification. Ready for PHASE 09.

---

## PHASE 09. Инфраструктурные сервисы и service bindings

**Priority:** P0/P1
**Dependencies:** PHASE 07, PHASE 08
**Executor:** platform-engineer (senior)

### Tasks

#### TASK-09.01. Определить Service Binding Contract
Define neutral model:
```
Application
    → Service binding
        → Existing external service
        → Existing in-cluster service
        → Platform-managed instance
```
Contract describes:
- Service type
- Address retrieval method
- Endpoint
- Port
- Database/logical resource
- TLS settings
- Credential references
- Owner
- Lifecycle
- Readiness
- Compatibility constraints

Do not create own service bindings operator without separate architectural justification.

#### TASK-09.02. PostgreSQL
Update:
```
charts/capabilities/databases/v0/
charts/instances/postgresql/v18/
```
Implement and verify:
1. External PostgreSQL connection
2. In-cluster PostgreSQL connection
3. Operator installation
4. Prerequisites verification
5. Managed instance creation
6. Application connection
7. Data read/write
8. Application restart
9. Config update
10. Data persistence
11. Backup
12. Restore

Document operator and instance lifecycles separately.

#### TASK-09.03. RabbitMQ и Kafka
Update:
```
charts/operators/rabbitmq-operator/v2/
charts/instances/rabbitmq/v0/
charts/instances/kafka/v4/
```
Ensure:
- Existing broker usage
- New broker installation
- Application connection
- Credential delivery
- TLS
- Send/receive verification
- Data persistence
- Documented recovery limitations
- Operator/instance independence

Preserve and extend existing broker smoke tests.

#### TASK-09.04. Storage
Update: `charts/capabilities/storage/v1/`

Define:
- Existing StorageClass selection
- Platform-provided StorageClass usage
- StorageClass binding to environment
- Access mode requirements
- Reclaim behavior
- Volume expansion
- Portability limitations
- Deletion consequences

#### TASK-09.05. Object storage
Update: `charts/capabilities/object-storage/v0/`

Ensure user scenarios:
- Existing S3-compatible endpoint
- Existing bucket
- Managed bucket with supported provisioner
- Credential delivery
- TLS
- Read/write verification
- Safe app deletion without bucket deletion

#### TASK-09.06. Дополнительные сервисы
Analyze existing external recipes:
- Redis-compatible storage
- Valkey
- NATS
- Other cataloged services

Do not add local wrappers without necessity.
Priority: user docs, correct app connection, verifiable service bindings.

### Definition of Done
- [ ] App uses external PostgreSQL
- [ ] Same app uses managed PostgreSQL
- [ ] Base app config unchanged when provider swapped
- [ ] App connects to supported broker
- [ ] Storage configured at environment level
- [ ] Infrastructure and app lifecycles independent
- [ ] App deletion doesn't implicitly delete external data

### Constraints
- Operator and stateful instance lifecycles separate
- Test recovery, upgrades, deletion safety
- Pin dependency versions; regenerate Chart.lock with Helm
- No forced upgrades or auto-pruning of persistent services

### Handoff
Verified service bindings with provider-agnostic app config. Ready for PHASE 10, 11.

---

## PHASE 10. Observability и autoscaling

**Priority:** P1
**Dependencies:** PHASE 07, PHASE 09
**Executor:** platform-engineer (middle)

### Tasks

#### TASK-10.01. Observability architecture
Update:
```
charts/capabilities/observability/v0/
charts/agents/telemetry-agent/v0/
charts/agents/telemetry-agent-standalone/v0/
```
Separate:
- Application instrumentation
- Collection
- Processing
- Transport
- Backend
- Visualization
- Alerting

Provide for:
- Existing external backend
- Managed backend
- Operator-based agent
- Standalone agent
- Independent signal enablement

#### TASK-10.02. Интеграция приложения
Prepare user scenarios:
- Log viewing
- Metrics retrieval
- Traces retrieval
- Error search
- Application identification
- Namespace/cluster/environment identification
- Telemetry delivery verification
- External receiver connection

Do not make specific observability backend mandatory app dependency.

#### TASK-10.03. Autoscaling
Update: `charts/capabilities/autoscaling/v0/`

Define:
- Manual scaling
- Supported auto-scaling mechanisms
- Dependencies
- Min/max values
- Replica ownership
- Conflicting mechanism handling
- Behavior on autoscaling disable
- Diagnostics

#### TASK-10.04. Runtime verification
Verify:
- App generates observable signal
- Agent receives signal
- Backend receives signal
- App identifiable
- Load change triggers expected scaling in supported scenario

### Definition of Done
- [ ] First app logs accessible per instruction
- [ ] Measurable metrics available in supported config
- [ ] Traces verified for declared scenario
- [ ] External backend work possible
- [ ] Conflicting scaling mechanisms detected
- [ ] Observability not mandatory for app launch

### Constraints
- No mandatory specific backend
- Preserve user choice of observability stack
- Runtime verification in approved sandbox

### Handoff
Observable platform with optional, pluggable backends. Ready for PHASE 11, 12.

---

## PHASE 11. Platform-apps и GitOps

**Priority:** P1
**Dependencies:** PHASE 06–09
**Executor:** platform-engineer (senior)

### Tasks

#### TASK-11.01. Унифицировать модель platform-apps
Update supported lines: `charts/compositions/platform-apps/`

Extract common app composition logic from provider-specific templates:
```
Catalog
  + Preset
  + Applications
  + Topology
  + Shared defaults
        ↓
Resolved application model
        ├── Argo renderer
        └── Flux renderer
```
Preserve:
- Current passive catalog
- Explicit inclusion
- Existing source types
- Existing pin constraints
- Existing supported versions
- Generator independence
- Single release ownership rules

Do not duplicate active app determination algorithm in each renderer.

#### TASK-11.02. Проверка конфликтов
Implement/extend checks:
- Duplicate application names
- Duplicate release ownership
- Generated resource collisions
- Conflicting namespace assignments
- Unsupported source combinations
- Missing source pins
- Unknown adapters
- Circular dependencies
- Conflicting defaults
- Unsupported controller capabilities

#### TASK-11.03. Граф зависимостей и готовности
Describe and implement within confirmed capabilities:
- CRD dependencies
- Operator dependencies
- Namespace dependencies
- Secret dependencies
- Stateful service dependencies
- Bootstrap order
- Ready conditions
- Manual checkpoints
- Argo CD vs Flux differences

Do not claim automatic readiness if only generation order implemented.

#### TASK-11.04. GitOps repository generator
Update: `charts/generators/gitops-repo/v0/`

Define:
- Generated files
- User-owned files
- Bootstrap files
- Editable defaults
- Source pins
- Regeneration behavior
- Existing file behavior
- New cluster addition
- Cluster rename
- Cluster removal
- Platform-apps version update
- Settings migration
- Safe user change preservation

Generator must NOT auto-destroy user-edited files.

#### TASK-11.05. GitOps runtime tests
For Argo CD and Flux separately verify:
1. Test source preparation
2. Controller install in isolated env
3. Configuration creation
4. App installation
5. App state verification
6. Source config change
7. Actual change application
8. Bad config handling
9. Management suspension
10. Safe scenario completion

Test both standalone `platform-apps` and materialized `gitops-repo`.

### Definition of Done
- [ ] Both renderers use agreed app model
- [ ] Provider-specific differences documented
- [ ] Shared defaults applied only via supported adapters
- [ ] No release ownership conflicts
- [ ] Regeneration safe for user files
- [ ] Runtime checks confirm declared GitOps scenarios
- [ ] Existing GitOps repo usage scenario exists

### Constraints
- Native Helm dependencies and conditions
- No custom deployment CLI or controller
- Keep operator/instance lifecycles separate
- Pin dependency versions; commit real Chart.lock

### Handoff
Unified GitOps composition with dual-controller runtime verification. Ready for PHASE 12.

---

## PHASE 12. Проверяемая переносимость

**Priority:** P0 for base portability, P1 for extended
**Dependencies:** PHASE 07–11
**Executor:** platform-architect (senior)

### Tasks

#### TASK-12.01. Подготовить эталонную конфигурацию
Create:
```
examples/17-portability/
├── README.md
├── application/
├── environments/
│   ├── local/
│   ├── development/
│   └── production-reference/
├── providers/
│   ├── external-services/
│   └── managed-services/
└── delivery/
    ├── helm/
    ├── argocd/
    └── flux/
```
Separate:
- Immutable app description
- Infrastructure bindings
- Environment configuration
- Delivery-specific configuration
- Secret references

Avoid duplicating same config across environments.

#### TASK-12.02. Матрица переносимости
Verify same app with changes:
| Change | Allowed to Change |
|--------|-------------------|
| Cluster | Cluster configuration |
| Namespace | Tenant binding |
| DNS domain | Environment networking |
| StorageClass | Storage binding |
| Database provider | Database binding |
| Credentials | Secret reference |
| Image registry | Registry settings |
| Delivery controller | Delivery configuration |
| Replica count | Environment override |
| Resources | Environment override |
| Observability backend | Telemetry binding |

Base application contract must remain unchanged.

#### TASK-12.03. Перенос между двумя окружениями
Verify:
1. Deploy app in environment A
2. Write test data
3. Prepare environment B
4. Transfer configuration
5. Replace environment bindings
6. Transfer data via supported mechanism
7. Launch app
8. Verify data
9. Verify routes
10. Verify secrets
11. Verify availability
12. Verify rollback procedure

Separate:
- Config portability
- Application portability
- Data portability
- Operational procedure portability

#### TASK-12.04. Проверить отсутствие случайных привязок
Identify:
- Hardcoded cluster names
- Mandatory specific domains
- Mandatory specific registries
- Hardcoded StorageClass
- Mandatory provider-specific annotations
- Unjustified cloud feature dependencies
- Implicit node selectors
- Mandatory specific container runtimes
- Config requiring platform sources

Allowed provider-specific values remain in adapters and examples.

### Definition of Done
- [ ] Single portable app exists
- [ ] Works in two verified environments
- [ ] DB binding swap doesn't require app rewrite
- [ ] Networking config swap doesn't require workload rewrite
- [ ] Delivery differences localized
- [ ] Portability limitations documented
- [ ] Transfer scenario automated where safe and reproducible

### Constraints
- Portability as measurable property, not declaration
- PORT-01 through PORT-12 as acceptance criteria
- Automated portability scenarios

### Handoff
Verified portable application with documented constraints. Ready for PHASE 13.

---

## PHASE 13. Backup, recovery и upgrades

**Priority:** P0/P1
**Dependencies:** PHASE 09, PHASE 12
**Executor:** sre-engineer (senior)

### Tasks

#### TASK-13.01. Backup architecture
Update:
```
charts/capabilities/backup/v1/
docs/operations/
```
For each stateful component define:
- Protected data
- Backup mechanism
- Prerequisites
- Credentials
- Backup location
- Retention
- Encryption
- Limitations
- Verification method
- Restore
- Process owner

Distinguish Kubernetes resource backup from product-specific data backup.

#### TASK-13.02. PostgreSQL recovery
Prepare automated scenario:
1. Create test instance
2. Create test data
3. Perform backup
4. Verify completion
5. Create independent restore target
6. Restore data
7. Verify content
8. Connect application
9. Verify operation

Do not destroy source instance for restore demo when independent target sufficient.

#### TASK-13.03. Остальные stateful-сервисы
Prepare similar supported procedures for:
- Kafka
- RabbitMQ
- Persistent volumes
- Object storage
- Sealed Secrets
- OpenBao
- Supported observability backends

If mechanism not implemented or verified, do not claim recovery support.

#### TASK-13.04. Upgrade tests
Verify:
- Application update
- Own Helm chart update
- Upstream dependency update
- Operator update
- CRD compatibility
- Managed instance update
- Data preservation
- Incompatibility handling
- Documented recovery path

Separate platform config update from product major version update.

#### TASK-13.05. Decommissioning
For each resource type prepare procedures:
- Shutdown
- App deletion
- Data preservation
- Route disabling
- Access revocation
- Credential deletion
- GitOps management removal
- Infrastructure dependency removal
- Final data deletion on explicit owner intent

### Definition of Done
- [ ] PostgreSQL restore confirmed by data verification
- [ ] Each stateful service has documented recovery support level
- [ ] Upgrade risks documented
- [ ] Supported upgrade compatibility verified
- [ ] App deletion ≠ data deletion
- [ ] No automatic persistent service pruning

### Constraints
- No forced upgrades or auto-pruning of persistent services
- Test recovery, upgrades, deletion safety
- Pin dependency versions
- Preserve evidence and incident artifacts

### Handoff
Verified backup/restore/upgrade procedures for stateful services. Ready for PHASE 14.

---

## PHASE 14. Production readiness и расширенные окружения

**Priority:** P1/P2
**Dependencies:** Previous functional phases
**Executor:** platform-engineer (senior)

### Tasks

#### TASK-14.01. Reference environments
Prepare instructions for:
- local
- existing Kubernetes
- single-node
- bare metal
- k0s
- managed Kubernetes
- multi-node
- production reference

For each specify:
- Prerequisites
- Mandatory infrastructure capabilities
- External components
- Resource requirements
- Known limitations
- Verified scenarios
- Unverified scenarios

Do not invent numerical resource requirements without measurements or credible source.

#### TASK-14.02. Restricted networks
Separate levels:
1. Offline render
2. Build from prepared dependencies
3. Internal registry
4. Repository mirrors
5. Restricted egress installation
6. Fully disconnected installation

Prepare:
- Dependency inventory
- Image inventory
- Transitive dependency info
- Registry reassignment rules
- Artifact preparation instructions
- Unexpected egress checks

Do not claim fully disconnected support before actual verification.

#### TASK-14.03. Production readiness checklist
Prepare checklist:
- Infrastructure
- Capacity
- Node availability
- Networking
- Storage
- Identity
- MFA
- RBAC
- Tenant isolation
- Secrets
- Monitoring
- Alerting
- Logging
- Backup
- Restore
- Upgrades
- Incident response
- Break-glass
- Release process
- Ownership
- Maintenance
- Service-specific risks

Separate:
- Automated platform checks
- Installation owner checks
- Organizational decisions

#### TASK-14.04. Ревизия всей системы чартов
Verify each discovered chart against quality standard:
- Identity
- Purpose
- Prerequisites
- Schema
- Defaults
- Documentation
- Examples
- Supported versions
- Dependencies
- Security
- Lifecycle
- Portability
- Tests
- Installation
- Update
- Removal
- Limitations

Resolve or register each deviation with justification.

### Definition of Done
- [ ] Reference environment guides complete
- [ ] Restricted network levels documented with verified status
- [ ] Production checklist separates automated/manual/org checks
- [ ] All charts meet quality standard or have registered deviations

### Constraints
- Update chart SemVer, local parent pins, README, schema, tests together
- No forced upgrades or auto-pruning

### Handoff
Production-ready platform with environment-specific guidance. Ready for PHASE 15.

---

## PHASE 15. Финальная интеграция и приёмка

**Priority:** P0 for program completion
**Dependencies:** All applicable phases
**Executor:** platform-architect (senior)

### Tasks

#### TASK-15.01. Проверка документации с позиции новичка
Walk user instructions sequentially using only:
- README
- Documented prerequisites
- Public examples
- Supported user commands

Do not consult templates or internal scripts for missing user info.
Any need to independently search required values in sources = documentation defect.

#### TASK-15.02. Сквозная проверка главного сценария
Execute in disposable test environment:
- [ ] Prepare cluster
- [ ] Verify prerequisites
- [ ] Create tenant
- [ ] Deploy application
- [ ] Get HTTP response
- [ ] Pass configuration
- [ ] Connect secret
- [ ] Connect PostgreSQL
- [ ] Write test data
- [ ] Configure route
- [ ] Verify availability
- [ ] Get telemetry
- [ ] Update application
- [ ] Verify data persistence
- [ ] Create backup
- [ ] Restore data
- [ ] Deploy app in another environment
- [ ] Verify transferred data
- [ ] Delete app without losing persistent data
- [ ] Safely complete test

#### TASK-15.03. Полный regression suite
Execute:
- Unit
- Contracts
- Schema
- Dependency checks
- Lint
- Render
- API validation
- Runtime
- Integration
- GitOps
- Documentation
- Security
- Portability
- Upgrade
- Recovery
- Release verification

Do not run actual publication.

#### TASK-15.04. Финальная матрица поддержки
Build table:
| Scenario | Implemented | Documented | Render | API | Runtime | Integration | Recovery |
|----------|-------------|------------|--------|-----|---------|-------------|----------|

Use actual check results.

Separately list:
- Unsupported capabilities
- Experimental functionality
- Environment limitations
- Unperformed checks
- Known risks
- Follow-up tasks

#### TASK-15.05. Финальный review
Verify:
- No accidental changes
- No credentials
- No temporary artifacts
- No obsolete references
- Version consistency
- Documentation consistency
- Migration guides present
- Release metadata correct
- No unjustified breaking changes
- No duplicate sources of truth
- AGENTS.md compliance

### Definition of Done (Global)
**Documentation:**
- [ ] README explains platform purpose
- [ ] First user scenario reproducible
- [ ] Docs for all supported roles
- [ ] All P0 scenarios documented
- [ ] Docs don't require source reading
- [ ] Examples pass automated checks
- [ ] No contradictions between README, docs, specs, implementation
- [ ] Unverified capabilities not presented as working

**Architecture:**
- [ ] Application Contract defined
- [ ] Platform capability model defined
- [ ] Provider model defined
- [ ] Settings inheritance defined
- [ ] Environment config separated
- [ ] No mandatory specific GitOps controller
- [ ] No mandatory specific cloud
- [ ] Components independently installable
- [ ] Operators and service instances remain separate

**Applications:**
- [ ] Regular HTTP app deploys
- [ ] Worker deploys
- [ ] Jobs/CronJobs work
- [ ] StatefulSets work
- [ ] Config and secret refs work
- [ ] Health checks work
- [ ] Persistent storage works
- [ ] PostgreSQL works
- [ ] Network access configurable
- [ ] App updates work

**Portability:**
- [ ] One app description reused across environments
- [ ] Environment differences isolated
- [ ] DB binding swappable
- [ ] Networking binding swappable
- [ ] Storage binding swappable
- [ ] Delivery settings separated
- [ ] Two-environment transfer verified
- [ ] Data portability limits documented

**Engineering Infrastructure:**
- [ ] Local checks reproduce main CI checks
- [ ] Build separated from dependency updates
- [ ] No duplicate chart discovery
- [ ] Targeted changed-component checks supported
- [ ] Documentation verified
- [ ] User examples verified
- [ ] Backward compatibility violations detected
- [ ] Release gates not weakened
- [ ] All results confirmed or explicitly marked unverified

**Operations:**
- [ ] Lifecycle owners defined for components
- [ ] Stateful service deletion behavior defined
- [ ] Main scenario data restore confirmed
- [ ] Upgrade rules documented
- [ ] Recovery procedures documented
- [ ] Diagnostic instructions exist
- [ ] No production readiness claimed without evidence

### Constraints
- Final report format per PART VII
- Update progress.md per session
- No publication/push/commit/irreversible ops without separate approval

### Handoff
Complete, accepted platform ready for use. Program closure.

---

## PART V. ЗАВИСИМОСТИ И ПОРЯДОК ВЫПОЛНЕНИЯ

Do not execute all phases as single unreviewable change set.
Split work by functionally complete packages.

```mermaid
flowchart TD
    P00["00. Инвентаризация"]
    P01["01. Архитектура и спецификации"]
    P02["02. README и документация"]
    P03["03. Пользовательские примеры"]
    P04["04. Сборка и скрипты"]
    P05["05. Тесты и CI"]
    P06["06. Общая конфигурация"]
    P07["07. Applications"]
    P08["08. Security, tenants, networking"]
    P09["09. Инфраструктурные сервисы"]
    P10["10. Observability"]
    P11["11. GitOps"]
    P12["12. Portability"]
    P13["13. Recovery и upgrades"]
    P14["14. Production readiness"]
    P15["15. Финальная приёмка"]

    P00 --> P01
    P01 --> P02
    P02 --> P03
    P01 --> P04
    P04 --> P05
    P05 --> P06
    P06 --> P07
    P03 --> P07
    P07 --> P08
    P08 --> P09
    P09 --> P10
    P09 --> P11
    P10 --> P12
    P11 --> P12
    P12 --> P13
    P13 --> P14
    P14 --> P15
```

### Recommended Checkpoints

| Milestone | Phases | Outcome |
|-----------|--------|---------|
| M0 — Stable baseline | 00 | Clear, verifiable initial state |
| M1 — Product specification | 01–03 | Architecture, docs, scenarios |
| M2 — Engineering foundation | 04–06 | Unified build, CI, tests, config |
| M3 — First application | 07–08 | Working user application |
| M4 — Application platform | 09–10 | Integrations, services, observability |
| M5 — Portable delivery | 11–12 | GitOps and verified portability |
| M6 — Operational readiness | 13–14 | Recovery, upgrades, operations |
| M7 — Final acceptance | 15 | Confirmed full program result |

Within each milestone, parallel work on independent tasks permitted.
Simultaneous modification of same contracts by multiple executors without coordination forbidden.

---

## PART VI. ГЛОБАЛЬНЫЙ DEFINITION OF DONE

(See PHASE 15 Definition of Done for complete checklist)

---

## PART VII. ФОРМАТ ОТЧЁТА АГЕНТА ПОСЛЕ КАЖДОГО ЭТАПА

```markdown
## PHASE XX — Name

Status: VERIFIED | IMPLEMENTED | BLOCKED

### Completed
- TASK-XX.01 ...
- TASK-XX.02 ...

### Changed Files
- path/to/file
- path/to/file

### Architectural Decisions
- Decision
- Rationale
- Consequences

### Executed Checks

| Check | Result | Note |
|-------|--------|------|
| Unit | PASS | ... |
| Schema | PASS | ... |
| Render | PASS | ... |
| Runtime | NOT RUN | ... |

### Backward Compatibility
- Preserved ...
- Changed ...
- Migration required ...

### Known Limitations
- ...

### Blockers
- ...

### Next Phase
PHASE XX — ...
```

Update `progress.md` each session so next agent continues without rereading full history.

---

## EXECUTION GUIDANCE

Run as unified 8-milestone program, not single massive all-repo modification task.
Critical sequence: **specifications → user contract → verification infrastructure → implementation → end-to-end acceptance**.
Prevents repeated desynchronization of docs, charts, scripts, tests as platform evolves.

**Start with PHASE 00. Do not jump directly to chart rewriting.**
