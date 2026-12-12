# security

Optional cert-manager, Kyverno and Trivy operators, certificate resources and a
native Kubernetes admission baseline. `baseline.enabled:true` enables three
ValidatingAdmissionPolicies for workload Pods, Services and HTTPRoutes. They select
only namespaces marked `<global.platform.labels.prefix>/security-profile=workload`.
The minimal profile enables the baseline without requiring Kyverno.

Policies fail closed with `Deny` and `Audit`; bare catalog defaults remain disabled
until explicitly selected. Namespace Pod Security Admission, quota, network policies
and workload RBAC are supplied by `charts/capabilities/tenants/v0`.

See [the security contract](../../../../docs/security.md) for defaults, ownership,
exceptions, user namespaces and the exact scope of API-level tests. Use consumer
values to configure certificate issuers and real secrets; none are generated here.
