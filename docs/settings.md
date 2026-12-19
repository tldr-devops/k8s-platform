# Common settings and defaults

The canonical global defaults are packaged in `charts/generators/gitops-repo/v0/values.yaml`; the full JSON Schema is the `definitions.globalContract` entry in that chart's `values.schema.json`. `scripts/sync-common.py` projects this source into the `platform-apps` resolver and each standalone chart that consumes shared values, including fields read through the local helper library. Standalone defaults contain only consumed fields; charts with no global reads carry no populated global defaults, retaining an empty default or a schema-only open input where the legacy chart supported one. Their schemas accept additional incoming global fields so existing values files remain valid, but those unrecognized fields are not added as defaults or projected by the `platform-apps` adapter. Only `gitops-repo` and `platform-apps` retain the complete contract. `operators/rabbitmq-operator` has no global defaults or template reads and accepts an empty compatibility-only global object in its schema; `crds/gateway-crds` has no global block. At workload install time, normal Helm values apply: no custom deployment CLI/controller or Python runtime is needed.

Standalone charts remain independently configurable and do not install one another. There is no repository-wide workload release profile; pass each chart its own values and applicable `global` settings. Between independent releases, global values are not passed automatically. The `platform-apps` composition is a scoped exception: its shared resolver merges cluster `global`, namespace and unit overlays, then explicitly opted-in component adapters. External charts receive no common globals unless they already appear in that application's explicit `values`.

## Platform-apps shared-default layers

For enabled bundles, the GitOps-repo generator writes an editable
`platform-apps-defaults.yaml` from the canonical defaults. The chart receives
these layers in order:

1. `platform-apps` chart defaults (the canonical baseline);
2. cluster `global` from the generated values file;
3. `namespaceDefaults.<namespace>` as a sparse object matching the global schema;
4. `unitDefaults.<application-name>` using the same sparse object contract;
5. the component's explicit platform-default adapter, followed by existing `app.values` at highest priority.

For global fields, later supplied scalar values override earlier ones and nested
objects merge recursively; omitted fields inherit. Lists replace earlier lists
(an explicit empty list clears them). Empty objects ordinarily contribute no
keys; the scheduling exception is deliberate: non-empty `nodeSelector` maps
merge by key, while `nodeSelector: {}` clears inherited selector keys.
`tolerations` lists replace earlier lists, including explicit `[]` to clear.
Application-level `global` participates at highest global-overlay priority;
existing `app.values` remains the highest-priority component-values input after
the adapter projection. These rules apply only to the scoped `platform-apps`
resolver, not ordinary Helm value merging in standalone releases.
Applications without an explicit telemetry adapter receive no
cluster/namespace/unit global projection; their existing `values` remain intact.

## Versioned platform-default adapter registry

Registry contract version: `1` (the `platformDefaults` values are the stable IDs;
chart paths are exact source identities, not inferred from chart names).

| Adapter ID | Component / supported chart API | Inputs projected | Ignored | Priority and boundaries |
|---|---|---|---|---|
| `telemetry-agent` | `charts/agents/telemetry-agent/v0` | `global.clusterName`, `global.environment`, telemetry endpoint and Secret *references*, global scheduling selector/tolerations into `cluster` | Other global fields; no secret values | Namespace → unit → app globals resolve first; explicit app values override projection. Legacy top-level `nodeSelector` remains supported. |
| `telemetry-agent-standalone` | `charts/agents/telemetry-agent-standalone/v0` | `global.clusterName`, `global.environment`, global scheduling selector/tolerations into `gateway` | Other global fields | Same precedence and app-values override; standalone component API is not conflated with the operator chart. |
| `applications` | `charts/capabilities/applications/v0` | `global.clusterName`, `global.environment`, `global.platform.security`, and `global.platform.scheduling` | Other global fields, including telemetry and credentials | Same precedence and app-values override. Only this exact in-repository Git Helm path is accepted; native workload spec stays caller-owned. |

