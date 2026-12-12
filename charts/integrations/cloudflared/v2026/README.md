# cloudflared

Optional connector to the **public** Gateway. It does not install a Gateway,
provision a Cloudflare account/tunnel, or create public DNS records.
This repository maintains the Helm template; the binary/image is official Cloudflare.

The public Gateway must use a dedicated Envoy Gateway data plane and ClusterIP
Service. Enabling this adapter with `global.platform.network.gateways.public.driver: cilium`
fails: the shared Cilium ingress identity is not a per-Gateway isolation boundary.

Local mode is the default: a ConfigMap contains an explicit list of public
hostnames, one Gateway Service origin, and a terminal HTTP 404 rule. `hostnames`
can be omitted when `global.platform.network.routes` contains enabled public routes.
Shared routes marked private are rejected even if copied into `hostnames`.
The public Gateway Service name/namespace and cluster domain inherit the global contract.

```yaml
enabled: true
global:
  platform:
    network:
      gateways:
        public:
          driver: envoyGateway
          serviceType: ClusterIP
          serviceName: public-gateway
          namespace: networking
tunnel:
  id: 11111111-2222-4333-8444-555555555555 # replace in consumer values
  existingSecret: cloudflared-credentials
hostnames: [app.example.invalid] # replace with owned public hostname
origin:
  serverName: app.example.invalid # must match the Gateway certificate
  caSecretName: gateway-ca        # optional for private CA; public roots otherwise
```

Create the tunnel credential in the consumer secrets system; mount its
`credentials.json` key. For `mode: remote`, mount a `token` key instead; cloudflared
reads it via `--token-file`. Cloudflare-side routes are then separately managed and
must all target the public Gateway. No token or account certificate is stored in Git.

The default uses verified HTTPS between connector and Gateway. HTTP requires an
explicit `origin.allowPlaintext: true`; TLS verification cannot be disabled. The
HTTP Host header remains the public route hostname, while `origin.serverName` sets
the TLS SNI. A custom CA Secret key defaults to `ca.crt`.

Security: no API token, no host networking or privileged container, non-root UID,
read-only root, dropped capabilities, RuntimeDefault seccomp, bounded resources,
graceful termination. CiliumNetworkPolicy permits DNS, Cloudflare tunnel endpoints
on 7844/TCP+UDP, and only the configured Gateway Service origin. The network policy
requires Cilium. If another CNI is selected, provide equivalent policies before
disabling it. Kubernetes API, arbitrary backends and private Gateway are not allowed.
`networkPolicy.originTargetPort` must match the backend Envoy Pod port (default 10443
for HTTPS 443, 10080 for HTTP 80), because policy enforcement happens after Service
translation. It is deliberately separate from the client-facing `origin.port`.

Readiness checks the tunnel connection; liveness checks the local metrics socket,
avoiding restart storms during an upstream outage. PDB exists only with >1 replica.
HPA is intentionally absent: downscaling drops active tunnel connections.

Rotating mounted credentials requires restarting connector pods. Do not run
untrusted workloads in this connector namespace or give tenant users permission
to alter its policies, ServiceAccount or Secrets.

## Shared defaults and explicit overrides

Local `replicas`, `nodeSelector`, `tolerations`, `imagePullSecrets`,
`priorityClassName`, `runtimeClassName`, `userNamespaces` and `availability.pdb`
default to `null`, inheriting the corresponding `global.platform` setting.
The inherited node selector includes `kubernetes.io/os: linux`; a local map replaces
it. Explicit `0`, `false`, `[]`, `{}` and empty strings are preserved.
The common single-node setting therefore renders one connector replica with no PDB.
Topology key and scheduling policy also follow common scheduling settings.

User namespaces are off in the common baseline; enabling them requires a verified
kernel/container-runtime combination. Local `userNamespaces: false` can exempt this
connector from an enabled global setting. This is an explicit infrastructure
compatibility setting, not a waiver of namespace admission policies.

Resources remain tuned for this component: requests 100m/128Mi, limits 1 CPU/256Mi.
They are intentionally explicit local defaults instead of a uniform global size.
The non-root, read-only root, capability and API-token restrictions remain mandatory.
