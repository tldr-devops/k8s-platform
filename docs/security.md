# Security foundation

This catalog supplies policy templates. It does not configure the host OS, kubelet,
cloud IAM, encryption of etcd, node firewalls or the VPN account's ACLs.
Use the minimal profile plus explicit consumer values; rollout starts with namespace
classification and policies before admitting application Pods.

## Namespace classes

`tenants.foundation.tenants.<namespace>` creates a workload namespace. The default
prefix is `platform.example.org`; changing it changes all selectors together.
`security-profile=workload` selects the admission baseline. `tenant`, `environment`,
`owner`, `cost-center` and `data-classification` identify responsibility; these are
metadata, not independent authorization grants. Kubernetes namespace labels and
security resources are platform-admin owned.

`tenants.foundation.infrastructure.<namespace>` creates an infrastructure namespace.
It receives pinned PSA labels, defaulting to `baseline`, and can explicitly select
`restricted`. Neither choice enrolls it in the workload ValidatingAdmissionPolicies.
There are no tenant-wide token, read-only-filesystem, user-namespace, quota or
default-deny rules merely because the namespace is infrastructure. Controllers need
API access and explicit per-component network policies. Tailscale proxies require
a narrowly scoped `privileged` namespace; keep tenant apps out of it. An administrator
must review an exception before changing namespace class. Built-in namespaces are
not tenant candidates, and Cilium/CSI/kernel agents keep their own host privileges.

For tenant namespaces, the Namespace, `tenant-quota`, `tenant-limits`,
`tenant-default-deny` and `tenant-dns` carry `helm.sh/resource-policy: keep` and
Argo CD `Prune=confirm,Delete=confirm`, so pruning the Namespace cannot silently
leave an unenforced namespace. The developer Role/RoleBinding and conditional
`tenant-explicit-access` are deliberately not retained, so removing a tenant or
clearing its groups/extra rules prunes stale grants and allowances normally.
Retained guardrails are removed only by explicit, reviewed platform-admin
cleanup when a tenant is retired or `networkPolicy: false` is set; rendering the
new release alone does not delete them. See the tenants chart README.

| Workload default | Effective behavior |
| --- | --- |
| PSA `restricted`, version `v1.34` | Restricts privileged containers, host namespaces/paths, capabilities and seccomp. All enforce/warn/audit versions are pinned. |
| `security.baseline.enabled: false` | No admission policy on a bare chart install; the `secure-workloads.yaml` overlay explicitly enables it. |
| Baseline actions `[Deny, Audit]` | Fail closed for selected workload namespaces; other namespaces are not selected. |
| Non-root | Explicitly validated even when user namespaces relax PSA's non-root checks. |
| Read-only root filesystem | Required for regular, init and ephemeral containers; use named writable volumes. |
| API identity | Pod automount must be explicitly false; projected service-account tokens are denied. The namespace's Kubernetes-created `default` ServiceAccount is not adopted by Helm. |
| Requests/limits | CPU and memory required for regular/init containers; LimitRange provides defaults. |
| Default network | Deny ingress and egress, with only TCP/UDP53 to selected DNS Pods. |
| Intra-namespace traffic | Denied until `allowIntraNamespace: true` or explicit rules are provided. |
| External exposure | ClusterIP with local Pod selectors only; no ExternalName, externalIPs, NodePort, LoadBalancer or Tailscale Service annotations. |
| Routes | Only named platform Gateways permitted by namespace labels; local Service backendRefs; no request mirroring. |
| User namespaces | Opt-in only. The secure overlay enables cluster-wide Pod CREATE defaulting to `hostUsers:false` through stable MutatingAdmissionPolicy v1; the matching VAP fails closed in every namespace, including `kube-*`. No namespaces are excluded. It requires Kubernetes >=1.36 and both served policy GVKs. |

## Effective scope of the minimal profile

The minimal profile has no example workload tenant enabled. Its workload VAPs are
installed and apply when a consumer creates an enrolled tenant; they do not silently
harden every controller in the cluster.

| Namespace(s) in the profile | PSA | Additional protection |
| --- | --- | --- |
| `access` | `restricted` | Authentik/PG component settings and explicit access/database network policies. No workload VAP selection. |
| `public-tunnels` | `restricted` | Cloudflared's own securityContext and network policy when enabled. No workload VAP selection. |
| `argocd` | `baseline` | Component settings, Argo native OIDC/RBAC and the delivery network policy. Controllers keep required Kubernetes API access. |
| `connectivity` | `privileged` | Dedicated Tailscale operator/proxy trust boundary; never allow tenant workloads or tenant write access here. |
| Other declared infrastructure namespaces | `baseline` | Operator-specific RBAC/security settings. No claim of universal egress denial or workload VAP enforcement. |

