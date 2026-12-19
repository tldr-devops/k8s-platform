# ADR-0005: Organize the platform around application outcomes

**Status:** Phase 01 design decision; target implementation and qualification pending.

**Context:** The role-based catalog enables independent adoption, but a package inventory alone does not tell users how to deploy, operate or move an application.

**Decision:** Organize the product around the [application scenarios](../../specs/03-user-scenarios.md). Keep packages opt-in. Workloads declare capabilities, environment owners select compatible managed or external providers, and service lifecycle remains separate from delivery. Publish scenario-based reference examples through versioned public interfaces; internal fixtures and synthetic chart examples are not supported deployment profiles.

**Tradeoff:** A package-first guide remains useful for package lookup but is not the onboarding path. A mandatory bundle would simplify one setup while constraining provider reuse and independent adoption. Maintaining scenario examples adds qualification work per claimed version and target.

**Evidence and acceptance:** Preserve [ADR-0002](0002-role-based-chart-roots.md)'s role grouping; this does not restore retired inventories or installable profiles. Verify a newcomer can follow each claimed reference example through observable success and cleanup without reading internals; verify a managed/external pair as described in [provider requirements](../../specs/06-capabilities-and-providers.md). No new runnable example or binding is certified here.
