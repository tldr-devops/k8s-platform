# Shared identity: Authentik → Argo CD

`global.platform.identity` is the catalog SSO contract. The current source includes an Authentik → Argo CD adapter; its render and structure checks do not prove a live login. Each following application needs its own OIDC/SAML adapter and its own roles: an HTTP header or gateway login does not replace API authorization.

## What is configured automatically

With `identity.enabled: true` and the corresponding application, controller
and database sources staged as separate releases:

1. `access` mounts into the Authentik Blueprint: a confidential OAuth2/OIDC provider, the Argo CD application, two empty groups, scope `groups`, and group bindings that are allowed.
2. For the application, MFA is required: TOTP or WebAuthn with user verification. A user without a registered factor is refused. The standard Authentik authentication flow requires MFA registration at the first regular login; the Blueprint changes `default-authentication-mfa-validation` from skip to configure and adds TOTP/WebAuthn enrollment stages. This also protects login to the Authentik admin UI. Consumer-specific flows are verified separately by the consumer.
3. `delivery` creates the unique `argocd-cm` and `argocd-rbac-cm`. The built-in Argo CD OIDC client is used; Dex is disabled.
4. Local `admin`, anonymous access, and the web terminal are disabled. `policy.default: role:none` grants no rights to unknown groups.
5. `platform-admins` gets `role:admin`; `platform-viewers` gets read-only access to Applications and AppProjects from `identity.argocd.projects`. Logs/exec, sync, and repository/cluster credentials are not granted to the viewer.

These are privileged Argo CD administrators, not tenants. The group and project list is configured by the consumer. A tenant admin must not be in `platform-admins`. An AppProject with allowed repositories/destinations is created separately: SSO does not allow arbitrary sourceRepos and destinations.

## Shared values

```yaml
global:
  platform:
    identity:
      enabled: true
      provider: authentik
      namespace: access
      baseURL: https://auth.example.test
      issuerURL: ''
      argocd:
        namespace: argocd
        url: https://argo.example.test
        clientId: argocd
        applicationSlug: argocd
        adminsGroup: platform-admins
        viewersGroup: platform-viewers
        projects: [platform]
        clientSecretRef: {name: argocd-oidc, key: clientSecret}
        rootCA: ''
```

An empty `issuerURL` is computed as `baseURL/application/o/applicationSlug/`. The Blueprint uses this per-provider issuer; a mismatched override is forbidden. `identity.clientId` from the old shared contract is preserved for other adapters; Argo uses its own `identity.argocd.clientId`.

URLs must be HTTPS, without a path prefix. A self-signed **trusted** internal CA is acceptable: its PEM is set via `identity.argocd.rootCA`, and the trust root is installed on user devices. Certificate verification is not disabled. `rootCA` is the public certificate; no private key is needed in values.

Internal DNS must resolve the same issuer hostname from the browser and from the Argo CD Pod. Split DNS changes the destination address, but not the issuer URL. Both UIs should by default be published only on the private gateway. For HTTPS, no public DNS record or public access is required.

## Secrets — references only

The consumer creates these through ESO / Sealed Secrets / its own secret backend:

| Namespace / Secret | Key | Purpose |
|---|---|---|
| `access/authentik-config` | `AUTHENTIK_SECRET_KEY` | Persistent Authentik key; store and restore with the DB |
| `access/authentik-config` | `PLATFORM_ARGOCD_CLIENT_SECRET` | Secret of the confidential OIDC client |
| `argocd/argocd-oidc` | `clientSecret` | The same OIDC secret; the Secret must have the label `app.kubernetes.io/part-of: argocd` |
| `access/authentik-db-app` | `password` | Password of the separate `authentik` user; may be created by CNPG |
| `access/authentik-db-ca` | only `ca.crt` | Created by CNPG; public CA for verifying the PostgreSQL server |

`catalog.authentik.values.authentik.existingSecret.secretName: authentik-config` (platform-apps recipe; the minimal preset sets this). The OIDC secret is not generated at Helm render, does not land in a ConfigMap, and is not read through `lookup`. The Blueprint receives it via `!Env`, Argo via `$argocd-oidc:clientSecret`. Each Secret has one owner.

