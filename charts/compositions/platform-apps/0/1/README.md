# platform-apps (0/1)

`platform-apps` is a standalone Helm chart for a passive application catalog,
opt-in presets, and native Argo CD or Flux delivery resources. It has no
dependency on `gitops-repo` or a generated repository scaffold. By default it
renders nothing; it does not install either controller or the applications
directly.

## Separate preset, topology, and application inputs

The [`presets/minimal.yaml`](presets/minimal.yaml) preset opts into the Gateway
CRDs Git-chart recipe and the OpenTelemetry Collector HTTP Helm-chart recipe.
It contains no cluster topology or source location. Supply those independently:

```sh
(cd charts/compositions/platform-apps/0/1 && \
  helm template platform-apps . \
    -f presets/minimal.yaml \
    -f examples/single-cluster-argocd/topology.yaml \
    -f examples/single-cluster-argocd/applications.yaml)
```

The mixed Argo/Flux example uses the same three-file interface with the two
files under `examples/mixed-argocd-flux/`. A topology selects exactly one
controller per cluster. `applications.<cluster-name>` holds optional
application-specific recipes; the passive catalog defaults and named preset
remain independent from topology. Set `catalog.<recipe>.enabled: true` to opt
into a single recipe without selecting the whole `minimal` preset.

## Shared platform defaults and explicit component adapters

The canonical global defaults are packaged in
`charts/generators/gitops-repo/v0/values.yaml`; its full schema is the
`definitions.globalContract` entry in that chart's `values.schema.json`.
`scripts/sync-common.py` projects that source into this resolver and the
explicitly supported standalone consumers. The chart receives a cluster-level
`global` object, then resolves `namespaceDefaults.<namespace>`,
`unitDefaults.<application-name>`, and an opted-in adapter's projected values in
that order. The existing per-application `values` object is merged last and
remains the highest-priority chart-specific input. Namespace and unit values are
the same sparse global object; omitted fields inherit. Non-empty selector maps
merge by key, while explicit `nodeSelector: {}` clears inherited selectors and
`tolerations: []` clears inherited tolerations.

Only applications explicitly setting `platformDefaults` receive a projection;
the supported adapters are `telemetry-agent` and
`telemetry-agent-standalone`. They enrich telemetry with cluster and environment
attributes and project the shared selector/tolerations only to the gateway
Deployment. The operator chart's node DaemonSet and the standalone
`nodeAgent` retain their Linux selector and `Exists` toleration defaults. Other
components, including external Helm charts, receive no shared `global` values
unless those values are explicitly present in their own `values` object.

The passive catalog still has no automatic opt-ins. A custom application can
request the standalone adapter only for its matching first-party chart path:

```yaml
applications:
  demo-cluster:
  - name: telemetry-gateway
    namespace: observability
    release: telemetry-gateway
    platformDefaults: telemetry-agent-standalone
    source:
      type: git-helm
      url: https://git.example.invalid/k8s-platform
      revision: 0123456789abcdef0123456789abcdef01234567
      path: charts/agents/telemetry-agent-standalone/v0
    values:
      features:
        agent: {enabled: true}
        gateway: {enabled: true}
```

The schema and renderer reject an adapter attached to another chart path.
Setting no adapter preserves legacy `values` behavior and does not send arbitrary
platform defaults to the chart.

### Argo-owned secure baseline

[`presets/secure-baseline.yaml`](presets/secure-baseline.yaml) enables only the
local `security` and `tenants` catalog recipes. It does not install or manage
Argo CD, OpenTelemetry, scanners or Authentik. Bootstrap Argo once from its
existing pinned `catalog.argoCd` chart contract using
[`examples/argo-native-bootstrap-values.yaml`](examples/argo-native-bootstrap-values.yaml)
and the native-Helm owner; do not enable the `catalog.argoCd` recipe under Argo.
The bootstrap Namespace fixture is
[`argocd-namespace.yaml`](../../../../generators/gitops-repo/v0/examples/single-cluster-argocd/bootstrap/argocd-namespace.yaml).
The operator bootstrap sequence is intentionally separate from GitOps and is
not run by this repository:

