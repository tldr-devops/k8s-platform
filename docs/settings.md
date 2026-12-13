# Common settings and defaults

The source of truth is `values/common.yaml`; types are `schemas/global.schema.json`. Build-time scripts (`sync-common.py`) copy the contract into charts. At install time, normal Helm values apply: no separate generator, controller, or Python runtime is needed.

The catalog installs nothing by default. `profiles/minimal/values.yaml` enables a minimal set and the security baseline. The consumer's final values are applied last. Between independent releases, global values are not passed automatically: the GitOps adapter copies them into each release.

## What is really inherited

| Group | Defaults | Where applied |
|---|---|---|
| Environment | `production`; cluster name `example` | Metadata, stateful safety checks |
| Labels | prefix `platform.example.org`; common `{}` | Own templates; upstream chart labels are set by its values |
| Tenancy | `tenant`/`owner`/`costCenter` empty; classification `internal` | Namespace/objects; rights are created by RBAC, not labels |
| Pod security | non-root, drop ALL, RuntimeDefault, read-only root, token off | Application/cloudflared, Authentik adapter; PSA/VAP workloads |
| User namespaces | off | After opt-in: `hostUsers: false` and validation; system Pods excluded |
| Resources | requests `100m`/`128Mi`/`64Mi` ephemeral; limits `1 CPU`/`512Mi`/`1Gi` ephemeral | Application and LimitRange; special components have their own sizes |
| Placement | selector `{}`; tolerations `[]`; RuntimeClass/priority empty | Application/cloudflared; topology hostname, `ScheduleAnyway` |
| Availability | `highAvailability`; 2 app replicas; PDB maxUnavailable `1` | App/cloudflared; PostgreSQL separately 3 instances for HA |
| Single-node | 1 app/identity/DB replica; PDB off | Capacity overlay; environment remains `production` |
| Autoscaling | HPA off, 2–6 replicas, CPU 70%; VPA Off | Application HPA, VPA CR; minimal recommender does not change Pods |
| Routes | inventory `{}`; private by default | HTTPRoute + CoreDNS + tunnel allowlist |
| Gateway private | Cilium, Tailscale LB; no NodePort | VPN/cluster; tailnet ACL/grants required |
| Gateway public | separate Cilium LB; routes empty | IP/LB; NodePort and Cloudflare are separate overlays |
| TLS | on, existing Secrets, separate private/public keys | Listeners; cert-manager mode creates Certificates |
| DNS internal | off in catalog, on in minimal; TTL 30 | CoreDNS exact rewrite hostname → gateway Service |
| DNS public | off | Explicit ExternalDNS; private routes without publication label |
| SSO | off in catalog, on in minimal; Authentik | Real Argo OIDC/MFA/group RBAC adapter |
| Secrets | references; storeKind `ClusterSecretStore` | ESO; tenant developer does not get Store/Secret management |
| Backup | required `true`; retention `30d` | PostgreSQL/Barman; destination/credentials set by the consumer |
| Telemetry | off; OTLP http/protobuf | Application SDK env; endpoint/Secret refs also available to OTLP collector |
| Registry | prefix empty; pullSecrets `[]` | Application image prefix; application/cloudflared pullSecrets; cloudflared repository set separately |
| Cloud | generic; region empty | Metadata; IAM/LB/CSI via explicit provider integration |

The Namespace/Service identity adapter values agree: `access/authentik-server`, `access/authentik-db-rw`, `argocd/argocd-server`. On rename, consistent upstream overrides, policies, and references are needed. A detected mismatch causes an error.

In upstream charts, replicas, env, volumes, and other specifics are set in alias blocks such as `networking.envoyGateway`; delivery controllers now use the existing `platform-apps.catalog.argoCd`, `catalog.argoRollouts`, `catalog.argoWorkflows`, and `catalog.flux` recipes, while the `delivery` chart keeps only Argo identity ConfigMap data, Cilium policies, and optional WorkflowTemplate/CronWorkflow resources. The minimal profile's Argo controller settings are in `profiles/minimal/platform-apps/argocd.yaml` and `argocd-single-node.yaml`; the child-Application health customization stays with the delivery identity values. Authentik/OAuth2 Proxy upstream values live in the `platform-apps` `catalog.authentik`/`catalog.oauth2Proxy` recipes (former minimal Authentik values preserved in its `minimal-authentik` preset), while the `access` chart keeps only identity-specific blueprint/ServiceAccount/network resources. Cilium and ExternalDNS likewise live in the `platform-apps` `catalog.cilium`/`catalog.externalDns` recipes (former minimal k0s Cilium values preserved in `profiles/minimal/platform-apps/cilium-k0s.yaml`), while the `networking` chart keeps only Gateway/route/DNS templates plus the OCI Envoy Gateway subchart. An arbitrary third-party chart does not become compatible with our globals automatically. For new applications, use the official chart for the application (with a small values adapter where needed); the `applications` capability templates cover Jobs, CronJobs and StatefulSets rendered from values.

