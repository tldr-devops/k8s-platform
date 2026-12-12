# delivery

Argo CD, Rollouts, Workflows and optional Flux controllers. Each dependency is
opt-in. A release must have one installation owner.

Argo CD uses stable namespace/fullname `argocd`. When shared identity is enabled,
the wrapper maps Authentik settings into native Argo OIDC and group RBAC.
`sso.manageConfigMaps: true` owns `argocd-cm` and `argocd-rbac-cm`; the corresponding
upstream `configs.*.create` switches are false to avoid duplicate resources.

Defaults disable local admin, anonymous access and browser exec; unknown groups
have no rights. For initial setup/recovery use Kubernetes core mode until SSO
is available. Controller resources have requests/limits; this is independent
of tenant pod policies. See [authentication and bootstrap](../../../../docs/authentication.md).

See `values.yaml` and `values.schema.json` for the configuration contract. Build dependencies with `helm dependency build` after committing a Helm-generated lock; see the root README for first-time packaging.
