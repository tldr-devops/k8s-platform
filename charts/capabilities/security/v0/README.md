# security

Certificate resources, a native Kubernetes admission baseline and Kyverno
ClusterPolicy resources. cert-manager remains the pinned OCI 1.21.3 subchart
(`features.certManager.enabled`); Kyverno 3.10.0 and Trivy Operator 0.32.1 are
installed only as named, disabled-by-default `platform-apps` catalog pins
(`catalog.kyverno`, `catalog.trivyOperator`) at the same versions and with the
same empty default values. Stage Kyverno and verify its CRDs before applying
any `clusterPolicies` resources from this chart.
`baseline.enabled:true` enables three
ValidatingAdmissionPolicies for workload Pods, Services and HTTPRoutes. They select
only namespaces marked `<global.platform.labels.prefix>/security-profile=workload`.
The minimal profile enables the baseline without requiring Kyverno.

Policies fail closed with `Deny` and `Audit`; bare catalog defaults remain disabled
until explicitly selected. Namespace Pod Security Admission, quota, network policies
and workload RBAC are supplied by `charts/capabilities/tenants/v0`.

See [the security contract](../../../../docs/security.md) for defaults, ownership,
exceptions, user namespaces and the exact scope of API-level tests. Use consumer
values to configure certificate issuers and real secrets; none are generated here.