The public DNS provider and domain filters are set in the `platform-apps` `catalog.externalDns` recipe values; enabling it requires explicit `domainFilters` and `labelFilter` matching the prefix/`dns-public=true` (enforced by the platform-apps validator). Global `dns.public.enabled` only permits marking public routes.

`telemetry.namespace` sets the default namespace for observability GitOps releases; `deployment.namespaces.observability` takes priority. For a separate Helm release, the namespace is set via `--namespace`.

Shared `telemetry.logs/metrics/traces` and protocol set SDK environment in the `application` chart; support depends on the application SDK. The collector has its own `agent.logs/nodeMetrics` and gRPC exporter: set `exporter.endpoint` separately if the SDK uses an HTTP endpoint. These are different collection and export settings.

## Application route

```yaml
global:
  platform:
    network:
      routes:
        orders:
          enabled: true
          hostname: orders.apps.example.invalid
          namespace: orders
          exposure: private
          auth: oidc
          oidcConfigured: true
          service: {name: orders, port: 8080, targetPort: 8080}
          podSelector: {app.kubernetes.io/name: orders}
```

`oidcConfigured: true` is explicit confirmation that the application itself configures native OIDC. HTTPRoute does not create a provider or roles for it. For Argo, the adapter implements both sides. `auth: none` requires `anonymousAllowed: true`. `auth: external` requires opt-in ExternalAuth and a configured outpost in the service namespace; generic ExternalAuth is not enabled and not live-tested.

Routes must be in `dns.internal.zone`. Records point to the Gateway, not the application Service. A repeated hostname is forbidden. The names `authentik` and `argocd` are reserved: their routes are formed automatically from the identity URLs.

The namespace must carry the label permitting the corresponding gateway. `gatewayPrivate`/`gatewayPublic` is set by the platform admin in tenants. Cilium traffic from different Gateways shares the ingress identity: `allowedRoutes` and route rights are considered. For cloudflared, a separate Envoy public data plane is used so the tunnel does not get egress access to all Cilium ingress.

## EKS, nodes, and architectural boundaries

Standard node labels are scheduler/provider information, not values to override:

| Label | Default | Purpose |
|---|---|---|
| `kubernetes.io/os`, `kubernetes.io/arch` | Actual values | Image/runtime compatibility |
| `kubernetes.io/hostname` | Actual name | Spread replicas across nodes |
| `topology.kubernetes.io/region`, `topology.kubernetes.io/zone` | Provider | Failure domains; do not invent a zone on single-node |
| `node.kubernetes.io/instance-type` | Provider | Capacity/type |
| `eks.amazonaws.com/nodegroup` | EKS managed node group only | Node pool |
| `karpenter.sh/nodepool`, `karpenter.sh/capacity-type` | Karpenter only | Pool and spot/on-demand |
| `platform.example.org.node-restriction.kubernetes.io/isolation` | Not assigned automatically | Trust/node pool when NodeRestriction is enabled |
| `platform.example.org/dedicated` (taint) | None | Selector/affinity together with toleration |

`scheduling.nodeSelector` selects existing labels. The label `security=trusted` without RBAC/admission/NodeRestriction does not create a boundary. If a tenant cannot use another pool, an additional admission policy for scheduling is needed. In this minimal base, hard isolation of untrusted tenants by node is not yet implemented.

EKS Pod Identity/IRSA requires an IAM role/trust, association/ServiceAccount annotation, and allowed audience tokens. The strict workload baseline currently disallows projected ServiceAccount tokens. A separately considered profile is needed; do not globally weaken policy for all applications.

NetworkPolicy does not isolate the host kernel and does not replace a separate cluster for hostile tenants. User namespaces are not VM isolation. Management/dev/prod in separate clusters are independent root releases and shared catalog versions, not shared credentials/root tokens.

## Kubernetes object labels