```sh
kubectl apply -f charts/generators/gitops-repo/v0/examples/single-cluster-argocd/bootstrap/argocd-namespace.yaml
helm repo add argo https://argoproj.github.io/argo-helm
(cd charts/compositions/platform-apps/0/1 && \
  helm upgrade --install argocd argo/argo-cd --version 10.18.2 --namespace argocd \
    --values examples/argo-native-bootstrap-values.yaml)
```

The namespace must exist before Helm; no `--create-namespace` is used. The
native Helm release owns Argo CD, while the subsequent Argo Application owns
`platform-apps` and its child catalog releases. The secure preset never emits a
second Argo CD release.
The secure GitOps example is Argo-only and stages the local security, tenant,
access, delivery, PostgreSQL and networking releases through pinned Git-Helm
recipes. They remain independent releases with no readiness edges. The existing
`minimal-authentik-database-controllers.yaml` and `minimal-authentik.yaml` values
are reused for the CNPG/Barman and Authentik stages. Wait for controller CRDs,
the PostgreSQL Cluster/ObjectStore/Secrets, Access Blueprint, Gateway APIs and
Cilium controller before each dependent stage. No monitoring or scanner is
selected. See [`docs/lifecycle.md`](../../../../../docs/lifecycle.md) and
[`docs/authentication.md`](../../../../../docs/authentication.md).
The networking stage provisions both Cilium Gateways with no Tailscale class,
hostname annotation or VPN recipe. Both built-in Authentik/Argo routes remain
private; the public Gateway has no built-in route or DNS record. Both gateway
source ranges are synthetic TEST-NET placeholders; future workloads require
explicit public exposure, a reviewed range and tenant gateway permission.

### Optional minimal VPA overlay

[`presets/minimal-vpa-recommender.yaml`](presets/minimal-vpa-recommender.yaml)
is an opt-in overlay (not part of the chart defaults) that preserves the
former minimal-profile VPA subchart behavior through the named `vpa` recipe:

| Former combined bundle input | This overlay |
| --- | --- |
| `autoscaling.features.vpa.enabled: true` | `catalog.vpa.enabled: true` |
| `autoscaling.vpa.recommender.enabled: true` | `catalog.vpa.values.recommender.enabled: true` |
| `autoscaling.vpa.updater.enabled: false` | `catalog.vpa.values.updater.enabled: false` |
| `autoscaling.vpa.admissionController.enabled: false` | `catalog.vpa.values.admissionController.enabled: false` |

It is recommendation-only: the recommender runs, but the updater and
admission controller stay off, so no workload resources are resized
automatically. Apply it explicitly alongside a topology file, with or without
the `minimal` preset:

```sh
(cd charts/compositions/platform-apps/0/1 && \
  helm template platform-apps . \
    -f presets/minimal-vpa-recommender.yaml \
    -f examples/single-cluster-argocd/topology.yaml)
```

Generic defaults stay passive: `catalog.vpa.enabled: false` and
`catalog.vpa.values: {}` in `values.yaml`. The `VerticalPodAutoscaler` CRs
themselves are not part of this overlay; they remain independently managed by
the autoscaling capability chart through its own explicit values.
Enabling this recipe creates a `vpa` release in namespace `vpa`; reconcile
release ownership before adoption if a capability-managed VPA release exists.

### Optional minimal Authentik database-controller overlay

