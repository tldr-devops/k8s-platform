# networking

Gateway API routing resources and the Envoy Gateway controller. This chart
owns the Gateway/GatewayClass objects (private Cilium/Tailscale and public
Envoy data planes), the central HTTPRoute inventory with security-header,
OIDC/external-auth handling, optional backend policies, internal CoreDNS
rewrite ConfigMap, and the generic `gateways`/`httpRoutes` passthrough
templates. Nothing is installed by default (`enabled: false`).

Upstream Cilium (CNI plus its Gateway controller, 1.20.5) and ExternalDNS
(1.23.0) are no longer bundled subcharts. Install them as the named,
disabled-by-default `platform-apps` catalog pins `catalog.cilium` and
`catalog.externalDns`, which carry the same versions and former
`cilium`/`externalDns` values (`cilium.values: {}`;
`externalDns.values: {policy: upsert-only, sources: [gateway-httproute],
labelFilter: platform.example.org/dns-public=true, domainFilters: []}`).
Stage Cilium first — its CRDs (`CiliumGatewayClassConfig`, policies) must
exist before this chart renders `driver: cilium` gateways — then apply the
networking routing templates, and enable ExternalDNS only after public
routes are labelled. The former `validate-dns` guard now lives with the
ExternalDNS recipe in platform-apps: enabling `catalog.externalDns` (or a
direct inline `external-dns` application whose source has chart
`external-dns`) requires explicit
`domainFilters`, `labelFilter` equal to
`<global.platform.labels.prefix>/dns-public=true`, and the
`gateway-httproute` source. `global.platform.dns.public.enabled` here only
permits marking approved public routes with that label; it does not publish
DNS by itself.

The Envoy Gateway controller stays in this chart as the pinned OCI subchart
`gateway-helm` 1.10.0 (`oci://docker.io/envoyproxy`, alias `envoyGateway`,
condition `features.envoyGateway.enabled`): the passive catalog has no OCI
recipe representation for it, so it is kept here rather than approximated.
It stays disabled by default. Standalone use is private by default: with
`routing.enabled=true` this chart renders only the private Gateway unless
public routing is opted in explicitly with `routing.publicEnabled=true`
(together with `global.platform.network.gateways.public.enabled=true`).
Public routes fail to render while `routing.publicEnabled` is false, so the
shared global defaults for the public Gateway alone never expose a public
Gateway from this chart. A private-only consumer values file can leave the
public Gateway disabled. For intentional public routing, provide an explicit
public-networking overlay that sets `routing.publicEnabled=true` and selects a
ClusterIP service; no public LoadBalancer is created by that configuration.
The cloudflared connector remains a separate chart and release with its own
values; no combined cross-chart profile is shipped. Driver names in
`global.platform.network.gateways` (`cilium` vs `envoyGateway`) still select
which GatewayClass/controller configuration objects this chart emits.

See `values.yaml` and `values.schema.json` for the configuration contract.
`Chart.lock` pins only `helpers` and the OCI `gateway-helm` dependency;
regenerate it with Helm (`helm dependency update`) when those pins change —
never hand-edit the lock digest.
