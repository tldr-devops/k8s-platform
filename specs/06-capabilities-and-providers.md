# Capabilities and providers

A capability is a consumer-visible interface (such as a database protocol, queue, storage class, reachable route, or telemetry receiver); a provider implements it. Delivery selects a reconciliation method, not a service provider. See the [catalog](../docs/catalog.md) for available packages and [operator selection](../docs/operator-selection.md) for current tradeoffs.

| Capability | Application declares | Operator supplies and qualifies |
| --- | --- | --- |
| Database, messaging, object storage | Protocol, required features and binding alias | Managed instance or external endpoint, version, trust, credentials and data lifecycle. |
| Persistent storage | Access, capacity and retention needs | Compatible storage class or existing claim, reclaim policy and recovery mechanism. |
| Routing, TLS and identity | Exposure, port and authentication intent | Gateway, DNS, issuer, identity integration, allowed traffic and availability. |
| Secrets and telemetry | Named references and signal requirements | Secret source or collector/backend, scoped access, rotation or retention. |

**Target:** Select explicitly per environment; unused capabilities provision nothing. Validate API/protocol and required features, readiness, trust, policy, failure behavior and operational support before binding. Isolate implementation options in provider-specific overlays. Separate CRDs, operators and stateful instances by their lifecycle and ownership. External services remain externally owned; binding never implies adoption, automatic failover or data migration. Missing or incompatible required providers fail validation rather than falling back.

**Evidence and acceptance:** Instance charts and provider-specific inputs exist; a uniform selector/binding interface is proposed (FR-17, FR-18). For each advertised binding pair, run the same application transaction against managed and external targets with unchanged base inputs; test denied or incompatible binding, check that external mode creates no provider objects, and qualify state separately under [recovery](09-lifecycle-and-recovery.md).