[`presets/minimal-authentik-database-controllers.yaml`](presets/minimal-authentik-database-controllers.yaml)
enables only the existing CloudNativePG `0.29.2` and Barman Cloud `0.9.0`
catalog sources, each as an independent Argo Application or Flux HelmRelease.
The standalone `postgresql` instance package remains a separate release at
chart version `18.0.0` (PostgreSQL image `18.7`); consumer-supplied values
configure the Authentik Cluster, storage and existing `authentik-backups`
ObjectStore reference, while preserving the chart's 30-day backup retention
default. Because the ObjectStore is referenced rather than created by this
chart, its actual retention policy remains external and must be verified there.
Apply the instance only after the controller CRDs and
deployments are ready, then enable the Authentik application using
[`presets/minimal-authentik.yaml`](presets/minimal-authentik.yaml) only after
the Cluster and its credential/CA Secrets are ready. This composition emits no
readiness dependency between sources; stage and verify each release explicitly.

## Local first-party chart recipes

The default catalog includes disabled Git-Helm recipes for `security`,
`tenants`, `access`, `delivery`, `postgresql` and `networking`. Each recipe points
to one existing chart path and renders as its own Argo Application or Flux
HelmRelease; none is a dependency or subchart of `platform-apps`. Their source
URL and immutable repository commit are empty in passive defaults. The
`secure-baseline` preset supplies `.invalid`/synthetic pins for rendering only;
replace them with an approved repository and immutable commit. These recipes are
used by the staged `gitops-repo` secure example, which waits for controllers,
CRDs, database Secrets and Gateway APIs between overlays. Do not select all
stages at once: this chart has no readiness or `dependsOn` automation.
Flux HelmReleases explicitly set `install.createNamespace:false`: the owning
`tenants` release must create target namespaces before child releases are
reconciled, while the initial platform-apps release targets the pre-existing
Flux controller namespace.

## Source pin contract

- Git sources require a lowercase 40- or 64-character commit SHA. Argo CD
  receives it as `Application.spec.source.targetRevision`; Flux receives it as
  `GitRepository.spec.ref.commit`. Branch names and tags are not accepted.
- HTTP Helm sources require an exact semantic version, not a range. Argo CD
  receives the version as `targetRevision`; Flux receives it as
  `HelmRelease.spec.chart.spec.version`.
- OCI sources require a `sha256:<64 lowercase hex>` digest and are supported
  only for Flux here. Set `source.url` to the OCI chart URL including the
  chart path. The digest is written to `OCIRepository.spec.ref.digest`
  and the `HelmRelease` references that `OCIRepository` using `chartRef`. This
  chart does not claim that Argo CD `targetRevision` provides equivalent OCI
  digest pinning, so OCI sources are rejected for Argo delivery.

The example application fixtures use synthetic `.invalid` endpoints and
format-only pins; they are not deployable and do not prove artifact identity.
The built-in recipes below use exact versions from the chart's checked-in
`values.yaml`; these source-only mappings do not attest artifact identity. No credentials
belong in chart values. Configure private repository access out of band using
the controller's existing identity mechanism. Credential-free HTTPS or
SCP-style Git URLs are supported; credential-bearing URL authorities are
rejected.

HTTP recipes render exact SemVer, not an artifact digest. Existing `Chart.lock`
files pin the dependency metadata used by the capability charts, but those locks
are not consumed by Argo CD or Flux and do not provide byte-level verification
for a controller's later repository fetch. Verify chart provenance where
available or use a digest-capable source for stronger artifact identity.

## Built-in public HTTP Helm recipes

These source-only recipes are all disabled by default and remain opt-in outside
the `minimal` and `secure-baseline` presets. Their `values` objects preserve the
source-chart alias values from the existing capability dependencies; empty
aliases remain `{}`.
The catalog does not copy capability-only templates, policies, custom resources,
or the lifecycle of associated local instances. Those capability charts remain
available and are not removed by this catalog. In particular, operator and
instance charts remain separate recipes where the existing source pins and
values are representable (CloudNativePG/Barman, ClickStack Operators, and
Rook/Ceph Cluster). Secret references are preserved by name only; no credential
values are embedded. Recipe release and namespace fields are defaults, not
verified mappings of a live Helm release. Enabling one does not adopt existing
ownership and can collide with a capability-managed release; reconcile the
owner and rendered resource names before opting in.

