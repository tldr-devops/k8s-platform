# First HTTP application

**Type:** offline render by default, with an optional disposable-kind HTTP
smoke when the caller provides an approved image digest and pinned tools. It is
not a production configuration.

This example uses the `applications.deployments` contract to render a
Deployment and an explicitly enabled internal `ClusterIP` Service. The image
is a placeholder (`example.invalid`); replace it with an approved immutable
image whose process listens on port 8080 and serves HTTP before deployment.
The placeholder is never pulled or executed. A live result is claimed only
when a caller runs the separate smoke below and records its output.

## Render offline

From the repository root:

```sh
helm template first-http charts/capabilities/applications/v0 \
  --namespace examples \
  --values examples/01-first-application/values.yaml
```

Helm applies the chart values schema. The output should contain one
`apps/v1` Deployment and one `v1` ClusterIP Service in namespace `examples`.
The Deployment declares a container port, HTTP readiness probe, and HTTP
liveness probe; those are Kubernetes-native configuration, not evidence that
the placeholder image implements the endpoint. The Service is internal to the
cluster and does not create Ingress, Gateway, or external access.

## Optional disposable HTTP smoke

`make test-e2e` delegates to `tests/e2e-kind.sh`. It requires the already
available `kind`, `kubectl`, and `helm` versions pinned in `ci/versions.conf`,
Python 3, an explicitly selected operator-approved rootless kind provider, and
`HTTP_TEST_IMAGE` set to a caller-approved `registry/path@sha256:<64 lowercase
hex>` reference. The image must be publicly pullable without private credentials,
serve `GET /` with a 2xx response on port 8080, run as UID/GID 10001, and work
with a read-only root filesystem. The harness does not install tools, request
or inject credentials, create image pull Secrets, or use ambient kubeconfig.
The selected local runtime may use its normal config to obtain the public pinned
kind node image if it is not cached; run only with the already-approved runtime
configuration and do not rely on private registry credentials. It uses the
repository-pinned Kubernetes 1.36 kind node image,
isolated kubeconfig/Helm state, a unique cluster and namespace, a loopback-only
port-forward, and removes only resources it created.

After independently verifying the image approval, provenance and digest using
the organization's trusted source, set `APPROVED_IMAGE_DIGEST_REF` from that
record and run:

```sh
export KIND_EXPERIMENTAL_PROVIDER=podman # or another already-approved rootless provider
export HTTP_TEST_IMAGE="$APPROVED_IMAGE_DIGEST_REF"
make test-e2e
```

`APPROVED_IMAGE_DIGEST_REF` must already contain the complete immutable image
reference; do not use a tag or the placeholder above. The harness validates the
reference format, confirms the exact value is present in the live Deployment,
requires a reported runtime image ID, waits for readiness, and sends one HTTP request to
the internal Service through localhost. The requested immutable Pod/Deployment
spec and reported runtime `imageID` are separate evidence; the harness does not
infer that their digests are equivalent. Optionally set
`HTTP_TEST_RUNTIME_DIGEST=sha256:<64 lowercase hex>` using an independently
verified expected runtime imageID digest to require an exact comparison. Do not
derive it from the requested reference or assume an OCI index digest is the
platform-specific runtime imageID digest. Without it, the runtime digest is
reported only as an observation. The script does not independently
attest the publisher or resolve a tag: those supply-chain checks remain the
caller's responsibility. It also does not configure or elevate the selected
container runtime; stop if the approved rootless boundary is unavailable.

Offline rendering and API-corpus checks remain distinct: they validate chart
schema/rendering and Kubernetes object acceptance, but do not pull or execute
the application image, prove readiness, route a request, or provide hosted-CI
or staging evidence.

## Tenant composition evidence

`tests/test_documentation.py::test_opt_in_tenant_and_internal_application_compose_offline`
renders this application into `example-tenant` and independently renders that
tenant's Namespace with public-gateway opt-in disabled. It checks matching
namespace names, Service-to-pod selectors, and the absence of public-route
resources in the application render. The charts are rendered separately: this
does not install either chart, prove namespace existence/order, enforce
NetworkPolicy behavior, test cross-namespace traffic, or verify service
readiness. Both Helm renders use local chart sources and need no cluster.

## Navigation

- [All public examples](../README.md)
- [Application chart contract](../../charts/capabilities/applications/v0/README.md)
- [First application guide](../../docs/getting-started/first-application.md)
- [Application developer navigation](../../docs/README.md#application-developer)