Own templates use `app.kubernetes.io/name`, `instance`, `part-of`, `managed-by` and prefix `/cluster`, `/environment`, `/tenant`, `/owner`, `/cost-center`, `/data-classification`, `/cloud-provider`, `/region` where applicable. Namespaces also receive `/security-profile`, `/gateway-private`, `/gateway-public`, `/user-namespaces`, and `pod-security.kubernetes.io/*`.

Routes receive `/exposure`, `/auth`; explicitly published public routes receive `/dns-public=true`. The platform changes these labels. Secrets, IAM permissions, PDB, HPA, and telemetry are set by real resources/configuration, not replaced by labels.

## Compatibility with 0.6

`global.gatewayName`/`global.gatewayNamespace` are preserved as legacy. The new source is `global.platform.network.gateways`. `application.route` is replaced by the central inventory so DNS/SSO/tunnel do not have independent lists. `platform.example.io/*` is replaced by `platform.example.org/*`: on migration, update selectors and namespace labels consistently. This is not an automatic live migration. Current source roots use versioned `vN` paths whose `N` matches the chart SemVer major; see [the catalog](catalog.md) for the current package and version conventions. Upstream dependency versions remain pinned independently.

## Complete list of leaf defaults

Empty maps/lists are filled in by the consumer. Defaults do not assign node labels, create tenant instances, or configure IAM.

