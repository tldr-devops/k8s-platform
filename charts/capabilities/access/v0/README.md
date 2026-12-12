# access

Authentik (official chart) or OAuth2 Proxy. Both opt-in. Authentik uses external PostgreSQL, no bundled database or Redis; Redis was removed upstream in 2025.10. Set `features.authentik.enabled: true` and `authentik.authentik.existingSecret.secretName` to a pre-existing Secret in the Authentik release namespace. The Secret contains `AUTHENTIK_SECRET_KEY`, `AUTHENTIK_POSTGRESQL__HOST`, `AUTHENTIK_POSTGRESQL__USER`, `AUTHENTIK_POSTGRESQL__NAME`, `AUTHENTIK_POSTGRESQL__PASSWORD` (and optionally port/TLS settings); use Sealed Secrets or External Secrets. Two server and worker replicas by default, with PDBs. Configure pod spread and TLS separately. No cluster-wide outpost service account by default; use a reviewed dedicated service account for managed outposts. Do not expose the UI before initial administrator setup.

With `global.platform.identity.enabled: true`, this wrapper creates the Argo CD
OIDC Blueprint automatically: named platform groups, exact redirect, MFA and
secret references. Groups start empty; consumer values supply organization URLs.
See [the complete SSO contract](../../../../docs/authentication.md), including bootstrap,
Secret keys, database environment variables and emergency access.

Defaults use stable namespace `access` and fullname `authentik`, a dedicated
ServiceAccount without API permissions, read-only root filesystem and bounded
temporary `/tmp` and `/media`. Uploaded media is ephemeral; use persistent storage
if that feature is needed. These controller settings do not enable pod user
namespaces automatically. Keep the namespace platform-owned.

See `examples/access-authentik.yaml` and [upstream installation docs](https://docs.goauthentik.io/install-config/).
Install/verify the database and Secret before enabling Authentik. Additional
applications need their own integration adapters; shared login is not automatic
authorization for every upstream chart.
