# Security model

**Trust boundaries:** Repository and artifact inputs cross into the publisher and reconcilers; credentials and deployment authority remain scoped to approved environments. Cluster operators own controllers, cluster-wide policy, and namespace classification. Tenant deployers may manage assigned workloads but not shared controllers, cross-tenant policy or credentials. Applications consume only the service access and Secret references they need. The [security guide](../docs/security.md) documents current scope; production requirements PR-01–PR-11 and PR-23 govern qualification.

| Threat | Target control | Acceptance |
| --- | --- | --- |
| Privilege crossover | Least privilege, restricted workloads by default on the proposed contract, separate infrastructure namespaces and documented exceptions. | Test allowed actions and denied cluster/cross-tenant actions with effective roles and admission. |
| Unintended exposure | No external route by default on the proposed contract; explicitly approve Gateway, TLS, auth and egress. | Exercise allowed and denied paths on enforcing CNI and verify live identity policy; labels and render alone are insufficient. |
| Secret exposure | Reference consumer-owned credentials; scope access and rotate without leaking values into Git, renders or diagnostics. | Inspect sanitized artifacts and exercise rotation/revocation. Review chart-specific exceptions separately. |
| Untrusted artifacts | Verify publisher, identities and dependencies; separate untrusted validation from publishing credentials. | Require exact-candidate evidence under [release controls](12-release-and-versioning.md). |
| Lockout | Establish approved, audited independent emergency access with revocation and escalation. | Rehearse SSO outage and close emergency access; retain audit evidence. |

Current admission is opt-in and namespace-scoped. The [admission test source](../tests/ci-security-admission.py) and [authentication test source](../tests/test_auth_render.py) cover selected checks only; they do not prove tenant runtime isolation, live SSO/MFA or sandbox enforcement for a given installation. Exceptions require a named owner, justification, scope, expiry and compensating control; they do not become platform defaults.
