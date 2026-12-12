# connectivity

Optional native Helm category: official Tailscale operator, and the repository's
`cloudflared` chart using Cloudflare's official image. Both are off by default.
Install this category in its own `connectivity` namespace: Tailscale-managed
proxy pods require infrastructure privileges and must not share tenant namespaces.

See [connectivity guide](../../../../docs/connectivity.md) for identity, DNS and public/private boundaries.

Tailscale dependency: `tailscale-operator` 1.104.7 from the official stable Helm
repository. Existing Secret `operator-oauth` has keys `client_id`, `client_secret`.
No credentials are accepted as inline values. Tailnet grants, tags and OAuth scopes
belong to the consumer configuration. This chart does not create public Funnel,
Kubernetes API proxies, exit nodes, or cluster-wide subnet advertisements.

```yaml
features:
  tailscale: {enabled: true}
tailscale:
  operatorConfig:
    hostname: platform-operator
  proxyConfig:
    defaultTags: tag:platform-private
```

Private Gateway's generated Service must use `loadBalancerClass: tailscale`.
Do not additionally expose it through a public IP, NodePort, public DNS record,
or Cloudflare Tunnel. The private Gateway itself is rendered by `networking`.

The upstream Helm chart manages CRDs as templates: review CRD changes on upgrade;
do not remove an installed operator/its CRDs with a destructive umbrella prune.