In the official Authentik chart, `existingSecret` **completely** replaces the generated configuration. Settings `authentik.authentik.postgresql.*` do not create the needed environment variables in this case. For CNPG, the `minimal-authentik` platform-apps preset sets the same block for `catalog.authentik.values.server.env` and `catalog.authentik.values.worker.env`; the separate `minimal-authentik-database-controllers` overlay enables the pinned controller sources:

```yaml
env:
  - {name: AUTHENTIK_POSTGRESQL__HOST, value: authentik-db-rw}
  - {name: AUTHENTIK_POSTGRESQL__PORT, value: '5432'}
  - {name: AUTHENTIK_POSTGRESQL__NAME, value: authentik}
  - {name: AUTHENTIK_POSTGRESQL__USER, value: authentik}
  - name: AUTHENTIK_POSTGRESQL__PASSWORD
    valueFrom:
      secretKeyRef: {name: authentik-db-app, key: password}
  - {name: AUTHENTIK_POSTGRESQL__SSLMODE, value: verify-full}
  - {name: AUTHENTIK_POSTGRESQL__SSLROOTCERT, value: /postgres-ca/ca.crt}
```

An alternative is to put all `AUTHENTIK_POSTGRESQL__*` into the existing config Secret. Do not use both at once: explicit `env` takes priority. The chart-owned `minimal-authentik` preset sets `sslmode=verify-full` and mounts the CA from `authentik-db-ca`: TLS to PostgreSQL verifies both the chain and the server name. The volume projects **only `ca.crt`** via `secret.items`; `ca.key` from the CNPG-managed Secret is not passed to the application. The CA volume is mounted read-only at `/postgres-ca`. The Secret appears after creating `Cluster/authentik-db`; with operator-managed CA, do not prepare your own Secret with this name. The hostname `authentik-db-rw` corresponds to the service of this Cluster; when changing the endpoint or using your own certificates, verify SAN and CA. When overriding `volumes` / `volumeMounts` lists, also preserve `/tmp` and `/media` from that preset. For an external database, set its endpoint, TLS trust, and separate credentials. The PostgreSQL superuser is not granted to the application. Variables and mounts are checked against the Authentik chart/config and the CNPG contract; a real TLS handshake, CA rotation, and reconnection require live verification.

OIDC rotation: update both Secrets from one source, restart the Authentik worker (environment variables are not updated on a running Pod), verify Blueprint success and a new login. Rotation affects active logins; it is a managed operation, not independent generation of two passwords. The Blueprint reconciler runs in Authentik; no separate Kubernetes operator for providers is created here.

## Bootstrap without depending on a working SSO

1. Prepare namespaces, DNS, trusted TLS, and Secret references. Apply the
   `minimal-authentik-database-controllers` platform-apps overlay for
   CloudNativePG 0.29.2 and Barman Cloud 0.9.0, then wait for their CRDs and
   deployments. Install the separate `postgresql` chart 18.0.0 instance using
    consumer-specific per-chart values; verify the `authentik-db` Cluster, the
   existing `authentik-backups` ObjectStore and `authentik-db-app` / CA Secrets.
2. Install Authentik and wait for a healthy Blueprint. Initial Authentik setup is performed over the private URL via the official initial setup flow. No bootstrap password or token is created in the repository.
3. Create a personal administrator, register MFA, and add them to `platform-admins`. Verify access from another browser/session.
4. Bootstrap Argo CD with the existing catalog recipe through an already available owner (for example Flux or a reviewed native Helm install); an Argo-delivery `Application` itself requires an existing Argo CD controller. The first login is SSO. For bootstrap Applications, use a separate, short-lived Kubernetes kubeconfig.
5. Verify refusal for a user without a group, viewer without sync, and the MFA challenge.

When the IdP is unavailable, emergency access is a separate protected kubeconfig and `argocd --core`, per Kubernetes RBAC. It does not depend on Authentik. A permanent shared `admin` password is not needed. Restoring Authentik first restores its DB and the previous `AUTHENTIK_SECRET_KEY`. Verify this scenario separately from HA.

