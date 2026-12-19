# security

Certificate resources, a native Kubernetes admission baseline and Kyverno
ClusterPolicy resources. cert-manager remains the pinned OCI 1.21.3 subchart
(`features.certManager.enabled`); Kyverno 3.10.0 and Trivy Operator 0.32.1 are
installed only as named, disabled-by-default `platform-apps` catalog pins
(`catalog.kyverno`, `catalog.trivyOperator`) at the same versions and with the
same empty default values. Stage Kyverno and verify its CRDs before applying
any `clusterPolicies` resources from this chart.
The cert-manager dependency uses its canonical lower-case Helm name. Its
upstream overrides now live under `cert-manager` (migrated from `certManager`);
the feature switch remains `features.certManager.enabled`. Keeping the
dependency name lower-case also keeps upstream container names valid in
Kubernetes Pod templates.
`baseline.enabled:true` enables three
ValidatingAdmissionPolicies for workload Pods, Services and HTTPRoutes. They select
only namespaces marked `<global.platform.labels.prefix>/security-profile=workload`.
[`examples/secure-workloads.yaml`](examples/secure-workloads.yaml) opts into the
Pod/Service/route baseline, cluster-wide hostUsers admission defaulting and the
sandbox RuntimeClass. Cluster-wide defaulting requires stable MutatingAdmissionPolicy
v1 on Kubernetes >=1.36 and the served policy/binding GVKs; missing version or
capability fails render. It sets `hostUsers:false` for every Pod CREATE,
including system namespaces, and the validating policy fails closed if the
mutation is unavailable. This can break host-dependent system workloads; review
the recovery procedure before opt-in. The fixed `runsc` RuntimeClass is
scheduled only onto nodes labelled `platform.example.org/runtime=gvisor`; no
host runtime is installed by this chart.

Policies fail closed with `Deny` and `Audit`; bare catalog defaults remain disabled
until explicitly selected. Namespace Pod Security Admission, quota, network policies
and workload RBAC are supplied by `charts/capabilities/tenants/v0`.

See [the security contract](../../../../docs/security.md) for defaults, ownership,
exceptions, user namespaces and the exact scope of API-level tests. Use consumer
values to configure certificate issuers and real secrets; none are generated here.