PSA `restricted` alone does not enforce a read-only root filesystem, disable token
mounts or impose resource budgets. Shared `global.platform.security` values are a
configuration contract: first-party `applications` and `cloudflared` templates map
the opt-in user-namespace setting, but independent upstream chart releases do not
inherit it automatically. Namespace classification and labels must
be created before the dependent Pods/routes. For an existing namespace, review
resource ownership before enrolling it; do not automatically take over a Kubernetes
or another release's ServiceAccount.

## Default resource budgets

LimitRange inherits `global.platform.resources`: requests `100m / 128Mi / 64Mi`
and limits `1 CPU / 512Mi / 1Gi` (CPU, memory, ephemeral storage).
The namespace quota defaults to requests `4 CPU / 8Gi`, limits `8 CPU / 16Gi`,
50 Pods, 10 PVCs, and 100Gi requested storage. Quota limits consumption; it does not
reserve resources or create storage. Override `foundation.defaults.quota` or the
per-tenant `quota` for the actual cluster capacity. Storage/PDB/replication policies
remain component-specific; retained PVCs are not backups.

## Route and identity ownership

`gateway-private=true` is granted by default to tenant namespaces;
`gateway-public=false` is explicit. Gateway `allowedRoutes` and the admission
baseline both check these platform-owned labels. Infrastructure namespaces default
to neither gateway and opt in individually, for example Authentik and Argo CD.
The networking release's
[`private-only.yaml`](../charts/capabilities/networking/v0/examples/private-only.yaml)
also explicitly disables the public Gateway; apply it only after the selected
Gateway API and Cilium CRDs/controllers are ready.
The tenant developer Role can read HTTPRoutes but cannot create or modify them.
Route auth configuration, Gateways, ReferenceGrants, EndpointSlices, NetworkPolicies,
Namespaces, RBAC and ServiceAccounts remain platform-owned.

Admission checks of HTTPRoute backendRefs do not prove that an application
implements OIDC. Platform route configuration must select an implemented native
OIDC integration or an explicit supported external-auth backend. A label saying
`auth=oidc` is not proof. Access to the Argo CD API is separately authorized by its
OIDC group/project RBAC; a successful Authentik login alone grants no Argo admin
rights. Configure Kubernetes API OIDC authentication separately before using these
group names in Kubernetes RoleBindings.

A namespace is a shared application trust boundary. Someone allowed to create Pods
can use ServiceAccounts and mount ordinary Secrets/PVCs available in that namespace,
even without a direct Secret-read RBAC grant. Keep separate trust domains in separate
namespaces, do not store privileged or legacy service-account-token Secrets in tenant
namespaces, and do not grant controller credentials to tenant ServiceAccounts.
Applications needing Kubernetes API access or EKS projected identity tokens need a
reviewed, narrow policy exception; do not simply reclassify the entire tenant as
infrastructure or grant cluster-admin.

## Network enforcement and exceptions

The Kubernetes NetworkPolicy templates require an enforcing CNI. Rules are additive:
a later broad allow can widen access. The catalog's developer Role cannot edit
NetworkPolicies. Do not add the built-in `edit`/`admin` roles or broader GitOps
permissions and assume this restriction remains intact: Kubernetes RBAC grants are
additive. DNS permits only the configured namespace AND Pod labels; it does
not open arbitrary port53 destinations. NodeLocal DNS and DNS using hostNetwork need
an explicit provider-specific rule, not an `0.0.0.0/0` fallback.

`extraIngress` / `extraEgress` are platform-admin controlled Kubernetes rules.
Application-to-database access, OTLP transport, OAuth issuer access and external APIs
are granted per integration. The baseline does not grant all cluster namespaces or
all RFC1918 networks access. Native NetworkPolicy does not fully isolate node-originated
traffic or the node host itself; enforce host/firewall/cloud-metadata protection in
Cilium/host/cloud configuration and verify actual dataplane behavior.

## User namespaces and sandboxing

Common chart values keep `global.platform.security.userNamespaces.enabled:false`
for compatibility. The secure GitOps stage opts in the security and tenant
releases with
[`charts/capabilities/security/v0/examples/secure-workloads.yaml`](../charts/capabilities/security/v0/examples/secure-workloads.yaml)
and
[`charts/capabilities/tenants/v0/examples/secure-workloads.yaml`](../charts/capabilities/tenants/v0/examples/secure-workloads.yaml).
On Kubernetes >=1.36, the security chart renders a stable
`MutatingAdmissionPolicy`/Binding that writes `spec.hostUsers:false` for every
new Pod in every namespace, including `kube-system`, `kube-public` and
`kube-node-lease`. It deliberately normalizes an explicit `true` to `false` as
well as defaulting an omitted field. A matching `ValidatingAdmissionPolicy`
with `failurePolicy: Fail` denies any non-false Pod if the mutation cannot be
applied. There is no namespace exclusion, API fallback or runtime fallback. Older
Kubernetes or a cluster that does not serve both
`admissionregistration.k8s.io/v1/MutatingAdmissionPolicy` GVKs fails render.
The mutation applies to Pod CREATE only; it does not rewrite existing Pods.