Disabling `identity.enabled` does not enable `admin` automatically. Without SSO, Argo CD remains accessible via Kubernetes core mode until the consumer explicitly sets their own login method. `blueprint.requireMFA: false` is an explicit weakening for a specific consumer; the chart-owned `minimal-authentik` preset keeps the value `true`.

## Resource ownership and network

- The `delivery` chart owns `argocd-cm` and `argocd-rbac-cm` when `sso.manageConfigMaps: true`; leave `platform-apps.catalog.argoCd.values.configs.cm.create` and `.rbac.create` false to avoid a second owner. These are already false in the existing recipe. For a separate chart owner, disable shared identity and set `sso.manageConfigMaps: false` on `delivery`, then set both create flags on the platform-apps Argo CD recipe.
- Argo CD, Rollouts, Workflows and Flux controllers are installed through the existing opt-in `platform-apps` catalog recipes, not bundled by `delivery`. Install each controller through one selected owner (native Helm, Argo CD or Flux); an existing release is not automatically transferred to another owner.
- The Authentik runtime ServiceAccount receives no RBAC or API token. Managed Kubernetes outposts require a separate explicitly allowed SA; for native OIDC they are not needed.
- Authentik runs with a read-only root filesystem and limited `emptyDir` for `/tmp` (256 MiB) and `/media` (128 MiB). The chart-owned `minimal-authentik` preset uses ephemeral local media: uploaded logos/files disappear when the Pod is recreated and are not shared between replicas. If using these features, the consumer configures persistent compatible storage. The DB, OIDC providers, and the Authentik key do not depend on these `emptyDir`. The preset does not provide uploading arbitrary blueprints/Git assets to a writable root filesystem.
- Do not open Pod/Service directly, bypassing the gateway. NetworkPolicy/Cilium policy separately allow gateway→UI, Argo→OIDC, Authentik→its PostgreSQL, DNS, Git/OCI, and the Kubernetes API for the required controllers.
- An HTTPRoute to `argocd-server:80` requires `catalog.argoCd.values.configs.params.server.insecure: true` in the opt-in platform-apps overlay with TLS termination at the gateway, or a correct BackendTLSPolicy for TLS to the backend. `server.insecure` does not disable TLS issuer verification.
- PDB and two replicas do not provide fault tolerance on a single physical node.

### Network policy of the identity adapter

`access.networkPolicy.enabled` and `delivery.networkPolicy.enabled` are explicit per-chart values. These are **CiliumNetworkPolicy for Cilium Gateway**. They work together with the shared workload baseline and select the explicitly named `platform-apps` Argo CD release (`identity.argocdRelease`, default `argocd`); regular tenant namespaces and other infrastructure controllers are not covered by them. Defaults in standalone category charts are `false`, so installing a category into an existing cluster does not change the network unexpectedly. Shared identity and the controller recipe must be enabled.

| Flow | Permission |
|---|---|
| Gateway → Authentik server | Cilium identity `ingress`, TCP 9000 |
| Gateway → Argo server | Cilium identity `ingress`, TCP 8080 |
| Argo server → HTTPS issuer | Cilium identity `ingress`, TCP 443 |
| Authentik → its PostgreSQL | Exact namespace + `cnpg.io/cluster`, TCP 5432 |
| PostgreSQL → replicas of the same Cluster | TCP 5432 |
| CNPG operator → instance manager | Exact namespace/Pod selector, TCP 8000 |
| CNPG and required Argo controllers → API | Cilium identity `kube-apiserver`, TCP 443/6443 |
| Argo components → repo-server / Redis | Both directions limited to the Pod selector of one release, TCP 8081 / 6379 |
| Pod → DNS | Only the given kube-dns Pods, UDP/TCP 53 |
| repo-server → Git / OCI | Only `delivery.networkPolicy.gitHosts`, HTTPS 443 |
| repo-server → Git SSH | Only `delivery.networkPolicy.gitSSHHosts`, TCP 22 |
| PostgreSQL → external backup storage | Only `access.networkPolicy.database.backupHosts`, HTTPS 443 |

