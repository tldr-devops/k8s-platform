# access

Identity-specific resources only: the Authentik Argo CD OIDC Blueprint
ConfigMap, the `authentik-runtime` ServiceAccount, and the Cilium foundation
network policies for Authentik and its PostgreSQL database. Nothing is
installed by default (`identity.enabled: false`).

Upstream Authentik (2026.8.5) and OAuth2 Proxy (10.7.4) are no longer bundled
subcharts. Install them as the named, disabled-by-default `platform-apps`
catalog pins `catalog.authentik` and `catalog.oauth2Proxy`, which carry the
same versions and former `authentik`/`oauth2Proxy` values. Stage the upstream
releases separately from this chart: verify the external PostgreSQL database
and the pre-existing Authentik configuration Secret
(`catalog.authentik.values.authentik.existingSecret.secretName`, containing
`AUTHENTIK_SECRET_KEY`, `AUTHENTIK_POSTGRESQL__HOST`, `__USER`, `__NAME`,
`__PASSWORD`; use Sealed Secrets or External Secrets — never inline
`secret_key` or database passwords in Helm values) before enabling Authentik.
The platform-apps Authentik recipe mounts this chart's
`platform-authentik-applications` ConfigMap
(`blueprints.configMaps`); keep that entry and
`serviceAccount.create: false` so the runtime ServiceAccount above stays the
single owner. `identity.authentikRelease` (default `authentik`) must match the
platform-apps Authentik release name selected by the Cilium policies.

With `global.platform.identity.enabled: true`, this chart creates the Argo CD
OIDC Blueprint automatically: named platform groups, exact redirect, MFA and
secret references. Groups start empty; consumer values supply organization
URLs. See [the complete SSO contract](../../../../docs/authentication.md),
including bootstrap, Secret keys, database environment variables and emergency
access.

Defaults use stable namespace `access`, a dedicated ServiceAccount without API
permissions and tokens, and bounded temporary `/tmp` and `/media` upstream
settings in the catalog recipe. Uploaded media is ephemeral; use persistent
storage if that feature is needed. These controller settings do not enable pod
user namespaces automatically. Keep the namespace platform-owned. Do not expose
the UI before initial administrator setup.

See `examples/access-authentik.yaml`, the platform-apps
`presets/minimal-authentik.yaml` overlay (former minimal-profile Authentik
values) and [upstream installation docs](https://docs.goauthentik.io/install-config/).
Additional applications need their own integration adapters; shared login is
not automatic authorization for every upstream chart.