This cluster-wide change can break CNI/CSI, host-network, privileged or
host-mount system workloads and any upstream chart that cannot run with a user
namespace. The repository has no target cluster or namespace inventory, so no
system compatibility is claimed. In particular, Argo CD and Authentik Pods are
also mutated; they are not exempted by their infrastructure labels. Before
enabling this overlay, audit every node/system namespace and validate runtime,
kernel, CRI and storage compatibility.

If the admission default causes system recovery failures, use the authorized
out-of-band cluster owner to disable `hostUsersDefaulting.enabled` and
`global.platform.security.userNamespaces.enabled` in the security release and
each affected first-party workload release, then reconcile the security release
to remove the MAPI/VAP. If GitOps cannot reconcile, use its already-authorized
native Helm/bootstrap owner out-of-band. Existing Pods are not mutated
retroactively; recreate affected Pods under restored values. This rollback
procedure is documentation only and was not executed.

The baseline Pod and Service VAPs select workload namespaces; the HTTPRoute VAP
also selects explicitly labelled infrastructure namespaces so Authentik and Argo
routes receive the same gateway permission check. The `applications` chart explicitly sets `hostUsers:false`
on its Job/CronJob/StatefulSet PodSpecs when opted in; Cloudflared has the same
mapping. Third-party Helm values are not rewritten, but their created Pods are
still subject to the cluster-wide admission mutation and validation.

`tenants.foundation.tenants.<name>.sandboxed:true` labels only that namespace
`<prefix>/sandbox-runtime=gvisor`. With `security.sandbox.enabled:true`, the
security chart creates a `node.k8s.io/v1` `RuntimeClass` named `runsc`, handler
`runsc`, scheduled only onto nodes labelled
`platform.example.org/runtime=gvisor`, plus a VAP that requires
`spec.runtimeClassName: runsc` only in sandbox namespaces. Other tenant
namespaces are not required to use gVisor. The RuntimeClass is an offline API
configuration object; it does not install gVisor on nodes. If the class/handler
or a labelled node is missing, there is no default-runtime fallback. The
render-only Pod values are in
[`charts/capabilities/applications/v0/examples/gvisor-sandbox.yaml`](../charts/capabilities/applications/v0/examples/gvisor-sandbox.yaml).

The pinned k0s/Ubuntu provisioning example is
[`gvisor-runsc-k0s.md`](gvisor-runsc-k0s.md). Its host target is a narrow example,
not evidence that the repository's actual workers use that OS or k0s build.

Stable API support is not proof of node support. Verify the Linux kernel,
container runtime, user-namespace configuration, every CSI/volume type and
ownership path, backups and recovery with actual workloads before opt-in. The
RuntimeClass's scheduling selector is not evidence that any node has gVisor
installed; this repository performs no host installation or live readiness test.

## Tests and rollout

`tests/ci-security-admission.py` exercises actual API server admission with server
side dry-run Pods, Services and HTTPRoutes. Run it against disposable CI clusters,
not a shared environment. It does not test CNI packet paths, Authentik login, node
filesystem support, persistence or HA. The test namespace has no quota because a
bare envtest API server lacks a controller-manager to initialize quota status.
A real cluster should also verify `ValidatingAdmissionPolicy.status.typeChecking`
and perform DNS, allowed-route, blocked-route and cross-tenant packet tests.

Migration from 0.6 removes implicit all-namespace traffic and broad gateway namespace
ingress from tenants. The old `gatewayNamespace` field remains accepted only for
values compatibility; routes now require the explicit gateway integration policy.
Apply new policies in a controlled rollout after checking existing application
securityContext and egress needs. `tenantPolicies` is a legacy opt-in host-network
check; the new workload baseline is `security.baseline`.

## Primary references

- [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
- [ValidatingAdmissionPolicy](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)
- [NetworkPolicy behavior and limitations](https://kubernetes.io/docs/concepts/services-networking/network-policies/)
- [Multi-tenancy and access control](https://kubernetes.io/docs/concepts/security/multi-tenancy/)
- [ServiceAccounts and projected tokens](https://kubernetes.io/docs/concepts/security/service-accounts/)
- [User namespace prerequisites](https://kubernetes.io/docs/concepts/workloads/pods/user-namespaces/)
