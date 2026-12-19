# Platform specifications

| Document | Use it to find |
| --- | --- |
| [00 — Architecture](00-overview-and-architecture.md) | Mission, current boundaries and target architecture. |
| [01 — Functional requirements](01-functional-requirements.md) | Stable FR IDs and product acceptance criteria. |
| [02 — Production requirements](02-production-platform-requirements.md) | Stable PR IDs, responsibilities and qualification gates. |
| [03 — User scenarios](03-user-scenarios.md) | Supported scope, proposed paths and test expectations by US ID. |
| [04 — Application Contract](04-application-contract.md) | Proposed portable values contract and compatibility rules. |
| [05 — Configuration and inheritance](05-configuration-and-inheritance.md) | Shared values ownership, precedence and legacy boundaries. |
| [06 — Capabilities and providers](06-capabilities-and-providers.md) | Service selection and binding boundaries. |
| [07 — Portability and compatibility](07-portability-and-compatibility.md) | PORT-01–PORT-12 and qualification scope. |
| [08 — Delivery and ownership](08-delivery-and-ownership.md) | Reconciler responsibilities and handoff limits. |
| [09 — Lifecycle and recovery](09-lifecycle-and-recovery.md) | Stage, upgrade, migrate, back up, restore and retire. |
| [10 — Security model](10-security-model.md) | Trust boundaries, controls and evidence. |
| [11 — Testing and acceptance](11-testing-and-acceptance.md) | Evidence levels and claim criteria. |
| [12 — Release and versioning](12-release-and-versioning.md) | Artifact identity, compatibility and promotion. |
| [13 — Documentation requirements](13-documentation-requirements.md) | User guides, examples and publication claims. |
| [14 — Production readiness and environments](14-production-readiness.md) | Reference-environment boundaries, restricted-network tiers and owner checklist. |

Architecture decisions: [application-first platform and examples](../docs/adr/0005-application-first-platform.md), [portable contract and configuration ownership](../docs/adr/0006-portable-application-contract.md), and [delivery and reconciliation ownership](../docs/adr/0007-delivery-and-reconciliation-ownership.md).

For deployment, start with the [project README](../README.md) and [chart catalog](../docs/catalog.md). Use chart-version documentation for current interfaces. Proposed specifications are not deployable inputs; source, render and runtime evidence are distinct. See [progress](implementation/progress.md) for local review results and outstanding remote validation.