Empty external host lists **forbid** these outbound connections. The consumer must list the Git/OCI endpoint, its auth endpoint, and redirect/blob hosts actually used. For the backup endpoint, regional/object-storage hosts are specified similarly; bucket credentials alone do not permit the network. Missing these settings blocks fetch/backup, it does not open the world.

`httpsHosts` allows additional HTTPS calls: Authentik → external IdP/SSO, or Argo server/ApplicationSet/notifications → required APIs. SSO with local Authentik users does not require an external IdP. Metrics, SMTP, webhooks, SSH on a non-standard port, in-cluster object storage, and remote Kubernetes API clusters require separate address rules via `extraIngress`/`extraEgress` or a separate verified CNP. For the DB, `networkPolicy.database.extra*` is used so application permissions do not expand DB access.

`dnsNamespace: kube-system` / `dnsPodSelector: {k8s-app: kube-dns}` and the CNPG operator selector must match the installation. Argo selectors assume the existing pinned catalog recipe's default component labels, bundled Redis and disabled `commitServer`; because the controller and identity chart are separate releases, the identity chart cannot validate controller values. With NodeLocal DNS, a different API port, renamed components/ports, `redis-ha`, external Redis, or `commitServer`, apply separately reviewed policies before enabling the delivery network policies.

DNS-based Cilium policy allows DNS-resolved IPs at the given port; it does not verify Git URLs, repository ownership, or the HTTPS host at a shared CDN. This is complemented by TLS, SSH host key verification, Argo AppProject sourceRepos, and credentials. The policy also does not replace the Cilium host firewall, RBAC, or transport encryption.

Offline Helm rendering and YAML tests check the identity ConfigMaps and the Cilium selector/reachability contract against the existing catalog release and its default component labels. They do not render upstream controller Pods or server-side validate against a Cilium CRD. The Cilium dataplane, bootstrap timing, DNS proxy, and PostgreSQL recovery under these rules must be verified on a disposable test cluster before enabling in production.

## Verification

`tests/test_auth_render.py` checks offline Helm renders, absence of double CM ownership, HTTP rejection, namespace mismatch, identity selector compatibility, least-privilege viewer, and Blueprint MFA/redirect/secret references. The schema of the models used from Authentik 2026.8.5 is preserved in `tests/fixtures/authentik-blueprint.schema.json`; when updating the Authentik version, verify and update it from the version tag, keeping source/hash. Symbolic `!Find` / `!KeyOf` in the schema test are replaced by typed IDs; the presence of real objects is not checked by this test. This is not a login test against a live cluster: OIDC login/logout, issuer CA, enrollment/recovery, Secret rotation, and restore are needed separately.

Sources:

- [Argo CD: native OIDC, secret references, custom CA](https://argo-cd.readthedocs.io/en/stable/operator-manual/user-management/)
- [Argo CD: RBAC and default policy](https://argo-cd.readthedocs.io/en/stable/operator-manual/rbac/)
- [Authentik: Blueprint tags](https://docs.goauthentik.io/customize/blueprints/v1/tags/)
- [Authentik: MFA hardening](https://docs.goauthentik.io/security/security-hardening/)
- [Exact Authentik 2026.8.5 Blueprint schema](https://github.com/goauthentik/authentik/blob/4ec0d19b98da3c329781894cd550da95d3033954/blueprints/schema.json)
- [Exact OAuth2 serializer: redirect_uri_type and supported fields](https://github.com/goauthentik/authentik/blob/4ec0d19b98da3c329781894cd550da95d3033954/authentik/providers/oauth2/api/providers.py)
- [Official Authentik Helm chart](https://github.com/goauthentik/helm/tree/main/charts/authentik)
- [Authentik: PostgreSQL TLS environment variables](https://docs.goauthentik.io/install-config/configuration/)
- [CloudNativePG: operator-managed CA and certificates](https://cloudnative-pg.io/docs/1.30/certificates/)
- [CloudNativePG: ports and network policy](https://cloudnative-pg.io/docs/1.30/security/)
- [Cilium: endpoint selectors and default deny](https://docs.cilium.io/en/stable/security/policy/layer3/)
