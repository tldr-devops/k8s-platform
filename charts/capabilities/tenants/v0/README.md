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

The Kubernetes-created `default` ServiceAccount is not adopted by Helm. The workload admission policy requires `automountServiceAccountToken: false` on Pods; application charts create their own ServiceAccount.
