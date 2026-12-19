# Production readiness and environments

**Status:** Guidance and proposed checklist; not a production certification or support guarantee. See [production requirements](02-production-platform-requirements.md), [portability qualification](07-portability-and-compatibility.md), [test evidence rules](11-testing-and-acceptance.md), and [implementation progress](implementation/progress.md) for scoped results and gaps.

## Environment profiles (TASK-14.01)

Treat each profile as a deployment context to qualify, not a combination known to work. Record prerequisites, infrastructure capabilities, external components, resource sizing evidence, limitations, and verified/unverified scenarios for the exact target. No numeric resource floor is specified here: size from workload measurements and provider requirements.

| Profile | Readiness boundary and qualification notes |
| --- | --- |
| Local | Offline Helm render is useful for template/schema checks only; it does not establish a Kubernetes API, controller, network, storage, or runtime result. |
| Existing Kubernetes | The consumer supplies cluster/API versions, CRDs/controllers, identities, CNI/CSI, storage, DNS and policy. Validate the selected matrix and live prerequisites; no ambient cluster is assumed. |
| Single-node | Treat as a reference/development topology unless the organization explicitly accepts node-loss risk and approves recovery objectives. It is not HA/DR. |
| Bare metal | Treat as an infrastructure variant requiring consumer-selected networking, storage, load-balancing and failure recovery. No bare-metal scenario is verified by this document. |
| k0s | Kubernetes distribution-specific compatibility must be recorded and tested at exact versions; no k0s result is asserted here. |
| Managed Kubernetes | Provider-specific API, identity, network, storage and load-balancer behavior must be qualified; no provider is implied or certified. |
| Multi-node | Record failure domains, placement, capacity and stateful-provider topology; demonstrate the relevant failure and recovery scenario. Multi-node alone is not proof of HA. |
| Production reference | A consumer-approved, versioned inventory and evidence packet across the above dimensions, including live security, backup/restore and upgrade checks. This repository does not provide production certification. |

Common prerequisites and external components are deployment-specific: Kubernetes APIs and required CRDs/controllers, a chosen delivery/reconciliation owner, identity and secret systems, network enforcement, storage, image/dependency sources, monitoring, and organizational operators. Confirm actual requirements in the selected chart/provider documentation. Mark each scenario `verified`, `not verified`, `not run`, or `not applicable`, with exact scope and evidence; never infer one profile's result from another.

## Restricted-network support tiers (TASK-14.02)

These are evidence tiers, not promises that every chart can be installed at each level. Qualify exact chart versions, source revisions, dependency locks, images, tools, and destinations. The tiers are cumulative only where their prerequisites have been separately demonstrated.

| Tier | Meaning | Evidence boundary / current status |
| --- | --- | --- |
| 1. Offline render | Render using inputs already available locally. | Offline renders are recorded in progress; this proves neither dependency availability nor installation. |
| 2. Build from prepared dependencies | Build/render with all exact dependencies already prepared, without resolving missing dependencies remotely. | Not established for the complete chart set: progress records that prepared archives are incomplete. |
| 3. Internal registry | Pull/push artifacts through consumer-managed internal registries. | Planned qualification; inventory and registry reassignment must be verified per component. |
| 4. Repository mirrors | Resolve chart/package sources through approved internal mirrors. | Planned qualification; mirror completeness, integrity and source mapping are unverified. |
| 5. Restricted egress installation | Install with explicitly enumerated, tested egress destinations. | Planned qualification; unexpected egress and allowed/denied network paths need live tests. |
| 6. Fully disconnected installation | Install and operate with no external network access. | Not verified and not claimed. Requires successful clean disconnected installation and runtime checks. |

Before a tier claim, produce versioned inventories of direct and transitive chart dependencies and container images (including init containers, hooks and controllers where applicable); document registry rewrite rules and artifact preparation/transfer/integrity checks; then test unexpected egress and the target installation. A direct chart-source allowlist is not a transitive dependency or image inventory. Missing evidence means unsupported/unverified, not implicitly supported.

## Production readiness checklist (TASK-14.03)

Complete for the exact version, topology, provider, delivery path and enabled services. Record owner, evidence link, outcome and limitation for each applicable item.

| Area | Installation owner checks | Organizational decision |
| --- | --- | --- |
| Infrastructure and capacity | Cluster/API, CRDs/controllers, capacity, node/failure-domain availability and provider prerequisites; measured workload sizing. | Accept topology and residual capacity/node-loss risk. |
| Networking and isolation | Enforcing CNI, DNS, approved/denied flows, ingress/TLS, tenant boundaries and effective RBAC tested in target. | Approve exposure, tenant model and exceptions. |
| Storage and state | StorageClass, reclaim/retention, placement, data ownership and service-specific constraints reviewed. | Approve data classification and retention. |
| Identity and secrets | Identity integration, MFA, RBAC, break-glass, secret references/rotation and access tested; no plaintext credentials in configuration. | Assign identity/security owners and approve access policy. |
| Monitoring and operations | Health signals, alerts, logs, escalation runbook and incident evidence handling tested/configured. | Set SLO/SLI, support hours and escalation ownership; values remain TBD until approved. |
| Backup, restore and upgrades | Provider-specific backup and isolated restore verified; exact upgrade, rollback/fix-forward boundaries rehearsed. | Approve RPO/RTO, recovery risk and change window. |
| Release and ownership | Source/artifact identities, dependencies, approvals, reconciliation owner and resource ownership recorded; deletion/pruning reviewed. | Name release/security approvers and approve ownership/handoff. |
| Service-specific risks | Review the selected provider's compatibility, topology, security, lifecycle and recovery guidance. | Accept documented residual risks and exceptions. |

### Automated platform checks vs human acceptance

- **Automated platform checks:** schema/contract, lint/render, API/admission, scoped runtime and CI checks can establish only their recorded dimensions and exact inputs. A workflow definition is not a run result; a passing render is not readiness.
- **Installation-owner checks:** verify actual cluster configuration, effective policy, capacity, routes, identities, data services, recovery and operational procedures in the target environment.
- **Organizational decisions:** approve exposure, exceptions, support, SLO/SLI, RPO/RTO, retention, risk acceptance and named ownership. These are not inferred from repository defaults.

Do not mark production-ready until required live evidence and approvals are recorded for the specific deployment. Report skipped, unavailable and untested checks explicitly; unresolved items narrow or block the corresponding claim.
