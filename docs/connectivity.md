# VPN and tunnels

Two independent optional connections are available:

| Component | Purpose | What is implemented |
|---|---|---|
| Tailscale | Access to the **private Gateway** from the tailnet | Official `tailscale-operator` 1.104.7 through the guarded `catalog.tailscaleOperator` recipe in `platform-apps`, existing OAuth Secret, API proxy and IngressClass disabled |
| cloudflared | Publishing selected routes of the **public Gateway** | Standalone `cloudflared` integration chart (`charts/integrations/cloudflared/v2026`): Deployment, tunnel configuration, CiliumNetworkPolicy, probes, PDB |

No component is enabled by default. Public and private routes are not combined in one Gateway. Enabling VPN does not replace Authentik/OIDC and RBAC of applications. There is no repository-wide connectivity profile: enable Tailscale in the `connectivity` namespace through the reviewed `platform-apps` recipe, and configure cloudflared through its separate chart values and release. The GitOps adapter places Tailscale in `connectivity` and the tunnel connector in `public-tunnels`. For direct Helm installation, also use separate releases and namespaces: privileged proxy pods and the public tunnel Secret must not share an access scope with tenant applications. There is no combined `connectivity` chart; install the Tailscale operator and the cloudflared connector as separate releases and review release ownership and CRDs before any cutover from a previously installed package.

The opt-in Argo-only secure example is an exception to the generic default: it
does not enable the Tailscale recipe or cloudflared. It clears the private
Gateway's `loadBalancerClass` and emits Cilium LoadBalancer source ranges for
both Gateway objects. The committed TEST-NET ranges are deliberately
non-routable examples; a cluster operator must replace them and verify Cilium
LB-IPAM/provider policy before expecting private or public reachability.

## Implemented components

### Tailscale

The operator is installed in a separate `connectivity` namespace. The consumer pre-creates the Secret `operator-oauth` with keys `client_id` and `client_secret` in this namespace, for example via Sealed Secrets or External Secrets. Passwords and OAuth credentials in Helm values are forbidden; the `platform-apps` validation guard rejects non-empty `oauth.clientId`/`oauth.clientSecret`/`oauth.audience` and any `apiServerProxyConfig` mode other than the string `"false"` for both the named recipe and direct inline HTTP applications whose source has chart `tailscale-operator` (any repository URL). `tailscale.oauthSecretVolume` allows changing the Secret source while keeping the file names.

The private Gateway creates a Service with `type: LoadBalancer`, `loadBalancerClass: tailscale`, and no NodePort. This Service is managed by the Tailscale operator, not a public cloud LB. Tags `tag:k8s-operator` and `tag:platform-private`, their owners, OAuth scopes, and allowed users are set in the consumer's tailnet configuration. Allowing specific groups and ports is recommended; universal allowance `* -> *` is not in the template.

Tailscale proxy pods by default require privileged containers: this is a separate infrastructure scope, not an exception for all applications. Do not enforce mandatory `hostUsers: false`/PSA restricted for it. Narrower capabilities require a device plugin for `/dev/net/tun` and a separate check; the template does not declare such a configuration universally compatible. Do not grant tenant users write access to this namespace.

Do not create Funnel, Kubernetes API proxy, exit node, or advertisement of all Pod/Service CIDR for normal web UI access. Private access starts with a single Gateway Service. On a real cluster, separately verify the Cilium Gateway + Tailscale LoadBalancer pairing and the absence of public NodePort/LB for the private listener.

Internal DNS returns the ClusterIP of the Gateway by default. The Tailscale LoadBalancer itself does not make these addresses and CoreDNS available to VPN clients. For your zone, you need a reachable resolver and split DNS; when accessing only the Gateway, set `global.platform.dns.internal.targets.private` to a resolvable tailnet DNS name. This name is for DNS rewrite, not an IP address. Public UDP/TCP 53 is not needed.

### k0s and Cilium bootstrap

