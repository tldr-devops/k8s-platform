# k0s adapter

The catalog does not change the host and does not claim existing Helm releases. The `profiles/minimal` profile uses an already running Cilium, CoreDNS, metrics-server, and StorageClass. `single-node.yaml` changes capacity and replica count while preserving production labels and security policies.

## Cilium

For a new cluster, first bootstrap the CNI, then GitOps. Example upstream values: `profiles/minimal/platform-apps/cilium-k0s.yaml` (applied to platform-apps as `catalog.cilium`). A real API endpoint, custom CNI, disabled kube-proxy, and correct podCIDR/runtime/host modules are needed. For an installed Cilium, first compare the Helm release name/namespace/values and the owner of resources. Do not include a second CNI release from the root Application. `kube-system` remains a system namespace; userns/PSA workload policies do not apply to Cilium/CSI. Tailscale + Cilium kube-proxy replacement uses `socketLB.hostNamespaceOnly`.

Gateway API CRDs are installed before Cilium/Gateway resources; the pinned standard bundle is `vendor/gateway-api/standard-install.yaml`. Experimental ExternalAuth is disabled by default. Cilium 1.20 requires Gateway API at least 1.6.1.

## CoreDNS

`coredns-patches.yaml.example` connects an additional ConfigMap to the **existing** k0s CoreDNS. The example uses the documented `spec.network.coreDNS.patches`, which has experimental status. Before applying, verify the configuration with the exact k0s binary and preserve the original Corefile. If the cluster domain is not `cluster.local`, replace it here and in the shared contract. Existing upstream resolvers and local DNS overrides are preserved by the consumer.

After such a connection, `networking` automatically updates `platform-dns-routes` from the shared route inventory. CoreDNS picks up changes via volume + reload; the gateway Service IP is not fixed in values. The catalog does not patch the Deployment itself and does not create a second owner of the system DNS. An optional mount is needed for bootstrap: absence of a not-yet-installed ConfigMap does not stop system DNS; platform names do not work until it appears.

CoreDNS responds with ClusterIP addresses. For VPN clients, a reachable DNS resolver and an allowed route to the Service CIDR are needed (or `dns.internal.targets.private` with a tailnet DNS name instead of a Service FQDN). `loadBalancerClass: tailscale` publishes only the gateway, not automatically the entire Service CIDR. Assign split DNS in the VPN for your zone; do not expose DNS UDP/TCP 53 to the public internet.

## Data and host security

Existing PV/StorageClass are not deleted or renamed. `local-path` in the consumer example is only a name; the provisioner is not installed here. For production single-node there is no HA, even with several Pods. Off-node backup and restore verification are needed. k0s/control-plane backup, host firewall, disk encryption, SSH/VPN access, and the container runtime are the responsibility of the host configuration. `hostUsers: false` is enabled only after verifying user namespace support by the kernel, runtime, and storage; this is a separate workload profile, not a global mutation of system Pods.

Sources: [k0s component patches](https://docs.k0sproject.io/stable/configuration/#component-patches), [Cilium Gateway API](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/gateway-api/), [Tailscale compatibility](https://tailscale.com/docs/kubernetes-operator/reference/compatibility).
