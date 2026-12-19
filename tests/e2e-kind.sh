#!/usr/bin/env bash
set -Eeuo pipefail

# Disposable local kind smoke harness. Never reads or mutates the user's kubeconfig.
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
KIND_CONFIG="$ROOT/ci/kind.yaml"
APP_CHART="$ROOT/charts/capabilities/applications/v0"
APP_VALUES="$ROOT/examples/01-first-application/values.yaml"

log() { printf '[e2e-kind] %s\n' "$*"; }
fail() { log "ERROR: $*" >&2; exit 2; }

# The image is intentionally an explicit caller input. Tags and digest-only
# references are rejected; approval and provenance must be established before
# invoking this disposable workload test.
HTTP_IMAGE="${HTTP_TEST_IMAGE:-}"
IMAGE_RE='^[a-z0-9]+([.-][a-z0-9]+)*(:[0-9]{1,5})?(/[a-z0-9]+([._-]+[a-z0-9]+)*)+@sha256:[a-f0-9]{64}$'
[[ -n "$HTTP_IMAGE" ]] || fail 'Set HTTP_TEST_IMAGE to a caller-approved registry/path@sha256:<64 lowercase hex> image reference.'
[[ "$HTTP_IMAGE" =~ $IMAGE_RE ]] || fail 'HTTP_TEST_IMAGE must be a fully qualified registry/path@sha256:<64 lowercase hex> reference; tags are not accepted.'

# Do not let kind auto-select a host runtime. The manual fallback narrowly
# supports Podman and never configures, installs, or elevates the runtime.
PROVIDER="${KIND_EXPERIMENTAL_PROVIDER:-podman}"
[[ "$PROVIDER" == podman ]] || fail 'This harness supports only Podman; set KIND_EXPERIMENTAL_PROVIDER=podman.'

# Fail closed unless every project-pinned CLI is already present at its pin.
# This harness does not install or download tools.
# shellcheck source=../ci/versions.env
source "$ROOT/ci/versions.env"
for tool in kind kubectl helm python3 id "$PROVIDER"; do
  command -v "$tool" >/dev/null 2>&1 || fail "Required existing tool is unavailable: $tool (no install fallback)."
done