For upstream Argo CD installations using App of Apps with wave gating, the
optional child-Application health customization is in
[`examples/argocd-health-values.yaml`](examples/argocd-health-values.yaml).
It remains a separate upstream-chart values example and is not enabled by
this composition's defaults.

| Catalog key | Chart @ version | Public HTTP repository |
| --- | --- | --- |
| `argoCd` | `argo-cd` @ `10.18.2` | `https://argoproj.github.io/argo-helm` |
| `argoRollouts` | `argo-rollouts` @ `2.43.12` | `https://argoproj.github.io/argo-helm` |
| `argoWorkflows` | `argo-workflows` @ `2.0.18` | `https://argoproj.github.io/argo-helm` |
| `authentik` | `authentik` @ `2026.8.5` | `https://charts.goauthentik.io` |
| `barmanCloud` | `plugin-barman-cloud` @ `0.9.0` | `https://cloudnative-pg.github.io/charts` |
| `cilium` | `cilium` @ `1.20.5` | `https://helm.cilium.io` |
| `clickhouseOperator` | `altinity-clickhouse-operator` @ `0.27.4` | `https://helm.altinity.com` |
| `clickstackOperators` | `clickstack-operators` @ `1.1.1` | `https://clickhouse.github.io/ClickStack-helm-charts` |
| `cloudnativePg` | `cloudnative-pg` @ `0.29.2` | `https://cloudnative-pg.github.io/charts` |
| `externalDns` | `external-dns` @ `1.23.0` | `https://kubernetes-sigs.github.io/external-dns/` |
| `externalSecrets` | `external-secrets` @ `2.15.0` | `https://charts.external-secrets.io` |
| `flux` | `flux2` @ `2.20.0` | `https://fluxcd-community.github.io/helm-charts` |
| `harbor` | `harbor` @ `1.19.4` | `https://helm.goharbor.io` |
| `keda` | `keda` @ `2.21.1` | `https://kedacore.github.io/charts` |
| `kyverno` | `kyverno` @ `3.10.0` | `https://kyverno.github.io/kyverno/` |
| `metricsServer` | `metrics-server` @ `3.14.0` | `https://kubernetes-sigs.github.io/metrics-server/` |
| `nats` | `nats` @ `2.15.2` | `https://nats-io.github.io/k8s/helm/charts/` |
| `oauth2Proxy` | `oauth2-proxy` @ `10.7.4` | `https://oauth2-proxy.github.io/manifests` |
| `openbao` | `openbao` @ `0.30.0` | `https://openbao.github.io/openbao-helm` |
| `opentelemetryOperator` | `opentelemetry-operator` @ `0.129.2` | `https://open-telemetry.github.io/opentelemetry-helm-charts` |
| `perconaMongo` | `psmdb-operator` @ `1.23.2` | `https://percona.github.io/percona-helm-charts/` |
| `perconaMysql` | `pxc-operator` @ `1.20.1` | `https://percona.github.io/percona-helm-charts/` |
| `rookCluster` | `rook-ceph-cluster` @ `1.21.2` | `https://charts.rook.io/release` |
| `rookOperator` | `rook-ceph` @ `1.21.2` | `https://charts.rook.io/release` |
| `sealedSecrets` | `sealed-secrets` @ `2.22.0` | `https://bitnami.github.io/sealed-secrets` |
| `strimziKafkaOperator` | `strimzi-kafka-operator` @ `1.3.1` | `https://strimzi.io/charts` |
| `tailscaleOperator` | `tailscale-operator` @ `1.104.7` | `https://pkgs.tailscale.com/helmcharts` |
| `trivyOperator` | `trivy-operator` @ `0.32.1` | `https://aquasecurity.github.io/helm-charts/` |
| `valkey` | `valkey` @ `1.0.0` | `https://valkey.io/valkey-helm/` |
| `velero` | `velero` @ `12.2.5` | `https://vmware-tanzu.github.io/helm-charts` |
| `vpa` | `vpa` @ `5.2.0` | `https://charts.fairwinds.com/stable` |