The charts do not manage the k0s CNI bootstrap or its CoreDNS configuration. For the k0s+Cilium option, pair Cilium `1.20.5` with Gateway API `1.6.1` or newer and disable Cilium's `envoyConfig` API when Envoy Gateway owns that API. This repository pins Gateway API `v1.6.3` in the `gateway-crds` chart; install and verify those CRDs before the networking chart or dependent custom resources. The synthetic CoreDNS component-patch example is [`tests/fixtures/k0s/coredns-patches.yaml.example`](../tests/fixtures/k0s/coredns-patches.yaml.example). Component patches are an experimental k0s feature: validate the exact syntax against the exact k0s binary and distribution configuration before use.

### Cloudflare Tunnel

By default, local named tunnel configuration is used: the list of hosts is formed from `hostnames` or `global.platform.network.routes`, where `enabled: true` and `exposure: public`. Private names are not carried into the tunnel; explicitly adding a known private route causes a Helm error. Each entry has one origin — the public Gateway. The final rule returns 404.

The Service name and namespace come from `global.platform.network.gateways.public`; the Service domain comes from `global.platform.network.clusterDomain`. `origin` can set explicit values for a separate chart connection. These are input parameters of a trusted administrator, not an isolation mechanism against a user with the right to edit Helm values.

The tunnel and `credentials.json` are created in the Cloudflare account separately. Kubernetes receives only a reference to an existing Secret. Creating a public CNAME on `<tunnel-id>.cfargotunnel.com` belongs to the consumer's public DNS provider. Internal CoreDNS cannot replace public DNS for Cloudflare access.

`mode: remote` is supported via Secret and `--token-file`; in this case rules are managed in Cloudflare, not in the local ConfigMap. Use this mode only with a separate remote configuration owner. CiliumNetworkPolicy still limits the origin to the specified public Gateway and does not give access to arbitrary Kubernetes backends.

In local mode, origin uses HTTPS with certificate verification: `origin.serverName` sets the SNI, `origin.caSecretName` attaches a private CA. `httpHostHeader` preserves the route name for correct HTTPRoute selection. `noTLSVerify` is not available as a verification-off setting. For HTTP, explicit `origin.allowPlaintext: true` is required. In remote mode, origin transport and certificate verification are set by the Cloudflare configuration owner: local `origin` values do not overwrite the remote configuration.

For tunnel-only publication, explicitly configure a separate Envoy public data plane with a ClusterIP Service. The private Cilium/Tailscale Gateway remains separate. No ready-to-install public-cloudflare profile is shipped. The mere installation of cloudflared does not close a previously created public IP/LB; when switching, verify the absence of a direct path to the origin.

Egress policy uses DNS-aware Cilium rules for the official `region1.v2.argotunnel.com`/`region2.v2.argotunnel.com`, ports 7844 TCP/UDP, DNS to kube-dns, and the selected Gateway Service. Public DNS API/Cloudflare API credentials are not issued to the connector. Edge addresses are not hardcoded as a CIDR list. With a different CNI, an equivalent policy is needed; disabling CiliumNetworkPolicy by itself does not create one.

The connector works without hostNetwork/privileged/API token, with UID 65532, read-only root, drop ALL capabilities, seccomp RuntimeDefault, and requests/limits. Readiness depends on having a connection; liveness depends on the process, so a Cloudflare failure does not create a restart loop. Two replicas reduce the impact of a Pod restart, but do not make one physical server fault-tolerant. HPA is not enabled: reducing the replica count breaks connections. After Secret rotation, Pod restarts are needed.

Local `replicas`, scheduling fields, `imagePullSecrets`, `userNamespaces`, and `availability.pdb` at `null` inherit the corresponding `global.platform` defaults. Explicit `0`, `false`, `[]`, `{}`, and empty strings are preserved. A single-node consumer values file can set one replica and disable PDB. Resources remain configured for the component: requests 100m/128Mi, limits 1 CPU/256Mi. The image is selected via its own `image.repository`; the shared `registry.prefix` is not added to cloudflared.

## Candidate options (not implemented in this repository)