# Rootless kind must run as an unprivileged user against a local rootless
# Podman service with cgroup v2. Never fall back to a rootful/remote provider.
EFFECTIVE_UID="$(id -u)" || fail 'Unable to determine the effective user ID.'
[[ "$EFFECTIVE_UID" =~ ^[0-9]+$ ]] || fail 'Unable to parse the effective user ID.'
(( 10#$EFFECTIVE_UID > 0 )) || fail 'Run this harness as a non-root user; refusing kind cluster creation.'
PODMAN_INFO="$(podman info --format json 2>/dev/null)" || fail 'Unable to inspect the selected Podman service; refusing kind cluster creation.'
PODMAN_PROFILE="$(python3 -c '
import json
import sys

data = json.load(sys.stdin)
host = data.get("host", {})
security = host.get("security", {})
rootless = "true" if security.get("rootless") is True else "false"
remote_value = host.get("serviceIsRemote")
remote = "true" if remote_value is True else "false" if remote_value is False else "unknown"
print("rootless=%s cgroup=%s remote=%s" % (rootless, host.get("cgroupVersion", "unknown"), remote))
' <<<"$PODMAN_INFO" 2>/dev/null)" || fail 'Podman info did not contain valid runtime metadata; refusing kind cluster creation.'
[[ "$PODMAN_PROFILE" == 'rootless=true cgroup=v2 remote=false' ]] || fail 'Podman must report security.rootless=true, cgroupVersion=v2, and serviceIsRemote=false; refusing kind cluster creation.'
log 'verified non-root caller and local rootless Podman with cgroup v2'

HELM_ACTUAL="$(helm version --short 2>/dev/null)" || fail 'Unable to read Helm version.'
[[ "$HELM_ACTUAL" == "$HELM_VERSION"* ]] || fail "Helm pin mismatch: expected $HELM_VERSION, found $HELM_ACTUAL."
KIND_ACTUAL="$(kind version 2>/dev/null)" || fail 'Unable to read kind version.'
[[ "$KIND_ACTUAL" == *"kind $KIND_VERSION"* ]] || fail "kind pin mismatch: expected $KIND_VERSION, found $KIND_ACTUAL."
KUBECTL_ACTUAL_JSON="$(kubectl version --client -o=json 2>/dev/null)" || fail 'Unable to read kubectl client version.'
KUBECTL_ACTUAL="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["clientVersion"]["gitVersion"])' <<<"$KUBECTL_ACTUAL_JSON")" || fail 'Unable to parse kubectl client version.'
[[ "$KUBECTL_ACTUAL" == "$KUBECTL_VERSION" ]] || fail "kubectl pin mismatch: expected $KUBECTL_VERSION, found $KUBECTL_ACTUAL."

# Reuse the repository's pinned Kubernetes 1.36 kind node image digest.
KIND_IMAGE="$(python3 - "$ROOT/ci/matrix.json" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as source:
    matrix = json.load(source)
entry = next((item for item in matrix["include"] if item.get("kubernetes") == "1.36"), None)
image = entry.get("image", "") if entry else ""
if not re.fullmatch(r"kindest/node:v1\.36\.[0-9]+@sha256:[0-9a-f]{64}", image):
    raise SystemExit("ci/matrix.json has no valid pinned Kubernetes 1.36 kind image digest")
print(image)
PY
)" || fail 'Unable to resolve the pinned Kubernetes 1.36 kind node image.'

RUN_ID="k8s-platform-e2e-$$-${RANDOM}"
CONTEXT="kind-$RUN_ID"
NAMESPACE="e2e-$RUN_ID"
RELEASE="first-http"
WORK_DIR=""
KUBECONFIG_FILE=""
PORT_FORWARD_PID=""
CREATE_ATTEMPTED=0
CLUSTER_CREATED=0
NAMESPACE_CREATED=0

cleanup() {
  local status=$?
  local clusters=""
  local cluster_found=0
  trap - EXIT INT TERM

  if [[ -n "$PORT_FORWARD_PID" ]]; then
    kill "$PORT_FORWARD_PID" >/dev/null 2>&1 || true
    wait "$PORT_FORWARD_PID" >/dev/null 2>&1 || true
  fi

  if (( status != 0 && NAMESPACE_CREATED )) && [[ -s "$KUBECONFIG_FILE" ]]; then
    log 'collecting bounded diagnostics (pods/events only)' >&2
    kube -n "$NAMESPACE" get pods -o wide >&2 || true
    kube -n "$NAMESPACE" get events --sort-by=.lastTimestamp >&2 || true
  fi
  if (( NAMESPACE_CREATED )) && [[ -s "$KUBECONFIG_FILE" ]]; then
    kube delete namespace "$NAMESPACE" --wait=true --timeout=30s >/dev/null 2>&1 || true
  fi

  if (( CLUSTER_CREATED )); then
    log "deleting only cluster created by this run: $RUN_ID"
    kind delete cluster --name "$RUN_ID" >/dev/null 2>&1 || status=1
  elif (( CREATE_ATTEMPTED )); then
    # kind may leave a partial cluster after a failed create; delete only this
    # unique name, and only if it appeared after the pre-create collision check.
    clusters="$(kind get clusters 2>/dev/null)" || clusters=""
    while IFS= read -r existing; do
      if [[ "$existing" == "$RUN_ID" ]]; then
        cluster_found=1
        break
      fi
    done <<<"$clusters"
    if (( cluster_found )); then
      kind delete cluster --name "$RUN_ID" >/dev/null 2>&1 || status=1
    fi
  fi

  if [[ -n "$WORK_DIR" && -d "$WORK_DIR" ]]; then
    rm -rf -- "$WORK_DIR"
  fi
  log "finished with status $status"
  exit "$status"
}

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/k8s-platform-e2e.XXXXXXXX")"
KUBECONFIG_FILE="$WORK_DIR/kubeconfig"
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Isolate all client state and explicitly target the task-created kubeconfig.
export KUBECONFIG="$KUBECONFIG_FILE"
export KIND_EXPERIMENTAL_PROVIDER="$PROVIDER"
export HELM_CONFIG_HOME="$WORK_DIR/helm/config"
export HELM_CACHE_HOME="$WORK_DIR/helm/cache"
export HELM_DATA_HOME="$WORK_DIR/helm/data"
mkdir -p "$HELM_CONFIG_HOME" "$HELM_CACHE_HOME" "$HELM_DATA_HOME"

kube() {
  kubectl --kubeconfig "$KUBECONFIG_FILE" --context "$CONTEXT" --request-timeout=15s "$@"
}

EXISTING_CLUSTERS="$(kind get clusters)" || fail 'Unable to inspect the selected local kind provider.'
while IFS= read -r existing; do
  [[ "$existing" != "$RUN_ID" ]] || fail "Refusing to reuse existing cluster name: $RUN_ID."
done <<<"$EXISTING_CLUSTERS"

log "creating disposable kind cluster $RUN_ID using the pinned Kubernetes 1.36 node image"
CREATE_ATTEMPTED=1
kind create cluster --name "$RUN_ID" --image "$KIND_IMAGE" --config "$KIND_CONFIG" --kubeconfig "$KUBECONFIG_FILE" --wait 120s
CLUSTER_CREATED=1
log 'waiting up to 120s for cluster nodes'
kube wait --for=condition=Ready nodes --all --timeout=120s
kube create namespace "$NAMESPACE"
NAMESPACE_CREATED=1

# Execute the existing first-HTTP chart with a digest-only caller image and a
# fixed least-privilege pod profile. No imagePullSecret is created or mounted.
helm upgrade --install "$RELEASE" "$APP_CHART" \
  --kubeconfig "$KUBECONFIG_FILE" --kube-context "$CONTEXT" \
  --namespace "$NAMESPACE" \
  --values "$APP_VALUES" \
  --set-string "deployments.web.spec.template.spec.containers[0].image=$HTTP_IMAGE" \
  --set deployments.web.spec.template.spec.automountServiceAccountToken=false \
  --set deployments.web.spec.template.spec.hostNetwork=false \
  --set deployments.web.spec.template.spec.hostPID=false \
  --set deployments.web.spec.template.spec.hostIPC=false \
  --set deployments.web.spec.template.spec.securityContext.runAsNonRoot=true \
  --set deployments.web.spec.template.spec.securityContext.runAsUser=10001 \
  --set deployments.web.spec.template.spec.securityContext.runAsGroup=10001 \
  --set deployments.web.spec.template.spec.securityContext.seccompProfile.type=RuntimeDefault \
  --set deployments.web.spec.template.spec.containers[0].securityContext.allowPrivilegeEscalation=false \
  --set deployments.web.spec.template.spec.containers[0].securityContext.privileged=false \
  --set deployments.web.spec.template.spec.containers[0].securityContext.readOnlyRootFilesystem=true \
  --set deployments.web.spec.template.spec.containers[0].securityContext.capabilities.drop[0]=ALL \
  --wait --timeout 180s --history-max 1

mapfile -t deployment_resources < <(kube -n "$NAMESPACE" get deployments -o name)
mapfile -t service_resources < <(kube -n "$NAMESPACE" get services -o name)
(( ${#deployment_resources[@]} == 1 )) || fail "Expected exactly one Deployment in $NAMESPACE; found ${#deployment_resources[@]}."
(( ${#service_resources[@]} == 1 )) || fail "Expected exactly one Service in $NAMESPACE; found ${#service_resources[@]}."
deployment_name="${deployment_resources[0]##*/}"
service_name="${service_resources[0]##*/}"
[[ "$deployment_name" == "$service_name" ]] || fail 'First-HTTP Deployment and Service names do not match.'
kube -n "$NAMESPACE" rollout status "deployment/$deployment_name" --timeout=120s

deployment_image="$(kube -n "$NAMESPACE" get "deployment/$deployment_name" -o 'jsonpath={.spec.template.spec.containers[0].image}')"
[[ "$deployment_image" == "$HTTP_IMAGE" ]] || fail 'The live Deployment image differs from the caller-supplied digest reference.'
image_id="$(kube -n "$NAMESPACE" get pods -o 'jsonpath={.items[0].status.containerStatuses[0].imageID}')"
[[ -n "$image_id" && "$image_id" == *sha256:* ]] || fail 'The ready Pod did not report a runtime image ID containing a digest.'
runtime_image_digest="sha256:${image_id##*sha256:}"
if [[ -n "${HTTP_TEST_RUNTIME_DIGEST:-}" ]]; then
  python3 "$ROOT/tests/check-runtime-image-id.py" "$image_id" "$HTTP_TEST_RUNTIME_DIGEST" || fail 'Pod runtime imageID did not match the independently supplied expected runtime digest.'
  log "Pod runtime imageID matches independently supplied expected runtime digest $HTTP_TEST_RUNTIME_DIGEST"
else
  log "Pod runtime imageID observed (not compared with requested image reference): $runtime_image_digest"
fi
log "live Deployment spec retains the caller-requested image reference ${HTTP_IMAGE##*@}; this is not runtime digest equivalence evidence"

local_port="$(python3 - <<'PY'
import socket

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"
port_forward_log="$WORK_DIR/port-forward.log"
kubectl --kubeconfig "$KUBECONFIG_FILE" --context "$CONTEXT" --namespace "$NAMESPACE" \
  port-forward --address 127.0.0.1 "service/$service_name" "$local_port:80" >"$port_forward_log" 2>&1 &
PORT_FORWARD_PID=$!

python3 - "$local_port" <<'PY'
import sys
import time
import urllib.error
import urllib.request

url = f"http://127.0.0.1:{sys.argv[1]}/"
deadline = time.monotonic() + 30
last_error = "no response"
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            if 200 <= response.status < 300:
                print(f"HTTP GET / -> {response.status}")
                raise SystemExit(0)
            last_error = f"HTTP {response.status}"
    except urllib.error.HTTPError as error:
        last_error = f"HTTP {error.code}"
        if 400 <= error.code < 500:
            break
    except urllib.error.URLError as error:
        last_error = str(error.reason)
    time.sleep(1)
print(f"HTTP request failed within 30 seconds: {last_error}", file=sys.stderr)
raise SystemExit(1)
PY

kill "$PORT_FORWARD_PID" >/dev/null 2>&1 || true
wait "$PORT_FORWARD_PID" >/dev/null 2>&1 || true
PORT_FORWARD_PID=""
log "disposable HTTP workload test passed in cluster $RUN_ID, namespace $NAMESPACE"