| Field | Default |
|---|---|
| `global.clusterName` | `"example"` |
| `global.environment` | `"production"` |
| `global.domain` | `"example.invalid"` |
| `global.storageClass` | `""` |
| `global.gatewayName` | `"private"` |
| `global.gatewayNamespace` | `"networking"` |
| `global.issuerName` | `""` |
| `global.platform.identity.enabled` | `false` |
| `global.platform.identity.provider` | `"authentik"` |
| `global.platform.identity.namespace` | `"access"` |
| `global.platform.identity.baseURL` | `""` |
| `global.platform.identity.issuerURL` | `""` |
| `global.platform.identity.clientId` | `""` |
| `global.platform.identity.argocd.namespace` | `"argocd"` |
| `global.platform.identity.argocd.url` | `""` |
| `global.platform.identity.argocd.clientId` | `"argocd"` |
| `global.platform.identity.argocd.applicationSlug` | `"argocd"` |
| `global.platform.identity.argocd.adminsGroup` | `"platform-admins"` |
| `global.platform.identity.argocd.viewersGroup` | `"platform-viewers"` |
| `global.platform.identity.argocd.projects` | `["platform"]` |
| `global.platform.identity.argocd.clientSecretRef.name` | `"argocd-oidc"` |
| `global.platform.identity.argocd.clientSecretRef.key` | `"clientSecret"` |
| `global.platform.identity.argocd.rootCA` | `""` |
| `global.platform.secrets.storeName` | `""` |
| `global.platform.secrets.storeKind` | `"ClusterSecretStore"` |
| `global.platform.backup.retention` | `"30d"` |
| `global.platform.backup.storageLocation` | `"default"` |
| `global.platform.backup.required` | `true` |
| `global.platform.telemetry.namespace` | `"observability"` |
| `global.platform.telemetry.endpoint` | `""` |
| `global.platform.telemetry.apiKeySecretName` | `""` |
| `global.platform.telemetry.caSecretName` | `""` |
| `global.platform.telemetry.enabled` | `false` |
| `global.platform.telemetry.protocol` | `"http/protobuf"` |
| `global.platform.telemetry.logs` | `true` |
| `global.platform.telemetry.metrics` | `true` |
| `global.platform.telemetry.traces` | `true` |
| `global.platform.registry.prefix` | `""` |
| `global.platform.registry.imagePullSecrets` | `[]` |
| `global.platform.scheduling.nodeSelector` | `{}` |
| `global.platform.scheduling.tolerations` | `[]` |
| `global.platform.scheduling.runtimeClassName` | `""` |
| `global.platform.scheduling.priorityClassName` | `""` |
| `global.platform.scheduling.topologyKey` | `"kubernetes.io/hostname"` |
| `global.platform.scheduling.whenUnsatisfiable` | `"ScheduleAnyway"` |
| `global.platform.availability.replicas` | `2` |
| `global.platform.availability.mode` | `"highAvailability"` |
| `global.platform.availability.pdb.enabled` | `true` |
| `global.platform.availability.pdb.maxUnavailable` | `1` |
| `global.platform.security.tenantPolicy` | `"restricted"` |
| `global.platform.security.psaVersion` | `"v1.34"` |
| `global.platform.security.readOnlyRootFilesystem` | `true` |
| `global.platform.security.automountServiceAccountToken` | `false` |
| `global.platform.security.userNamespaces.enabled` | `false` |
| `global.platform.labels.prefix` | `"platform.example.org"` |
| `global.platform.labels.common` | `{}` |
| `global.platform.annotations.common` | `{}` |
| `global.platform.tenancy.tenant` | `""` |
| `global.platform.tenancy.owner` | `""` |
| `global.platform.tenancy.costCenter` | `""` |
| `global.platform.tenancy.dataClassification` | `"internal"` |
| `global.platform.resources.requests.cpu` | `"100m"` |
| `global.platform.resources.requests.memory` | `"128Mi"` |
| `global.platform.resources.requests.ephemeral-storage` | `"64Mi"` |
| `global.platform.resources.limits.cpu` | `"1"` |
| `global.platform.resources.limits.memory` | `"512Mi"` |
| `global.platform.resources.limits.ephemeral-storage` | `"1Gi"` |
| `global.platform.autoscaling.enabled` | `false` |
| `global.platform.autoscaling.minReplicas` | `2` |
| `global.platform.autoscaling.maxReplicas` | `6` |
| `global.platform.autoscaling.cpuTarget` | `70` |
| `global.platform.autoscaling.vpaMode` | `"Off"` |
| `global.platform.network.clusterDomain` | `"cluster.local"` |
| `global.platform.network.gateways.private.enabled` | `true` |
| `global.platform.network.gateways.private.name` | `"private"` |
| `global.platform.network.gateways.private.namespace` | `"networking"` |
| `global.platform.network.gateways.private.className` | `"platform-private"` |
| `global.platform.network.gateways.private.driver` | `"cilium"` |
| `global.platform.network.gateways.private.serviceType` | `"LoadBalancer"` |
| `global.platform.network.gateways.private.loadBalancerClass` | `"tailscale"` |
| `global.platform.network.gateways.private.serviceName` | `"cilium-gateway-private"` |
| `global.platform.network.gateways.private.addresses` | `[]` |
| `global.platform.network.gateways.private.sourceRanges` | `[]` |
| `global.platform.network.gateways.private.annotations` | `{}` |
| `global.platform.network.gateways.private.port` | `443` |
| `global.platform.network.gateways.private.httpEnabled` | `false` |
| `global.platform.network.gateways.public.enabled` | `true` |
| `global.platform.network.gateways.public.name` | `"public"` |
| `global.platform.network.gateways.public.namespace` | `"networking"` |
| `global.platform.network.gateways.public.className` | `"platform-public"` |
| `global.platform.network.gateways.public.driver` | `"cilium"` |
| `global.platform.network.gateways.public.serviceType` | `"LoadBalancer"` |
| `global.platform.network.gateways.public.loadBalancerClass` | `""` |
| `global.platform.network.gateways.public.serviceName` | `"cilium-gateway-public"` |
| `global.platform.network.gateways.public.addresses` | `[]` |
| `global.platform.network.gateways.public.sourceRanges` | `[]` |
| `global.platform.network.gateways.public.annotations` | `{}` |
| `global.platform.network.gateways.public.port` | `443` |
| `global.platform.network.gateways.public.httpEnabled` | `false` |
| `global.platform.network.routes` | `{}` |
| `global.platform.tls.enabled` | `true` |
| `global.platform.tls.mode` | `"existingSecret"` |
| `global.platform.tls.issuerRef.name` | `""` |
| `global.platform.tls.issuerRef.kind` | `"ClusterIssuer"` |
| `global.platform.tls.privateSecretName` | `"gateway-private-tls"` |
| `global.platform.tls.publicSecretName` | `"gateway-public-tls"` |
| `global.platform.dns.internal.enabled` | `false` |
| `global.platform.dns.internal.zone` | `""` |
| `global.platform.dns.internal.namespace` | `"kube-system"` |
| `global.platform.dns.internal.configMapName` | `"platform-dns-routes"` |
| `global.platform.dns.internal.ttl` | `30` |
| `global.platform.dns.internal.targets.private` | `""` |
| `global.platform.dns.internal.targets.public` | `""` |
| `global.platform.dns.public.enabled` | `false` |
| `global.platform.cloud.provider` | `"generic"` |
| `global.platform.cloud.region` | `""` |

Sources: [Kubernetes labels](https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/), [node isolation](https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/), [EKS Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html), [Gateway API](https://gateway-api.sigs.k8s.io/), [CoreDNS rewrite](https://coredns.io/plugins/rewrite/).
