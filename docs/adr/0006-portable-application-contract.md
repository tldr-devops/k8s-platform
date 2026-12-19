# ADR-0006: Use a versioned values contract with explicit configuration ownership

**Status:** Phase 01 design decision; new contract is proposed, not implemented.

**Context:** Current packaged defaults and projections cover specific charts, not a universal workload interface. Standalone Helm and composition consumers must remain compatible.

**Decision:** Use an opt-in [Application Contract](../../specs/04-application-contract.md) validated at schema/render time, without a new CRD, controller or CLI. Maintainers own schema and projections, application owners own base workload intent, and operators own environment policy, provider bindings and credentials. Keep existing standalone semantics and the scoped `platform-apps` resolver; new precedence applies only to the new interface and cannot bypass required policy.

**Tradeoff:** A shared base with explicit overlays requires additional schema and compatibility checks, but avoids both fragmented provider-specific app definitions and a mandatory runtime dependency. Keep the existing contract available until consumers choose a documented migration.

**Evidence and acceptance:** [Configuration requirements](../../specs/05-configuration-and-inheritance.md) record current projections and legacy-render acceptance; [PORT criteria](../../specs/07-portability-and-compatibility.md) define proposed qualification. Validate unchanged base intent across targets and reject ambiguous legacy/new inputs without changing resource ownership or persistent identity.
