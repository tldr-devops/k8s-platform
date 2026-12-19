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
Its dependency values retain the `envoyGateway` alias; `nameOverride` defaults
to the lower-case `envoy-gateway` to keep generated Kubernetes resource names
valid.
It stays disabled by default. Standalone use is private by default: with
`routing.enabled=true` this chart renders only the private Gateway unless
public routing is opted in explicitly with `routing.publicEnabled=true`
(together with `global.platform.network.gateways.public.enabled=true`).
Public routes fail to render while `routing.publicEnabled` is false, so the
shared global defaults for the public Gateway alone never expose a public
Gateway from this chart. A private-only consumer values file can leave the
public Gateway disabled. `routing.identityRoutes` may explicitly switch the
built-in Authentik or Argo CD route from private to public; both default to
private. Public NodePorts are rejected, and public LoadBalancers require
explicit `sourceRanges`. The synthetic GitOps example uses the documentation-only
`192.0.2.0/24` range and must be replaced with a reviewed source network before
real use.
[`examples/private-only.yaml`](examples/private-only.yaml) makes both the
private Gateway and the public-off setting explicit. Install this separate
release only after its Gateway API and Cilium CRDs/controllers are ready; it is
not part of the `gitops-repo` secure-baseline first stage.

For an existing application, add its rendered Kubernetes Service to
`global.platform.network.routes`; the renderer binds the route backend to that
Service's name and port. Keep `exposure: private`, `routing.publicEnabled:
false`, and the public Gateway disabled for a private-only route. For example,
after rendering `examples/01-first-application`, its generated Service can be
referenced as follows (replace the name/port with that render's actual values):

```yaml
global:
  platform:
    network:
      routes:
        first-http:
          hostname: first-http.example.invalid
          namespace: example-tenant
          exposure: private
          auth: none
          anonymousAllowed: true
          service:
            name: app-first-http-<rendered-suffix>
            port: 80
routing:
  enabled: true
  publicEnabled: false
```

The route backend reference directs traffic to the Service; it does not create
the application, a public Gateway, or an external/public route. Offline render
checks validate object wiring only, not Gateway controller attachment, DNS,
network reachability, authentication behavior, or application readiness.
To make that same route public, set its `exposure: public`, set
`routing.publicEnabled: true`, and enable `global.platform.network.gateways.public`;
for a public LoadBalancer, provide reviewed `sourceRanges`. All three choices
are explicit: enabling the Gateway alone is not enough, and a public route
fails rendering while `routing.publicEnabled` is false. Keep the route's
`service.name` and `service.port` bound to the Service emitted by the
application render rather than guessing a name. This changes only the rendered
route wiring; it does not establish public reachability or application health.
The cloudflared connector remains a separate chart and release with its own
values. The staged GitOps example composes independent releases without an
umbrella chart or merged lifecycle. Driver names in
`global.platform.network.gateways` (`cilium` vs `envoyGateway`) still select
which GatewayClass/controller configuration objects this chart emits.

See `values.yaml` and `values.schema.json` for the configuration contract.
`Chart.lock` pins only `helpers` and the OCI `gateway-helm` dependency;
regenerate it with Helm (`helm dependency update`) when those pins change —
never hand-edit the lock digest.
