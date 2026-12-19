# tenants

`foundation.tenants` is a namespace-keyed map for application trust boundaries.
Each tenant receives pinned restricted PSA labels, a bounded ResourceQuota,
LimitRange defaults from `global.platform.resources`, a token-free default
Pod token policy, default-deny networking and DNS-only egress. Optional developer
RoleBindings deliberately exclude routes/policies/RBAC/Secrets mutation.

`foundation.infrastructure` is a separate namespace map for trusted controllers.
These namespaces receive baseline PSA by default and no workload-only quota or
admission constraints. Only explicitly selected node/proxy components need the
`privileged` profile; it must never become a general tenant exemption.

[`examples/secure-workloads.yaml`](examples/secure-workloads.yaml) opts tenant
namespaces into required user namespaces while retaining default-deny egress,
DNS-only egress, quotas, limits, PSA and private-gateway labels. It requires
Kubernetes >=1.36.0. The matching `security` release must have its admission
baseline enabled before workload Pods are reconciled; with the secure overlay,
per-tenant `userNamespaces: false` is rejected rather than becoming a bypass.
Set `foundation.tenants.<name>.sandboxed: true` only for a namespace whose Pods
must use the `runsc` RuntimeClass. The `security` release must have the sandbox
policy and RuntimeClass installed first; other tenant namespaces are not
required to select gVisor.

```yaml
foundation:
  tenants:
    payments:
      tenant: commerce
      owner: payments-team
      groups: [payments-developers]
      gatewayPrivate: true
      gatewayPublic: false
      allowIntraNamespace: false
      userNamespaces: false
  infrastructure:
    access:
      podSecurity: baseline
      gatewayPrivate: true
```

Groups require separately configured Kubernetes API authentication. Tenant app
creation is a shared trust boundary: callers can mount ordinary Secrets/PVCs in
that namespace. See [security.md](../../../../docs/security.md) for restrictions and
network policy ownership. Configure actual namespaces and groups in the separate
consumer repository. The catalog's defaults contain no active tenant.

## Retention and reviewed cleanup

The tenant Namespace and its core guardrails — `tenant-quota`, `tenant-limits`,
`tenant-default-deny` and `tenant-dns` — carry the merged
`global.platform.annotations.common` annotations plus
`helm.sh/resource-policy: keep` and
`argocd.argoproj.io/sync-options: Prune=confirm,Delete=confirm`. Pruning the
Namespace alone would leave an unenforced namespace, so these guardrails are
retained with it instead of being removed automatically on Helm uninstall or
Argo CD prune. Retention only defers automatic removal; it does not block an
explicit, reviewed deletion.

The developer `Role`/`RoleBinding` and the conditional `tenant-explicit-access`
NetworkPolicy deliberately do not carry retention annotations. Removing a
tenant, clearing its `groups`, or clearing
`allowIntraNamespace`/`extraIngress`/`extraEgress` therefore prunes those
grants and allowances normally, so stale access does not outlive its
configuration.

Cleanup of retained guardrails is manual and reviewed. When a tenant is
retired or removed from `foundation.tenants`, or `networkPolicy: false` is
set, guardrails retained from an earlier release are not removed merely by
rendering the new release. A platform administrator must inventory the
namespace, explicitly delete the retained Namespace, quota, LimitRange and
NetworkPolicies as a reviewed unit (or intentionally re-apply replacement
guardrails before removing old ones if the namespace is kept), and record the
decision. Do not assume tenant removal or `networkPolicy: false` already
deleted them.

The Kubernetes-created `default` ServiceAccount is not adopted by Helm. The workload admission policy requires `automountServiceAccountToken: false` on Pods; application charts create their own ServiceAccount.