The following connectivity options are documented for evaluation. They have no executable adapter, Helm integration, or compatibility tests in this chart set. A documentation entry is not a ready implementation.

| Option | Purpose | Status | Upstream / Repository | Documentation | Notes |
|---|---|---|---|---|---|
| NetBird | Private access with an optional self-hosted control plane | Candidate | https://github.com/netbirdio/kubernetes-operator | https://docs.netbird.io/use-cases/kubernetes | Official operator exists; provider-specific adapter and compatibility tests are not included. Chart: `netbird-operator` from `oci://ghcr.io/netbirdio/helm-charts`. |
| Headscale | Self-hosted Tailscale-compatible coordination | Candidate | https://github.com/juanfont/headscale | https://headscale.net/stable/setup/install/ | Do not assume compatibility with the Tailscale Kubernetes operator OAuth/API integration; use a separately tested client/router setup. |
| OpenZiti | Identity-based private service overlay | Candidate | https://github.com/openziti/helm-charts | https://openziti.io/helm-charts/ | Official charts; separate identity/PKI control plane and policy adapter required. Charts: `ziti-controller`, `ziti-router`, `ziti-host`, `ziti-edge-tunnel` from `https://openziti.io/helm-charts/`. |
| WireGuard | Small static site-to-site or administrative VPN | Candidate | https://github.com/wireguard/wireguard-tools | https://www.wireguard.com/quickstart/ | Protocol/tools, not a selected Helm operator; prefer host or external router deployment and explicit route/firewall ownership. |
| Nebula | Certificate-based self-hosted host overlay | Candidate | https://github.com/slackhq/nebula | https://nebula.defined.net/docs/ | Certificate lifecycle and host/router deployment needed; no Helm integration shipped. |

This table is reference material only; these candidates add no runtime behavior and are not installed automatically.

## Verification and sources

Structure and Helm render checks do not replace live cluster verification: you must confirm VPN ACL, DNS from VPN, private Gateway accessibility only from allowed sources, and the absence of a direct path to the public origin in tunnel-only mode.

For Cilium kube-proxy replacement, enable `socketLB.hostNamespaceOnly: true`: socket load balancing inside Pod namespaces can bypass netfilter rules of Tailscale. Source: [official compatibility matrix](https://tailscale.com/docs/kubernetes-operator/reference/compatibility).

`cloudflared` requires a separate Envoy Gateway data plane: Cilium Gateways share the ingress identity, so switching the public Gateway to Envoy is mandatory for this integration; Helm rejects the combination `cloudflared.enabled: true` and `global.platform.network.gateways.public.driver: cilium`. For normal direct LB access, Cilium Gateway remains an allowed option. Egress policy sees the backend Pod port after Service translation: `networkPolicy.originTargetPort: 10443` for HTTPS listener 443, or 10080 for HTTP 80; verify when changing EnvoyProxy.

- [Tailscale: operator installation](https://tailscale.com/docs/kubernetes-operator/install-operator)
- [Tailscale: official Helm index](https://pkgs.tailscale.com/helmcharts/index.yaml)
- [Tailscale: RBAC and proxy pod privileges](https://tailscale.com/docs/kubernetes-operator/reference/rbac)
- [Tailscale: ProxyClass](https://tailscale.com/docs/kubernetes-operator/concepts/proxyclass)
- [Cloudflare: Kubernetes](https://developers.cloudflare.com/tunnel/guides/kubernetes/)
- [Cloudflare: token-file and run parameters](https://developers.cloudflare.com/tunnel/reference/run-parameters/)
- [Cloudflare: firewall and edge endpoints](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/tunnel-with-firewall/)
- [Cloudflare: local named tunnel](https://github.com/cloudflare/argo-tunnel-examples/tree/master/named-tunnel-k8s)
- [NetBird: official operator](https://docs.netbird.io/use-cases/kubernetes)
- [OpenZiti: official charts](https://openziti.io/helm-charts/)
- [Nebula: documentation](https://nebula.defined.net/docs/)