All three adapters are opt-in. The adapter/source pair is validated; unknown IDs
are rejected by the schema and no adapter is selected by chart-name guessing.
Shared credentials are never projected: telemetry Secret names/keys are
references only. Third-party/external charts receive no common `global` unless
the user explicitly includes it in `app.values`. Additional component adapters
remain unregistered until their source identity, API projection, precedence,
ignored fields and tests are established.

Argo bundles reference the generated file as a second Git value source and track
the explicitly configured `repository.branch`; the pinned chart source remains
independent. Flux bundles use Kustomize `configMapGenerator` and
`HelmRelease.spec.valuesFrom` for that same file. Editing and committing the
cluster values is therefore part of the controller's source tree, not an inert
generated artifact. The root Argo Application or Flux Kustomization must track
the branch containing the edit.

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
| DNS internal | off by default; TTL 30 | CoreDNS exact rewrite hostname → gateway Service |
| DNS public | off | Explicit ExternalDNS; private routes without publication label |
| SSO | off by default; Authentik | Real Argo OIDC/MFA/group RBAC adapter |
| Secrets | references; storeKind `ClusterSecretStore` | ESO; tenant developer does not get Store/Secret management |
| Backup | required `true`; retention `30d` | PostgreSQL/Barman; destination/credentials set by the consumer |
| Telemetry | off; OTLP http/protobuf | Application SDK env; endpoint/Secret refs also available to OTLP collector |
| Registry | prefix empty; pullSecrets `[]` | Application image prefix; application/cloudflared pullSecrets; cloudflared repository set separately |
| Cloud | generic; region empty | Metadata; IAM/LB/CSI via explicit provider integration |

The Namespace/Service identity adapter values agree: `access/authentik-server`, `access/authentik-db-rw`, `argocd/argocd-server`. On rename, consistent upstream overrides, policies, and references are needed. A detected mismatch causes an error.

In upstream charts, replicas, env, volumes, and other specifics are set in alias blocks such as `networking.envoyGateway`; delivery controllers use the `platform-apps.catalog.argoCd`, `catalog.argoRollouts`, `catalog.argoWorkflows`, and `catalog.flux` recipes, while the `delivery` chart keeps only Argo identity ConfigMap data, Cilium policies, and optional WorkflowTemplate/CronWorkflow resources. Child-Application health customization belongs with the delivery identity configuration. Authentik/OAuth2 Proxy upstream values live in the `platform-apps` `catalog.authentik`/`catalog.oauth2Proxy` recipes; the `access` chart keeps identity-specific blueprint/ServiceAccount/network resources. Cilium and ExternalDNS likewise live in the `platform-apps` `catalog.cilium`/`catalog.externalDns` recipes, while the `networking` chart keeps Gateway/route/DNS templates plus the OCI Envoy Gateway subchart. A cross-chart bundle is not shipped. An arbitrary third-party chart does not become compatible with our globals automatically. For new applications, use the official chart for the application (with a small values adapter where needed); the `applications` capability templates cover Jobs, CronJobs and StatefulSets rendered from values.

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

`scheduling.nodeSelector` selects existing labels. The label `security=trusted` without RBAC/admission/NodeRestriction does not create a boundary. If a tenant cannot use another pool, an additional admission policy for scheduling is needed. Hard isolation of untrusted tenants by node is not provided by the current charts.

EKS Pod Identity/IRSA requires an IAM role/trust, association/ServiceAccount annotation, and allowed audience tokens. The strict workload baseline currently disallows projected ServiceAccount tokens. A separately considered profile is needed; do not globally weaken policy for all applications.

NetworkPolicy does not isolate the host kernel and does not replace a separate cluster for hostile tenants. User namespaces are not VM isolation. Management/dev/prod in separate clusters are independent root releases and shared chart versions, not shared credentials/root tokens.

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
