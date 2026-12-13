# Minimal profile inputs

These are reference values bundles, not installable Helm releases. Merge
`values.yaml` with the selected overlays and consumer values outside Helm. For
each independently installed chart, pass only its section (without the bundle
`enabled` selector) and the applicable `global` settings. Keep controllers and
stateful instances in separate release lifecycles, and verify CNI, TLS, DNS and
namespace prerequisites before enabling dependent resources.

See [lifecycle and safety](../../docs/lifecycle.md) and the
[gitops-repo chart examples](../../charts/generators/gitops-repo/v0/examples/).

Delivery note: `values.yaml` keeps only the delivery identity and network-policy
resources. Apply the opt-in
[`platform-apps/argocd.yaml`](platform-apps/argocd.yaml) overlay to the
platform-apps chart to enable the existing Argo CD recipe and preserve the
former controller settings. Pass
[`delivery-identity.yaml`](delivery-identity.yaml) with the delivery capability
values to preserve the child-Application health customization. For a single
node, also apply
[`platform-apps/argocd-single-node.yaml`](platform-apps/argocd-single-node.yaml)
to platform-apps; `single-node.yaml` continues to affect the other profile
charts only. The delivery chart's network-policy selectors target the default
catalog release and component labels; reconcile release identity and policy
selectors explicitly when changing that topology.

VPA note: `values.yaml` intentionally carries no `autoscaling.vpa` subchart
settings. When using the platform-apps `catalog.vpa` recipe instead of the
former capability subchart, apply the opt-in
[`minimal-vpa-recommender` overlay](../../charts/compositions/platform-apps/0/1/presets/minimal-vpa-recommender.yaml),
which preserves the former settings exactly (recommender only; updater and
admission controller disabled). The `autoscaling.verticalPodAutoscalers` CR
templates in `values.yaml` are unchanged and still feed the autoscaling
capability chart.

Authentik note: `values.yaml` intentionally carries no upstream Authentik
subchart settings. The `access` section now enables only the identity chart
(Argo CD blueprint, `authentik-runtime` ServiceAccount and foundation network
policies via `access.identity.enabled`). When using the platform-apps
`catalog.authentik` recipe instead of the former capability subchart, apply
the opt-in [`minimal-authentik` overlay](../../charts/compositions/platform-apps/0/1/presets/minimal-authentik.yaml),
which preserves the former settings exactly (existing-Secret reference,
external PostgreSQL `verify-full` env with secretKeyRef password, and the
CA-only `/postgres-ca` volume). For single-node topology, additionally apply
[`minimal-single-node-authentik`](../../charts/compositions/platform-apps/0/1/presets/minimal-single-node-authentik.yaml)
(one server/worker replica, PDBs disabled), preserving the former
`single-node.yaml` Authentik overrides. PostgreSQL is a separate instance
package (`postgresql` chart 18.0.0, image 18.7) under the top-level
`postgresql` values; the former `databases.postgresql` subchart path is no
longer used. The optional
[`minimal-authentik-database-controllers`](../../charts/compositions/platform-apps/0/1/presets/minimal-authentik-database-controllers.yaml)
overlay enables the already pinned CloudNativePG 0.29.2 and Barman Cloud 0.9.0
sources as separate controller releases. Stage those controllers and verify
their CRDs first, then install the PostgreSQL instance and verify the
`authentik-db` Cluster, backup plugin and existing `authentik-backups`
ObjectStore. The profile keeps a 30-day backup retention requirement; because
it references rather than creates that ObjectStore, verify the external store's
actual retention and preserve the consumer's storage class and backup destination.
Only then enable Authentik, after `authentik-db-app` and `authentik-db-ca` are
available. The composition does not infer readiness or sequence these sources.

Networking note: `values.yaml` enables only the networking routing templates
(private Gateway enabled, public Gateway disabled, Envoy Gateway controller
explicitly off). Cilium and ExternalDNS are no longer networking subcharts;
they are the disabled-by-default `catalog.cilium` (1.20.5) and
`catalog.externalDns` (1.23.0) platform-apps pins with the former values.
For the k0s adoption topology, apply the opt-in
[`platform-apps/cilium-k0s.yaml`](platform-apps/cilium-k0s.yaml) overlay to
platform-apps, which preserves the former `cilium-k0s.yaml` values exactly;
stage Cilium and verify its CRDs before applying the networking templates.
Public DNS publishing stays opt-in at the ExternalDNS recipe, where explicit
`domainFilters`, the `<prefix>/dns-public=true` label filter and the
`gateway-httproute` source are required. The public Gateway remains opt-in
through [`public-cloudflare.yaml`](public-cloudflare.yaml), which also
enables the retained OCI Envoy Gateway subchart in the networking chart
(ClusterIP service; no public LoadBalancer).

Connectivity note: `values.yaml` carries no `connectivity` section. The
former Tailscale enablement is preserved by the opt-in
[`platform-apps/tailscale-operator.yaml`](platform-apps/tailscale-operator.yaml)
overlay, which enables the existing `catalog.tailscaleOperator` recipe
(1.104.7) in the `connectivity` namespace with the former wrapper values
(reference-only OAuth Secret `operator-oauth`; API-server proxy and
impersonation `"false"`; IngressClass disabled) guarded in platform-apps.
The standalone `cloudflared` chart is a top-level `cloudflared` section,
disabled in the base bundle: `public-cloudflare.yaml` enables it in local
mode with the `cloudflared-credentials` Secret reference and origin port
10443, and `single-node.yaml` preserves its one-replica/no-PDB override.
Keep Tailscale and cloudflared as separate releases; the tenant
`connectivity` namespace policy (privileged) is unchanged.

Sealed Secrets is also a separate release: the base secret capability keeps
only its strict-scope resource templates. The opt-in
[`platform-apps/sealed-secrets.yaml`](platform-apps/sealed-secrets.yaml)
overlay selects the unchanged `sealed-secrets` 2.22.0 catalog recipe. Wait for
the controller and its CRD before applying `SealedSecret` resources.