The disabled Harbor source recipe retains chart version `1.19.4`; its upstream
metadata records app version `2.15.4` and Kubernetes range
`>=1.34.0-0 <1.37.0-0`. These compatibility declarations are not checked
against a live cluster and do not establish artifact identity.

These are source-and-values mappings, not parity replacements for their
capability charts. For example, Authentik retains a reference to the
capability-managed `platform-authentik-applications` ConfigMap; Argo CD keeps
its existing `configs.cm.create: false` and `configs.rbac.create: false`
settings; the OpenTelemetry Operator recipe expects cert-manager for its
admission webhook. Review those prerequisites before opting in. The existing
ClickStack capability retains Secret references and its bundled stateful
MongoDB settings. The Strimzi recipe retains `watchAnyNamespace: true` and
`createGlobalResources: true`; review the cluster-scoped permissions before
opting in. Valkey also retains the existing `+@all` ACL permissions and requires a separate
least-privilege review before deployment. The Valkey authentication and
Secret-reference rules apply to the named `catalog.valkey` recipe and to a direct
inline HTTP Helm application whose source has chart `valkey`, regardless of
repository URL; a Valkey chart served from any other URL (for example a mirror)
is recognized by that check. The Tailscale
rules apply to the named `catalog.tailscaleOperator` recipe and
to a direct inline HTTP Helm application whose source has chart
`tailscale-operator`, regardless of repository URL: non-empty `oauth.clientId`,
`oauth.clientSecret` or `oauth.audience` values are rejected, and
`apiServerProxyConfig.mode`/`allowImpersonation` must remain the string
`"false"`. Other chart identities (renamed charts) are not recognized by
these checks and require separate review. OpenBao and Valkey retain PVC
retention values, but deleting their Helm releases can still change lifecycle
ownership; this chart does not automate that transition.

The ClickStack chart is intentionally not a new recipe: its current dependency
values use explicit null tombstones for secret fields, and Helm coalescing removes
those fields from this chart's values before template rendering. The existing
object-valued recipe contract cannot pass those delete overrides faithfully, so
the ClickStack source remains in its capability chart until a null-preserving
contract is designed and verified.

OCI-only dependencies such as cert-manager and Envoy Gateway are not HTTP
recipes. Other local dependency charts (including Kafka, RabbitMQ, RabbitMQ
Operator, Cloudflared, and the telemetry agent) remain in their current roots.
The PostgreSQL instance remains a separate local chart release through its
disabled Git-Helm recipe, not an operator subchart. The existing OpenTelemetry Collector HTTP recipe is also unchanged: its
source URL and version are still user-supplied, so it is not counted as a
verified pinned source.

## Ownership and lifecycle

Argo CD `Application` resources and Flux `GitRepository`, `HelmRepository`,
`OCIRepository`, `Kustomization`, and `HelmRelease` resources are emitted only
for the selected controller. Argo Applications have no automated sync or
prune policy. Flux Kustomizations set `prune: false`; deleting a HelmRelease
may still uninstall its Helm release, so review release ownership and
persistent-resource retention before changing the source. Keep controller,
CRD, and stateful-instance lifecycles separate. This chart has no controller
credentials, cluster bootstrap, release automation, or live deployment logic.

Helm validates chart values and rendering, not controller versions, CRDs,
RBAC, repository access, or reconciliation. Verify those independently before
adoption. The isolated render test is `bash tests/ci-platform-apps.sh`; it
renders this chart only. The optional GitOps repository structure generator is
documented in [`gitops-repo`](../../../../generators/gitops-repo/v0/README.md).
