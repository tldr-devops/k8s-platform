# delivery

This chart does not install Argo CD, Rollouts, Workflows or Flux. Their existing
upstream recipes remain disabled by default in the
[`platform-apps` catalog](../../../compositions/platform-apps/0/1/README.md).
The delivery chart retains the platform-owned Argo CD OIDC/RBAC ConfigMaps,
Argo CD foundation Cilium policies, and optional WorkflowTemplate/CronWorkflow
resources.

Set `identity.enabled: true` with the default `sso.manageConfigMaps: true` to
render the identity ConfigMaps. The chart owns `argocd-cm` and
`argocd-rbac-cm`; leave `argoCd.configs.cm.create` and
`argoCd.configs.rbac.create` false. Shared SSO fields come from
`global.platform.identity`, and `identity.namespaceOverride` must match
`global.platform.identity.argocd.namespace`. The Cilium policies select the
catalog Argo CD release using `identity.argocdRelease` (default `argocd`) and
the pinned recipe's default component labels. They assume the default bundled
Redis topology and disabled `commitServer`; changing the controller release or
component topology requires matching selectors and independently reviewed
replacement policies. Native OIDC also requires Dex to be disabled in the
controller recipe; set `identity.dexEnabled: true` to make this chart fail
closed if that external setting is changed.

Defaults disable local admin, anonymous access and browser exec; unknown groups
have no rights. For initial setup/recovery use Kubernetes core mode until SSO
is available. Controller sizing and settings belong to an opt-in platform-apps
overlay, not this chart. The minimal profile's former settings are preserved in
[`argocd.yaml`](../../../../profiles/minimal/platform-apps/argocd.yaml),
[`argocd-single-node.yaml`](../../../../profiles/minimal/platform-apps/argocd-single-node.yaml)
and [`delivery-identity.yaml`](../../../../profiles/minimal/delivery-identity.yaml).
See [authentication and bootstrap](../../../../docs/authentication.md).

See `values.yaml` and `values.schema.json` for the configuration contract. This
chart has no dependencies or Chart.lock.
