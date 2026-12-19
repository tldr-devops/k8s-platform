# ADR-0007: Separate delivery from workload and reconciliation ownership

**Status:** Records current source architecture and Phase 01 acceptance targets. Supersedes [ADR-0003](0003-provider-specific-composition-charts.md) for composition topology and its umbrella-derived configuration model; does not supersede [ADR-0004](0004-helpers-chart-identity.md)'s package identity decision.

**Context:** Native Helm, Argo CD and Flux have distinct lifecycle semantics. Treating them as a switch risks competing owners or accidental data deletion.

**Decision:** Keep standalone Helm, a single opt-in `platform-apps` composition for native Argo/Flux descriptors, and optional `gitops-repo` scaffolding. Do not revive a native umbrella, provider-specific composition packages or the retired mode switch. Choose one active owner per release/object. Bootstrap and scaffolding do not transfer workload ownership. Preserve source-specific pins and controller-specific readiness and deletion semantics.

**Tradeoff:** Shared workload intent avoids duplication; controller-specific delivery still needs separate checks and an explicit, rehearsed handoff. No in-place alias or automatic adoption is implied, and historical artifacts are not changed.

**Evidence and acceptance:** [Delivery requirements](../../specs/08-delivery-and-ownership.md) describe current chart source and offline smoke coverage. Confirm pin placement and destination isolation in rendered output; require independent live readiness, deletion and data-preservation evidence before claiming controller or ownership transition support.
