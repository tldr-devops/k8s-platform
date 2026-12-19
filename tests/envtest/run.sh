#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
HARNESS_DIR="${ROOT}/tests/envtest"
GO_IMAGE="docker.io/library/golang:1.26.12-bookworm@sha256:e3f6547f673c938b5f12db74f18a76c619f4c424cdd2939a56fd8b49d18e169c"
PYTHON_IMAGE="docker.io/library/python:3.11.18-slim-bookworm@sha256:0f6686ddd2ccdb042d2b5b15f1cc6f015b2fdf5dc159fcccd9d4ad9d70904898"
CHART_ROOT="${ROOT}"
RENDER_DIR="${ROOT}/build/render/1.36"
KNOWN_EMPTY=""
KNOWN_UNVALIDATED=""
SERVER_KUBECONFIG=""
SERVER_CONTEXT=""
EXPECTED_SERVER_VERSION=""
SERVER_KUBECTL=""
NATIVE=false

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --native)
      NATIVE=true
      shift
      ;;
    --chart-root)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=chart-root\n' >&2; exit 2; }
      CHART_ROOT="$2"
      shift 2
      ;;
    --render-dir)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=render-dir\n' >&2; exit 2; }
      RENDER_DIR="$2"
      shift 2
      ;;
    --known-empty)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=known-empty\n' >&2; exit 2; }
      KNOWN_EMPTY="$2"
      shift 2
      ;;
    --known-unvalidated)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=known-unvalidated\n' >&2; exit 2; }
      KNOWN_UNVALIDATED="$2"
      shift 2
      ;;
    --server-kubeconfig)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=server-kubeconfig\n' >&2; exit 2; }
      SERVER_KUBECONFIG="$2"
      shift 2
      ;;
    --server-context)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=server-context\n' >&2; exit 2; }
      SERVER_CONTEXT="$2"
      shift 2
      ;;
    --expected-server-version)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=expected-server-version\n' >&2; exit 2; }
      EXPECTED_SERVER_VERSION="$2"
      shift 2
      ;;
    --server-kubectl)
      [[ "$#" -ge 2 ]] || { printf '[envtest] failed reason=MissingValue field=server-kubectl\n' >&2; exit 2; }
      SERVER_KUBECTL="$2"
      shift 2
      ;;
    *)
      printf '[envtest] failed reason=InvalidArguments field=run.sh\n' >&2
      exit 2
      ;;
  esac
done

if [[ -z "${KNOWN_EMPTY}" ]]; then
  KNOWN_EMPTY="${CHART_ROOT}/tests/envtest/known-empty-fixtures.json"
fi
if [[ -z "${KNOWN_UNVALIDATED}" ]]; then
  KNOWN_UNVALIDATED="${CHART_ROOT}/tests/envtest/known-unvalidated.json"
fi

if [[ ! -d "${CHART_ROOT}/charts" || ! -d "${RENDER_DIR}" || ! -f "${KNOWN_UNVALIDATED}" || ! -f "${KNOWN_EMPTY}" ]]; then
  printf '[envtest] failed reason=MissingInput field=chart-or-render-corpus\n' >&2
  exit 2
fi
for path in go.mod go.sum main.go main_test.go assets.lock.json download_assets.py; do
  if [[ ! -f "${HARNESS_DIR}/${path}" ]]; then
    printf '[envtest] failed reason=MissingInput field=%s\n' "$path" >&2
    exit 2
  fi
done

if [[ -n "${SERVER_KUBECONFIG}" || -n "${SERVER_CONTEXT}" || -n "${EXPECTED_SERVER_VERSION}" || -n "${SERVER_KUBECTL}" ]]; then
  if [[ "${NATIVE}" != true || -z "${SERVER_KUBECONFIG}" || -z "${SERVER_CONTEXT}" || -z "${EXPECTED_SERVER_VERSION}" ]]; then
    printf '[envtest] failed reason=KindApiModeRequiresNativeAndExplicitTarget field=server-options\n' >&2
    exit 2
  fi
fi

if [[ "${NATIVE}" == true ]]; then
  if ! command -v go >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1; then
    printf '[envtest] failed reason=NativeToolUnavailable field=go-or-python3\n' >&2
    exit 2
  fi
  go_version="$(env -i PATH="${PATH}" go env GOVERSION)"
  if [[ "${go_version}" != "go1.26.12" ]]; then
    printf '[envtest] failed reason=UnexpectedGoVersion expected=go1.26.12 actual=%s\n' "${go_version}" >&2
    exit 2
  fi
  scratch="$(mktemp -d "${TMPDIR:-/tmp}/k8s-platform-envtest.XXXXXXXX")"
  cleanup() {
    if [[ -n "${scratch}" && -d "${scratch}" ]]; then
      chmod -R u+rwX -- "${scratch}" 2>/dev/null || true
      rm -rf -- "${scratch}"
    fi
  }
  trap cleanup EXIT
  mkdir -p "${scratch}/go-tmp" "${scratch}/assets" "${scratch}/home"
  module_cache="$(env -i PATH="${PATH}" HOME="${HOME:-/tmp}" GOTOOLCHAIN=local go env GOMODCACHE)"
  build_cache="$(env -i PATH="${PATH}" HOME="${HOME:-/tmp}" GOTOOLCHAIN=local go env GOCACHE)"
  go_env=(env -i
    "PATH=${PATH}"
    "HOME=${scratch}/home"
    "TMPDIR=${scratch}"
    "GOTOOLCHAIN=local"
    "GOPROXY=https://proxy.golang.org"
    "GOSUMDB=sum.golang.org"
    "GOMODCACHE=${module_cache}"
    "GOCACHE=${build_cache}"
    "GOTMPDIR=${scratch}/go-tmp"
    "CGO_ENABLED=0")
  (
    cd "${HARNESS_DIR}"
    "${go_env[@]}" go mod download
    "${go_env[@]}" go mod verify
    "${go_env[@]}" go test -mod=readonly ./...
    "${go_env[@]}" go build -mod=readonly -trimpath -o "${scratch}/envtest-runner" .
  )
  if [[ -n "${SERVER_KUBECONFIG}" ]]; then
    if [[ -n "${SERVER_KUBECTL}" ]]; then
      kubectl_path="${SERVER_KUBECTL}"
      if [[ ! -f "${kubectl_path}" || -L "${kubectl_path}" || ! -x "${kubectl_path}" ]]; then
        printf '[envtest] failed reason=ProvidedKubectlUnavailable field=kind-api\n' >&2
        exit 2
      fi
    else
      env -i "PATH=${PATH}" "HOME=${scratch}/home" "TMPDIR=${scratch}" \
        PYTHONDONTWRITEBYTECODE=1 python3 "${HARNESS_DIR}/download_assets.py" "${scratch}/assets"
      kubectl_path="${scratch}/assets/envtest/kubectl"
    fi
    env -i "PATH=${PATH}" "HOME=${scratch}/home" "TMPDIR=${scratch}" \
      "${scratch}/envtest-runner" --chart-root "${CHART_ROOT}" --render-dir "${RENDER_DIR}" \
      --known-empty "${KNOWN_EMPTY}" --known-unvalidated "${KNOWN_UNVALIDATED}" \
      --server-kubeconfig "${SERVER_KUBECONFIG}" --server-context "${SERVER_CONTEXT}" \
      --kubectl "${kubectl_path}" --expected-server-version "${EXPECTED_SERVER_VERSION}"
    exit 0
  fi
  env -i "PATH=${PATH}" "HOME=${scratch}/home" "TMPDIR=${scratch}" \
    PYTHONDONTWRITEBYTECODE=1 python3 "${HARNESS_DIR}/download_assets.py" "${scratch}/assets"
  env -i "PATH=${PATH}" "HOME=${scratch}/home" "TMPDIR=${scratch}" \
    "${scratch}/envtest-runner" --chart-root "${CHART_ROOT}" --render-dir "${RENDER_DIR}" \
    --assets-dir "${scratch}/assets/envtest" --known-empty "${KNOWN_EMPTY}" \
    --known-unvalidated "${KNOWN_UNVALIDATED}"
  exit 0
fi

if [[ "$(id -u)" -eq 0 || "$(uname -m)" != "x86_64" ]]; then
  printf '[envtest] failed reason=RootlessLinuxAmd64Required field=runtime\n' >&2
  exit 2
fi
if ! command -v podman >/dev/null 2>&1 || ! command -v mktemp >/dev/null 2>&1; then
  printf '[envtest] failed reason=PodmanOrTempUnavailable field=runtime\n' >&2
  exit 2
fi
if [[ "$(podman info --format '{{.Host.Security.Rootless}}')" != "true" ]]; then
  printf '[envtest] failed reason=RootlessRequired field=runtime\n' >&2
  exit 2
fi

uid="$(id -u)"
gid="$(id -g)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/k8s-platform-envtest.XXXXXXXX")"
network_name="k8s-platform-envtest-${uid}-$$"
network_created=false
cleanup() {
  if [[ "${network_created}" == true ]]; then
    podman network rm "${network_name}" >/dev/null 2>&1 || true
  fi
  if [[ -n "${scratch}" && -d "${scratch}" ]]; then
    chmod -R u+rwX -- "${scratch}" 2>/dev/null || true
    rm -rf -- "${scratch}"
  fi
}
trap cleanup EXIT
mkdir -p "${scratch}/go/pkg/mod" "${scratch}/go-cache" "${scratch}/go-tmp" "${scratch}/assets"

printf '[envtest] stage=compile-and-unit-tests mode=rootless,bridge\n'
podman run --rm --pull=never \
  --http-proxy=false \
  --network=bridge \
  --userns=keep-id \
  --user "${uid}:${gid}" \
  --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --read-only \
  --tmpfs /tmp:rw,size=2g,mode=1777,nosuid,nodev \
  --mount "type=bind,src=${HARNESS_DIR},dst=/src,ro" \
  --mount "type=bind,src=${scratch},dst=/out,rw" \
  --workdir /src \
  --env HOME=/tmp \
  --env GOPATH=/out/go \
  --env GOMODCACHE=/out/go/pkg/mod \
  --env GOCACHE=/out/go-cache \
  --env GOTMPDIR=/tmp/go-tmp \
  --env GOPROXY=https://proxy.golang.org \
  --env GOSUMDB=sum.golang.org \
  --env GOTOOLCHAIN=local \
  --env CGO_ENABLED=0 \
  --entrypoint /bin/sh "${GO_IMAGE}" -ec \
  'mkdir -p /out/go/pkg/mod /out/go-cache /out/go-tmp /tmp/go-tmp && test "$(go env GOVERSION)" = go1.26.12 && go mod download && go mod verify && go test -mod=readonly ./... && go build -mod=readonly -trimpath -o /out/envtest-runner .'

printf '[envtest] stage=verified-assets mode=rootless,bridge\n'
podman run --rm --pull=never \
  --http-proxy=false \
  --network=bridge \
  --userns=keep-id \
  --user "${uid}:${gid}" \
  --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --read-only \
  --tmpfs /tmp:rw,size=512m,mode=1777,nosuid,nodev,noexec \
  --mount "type=bind,src=${HARNESS_DIR},dst=/src,ro" \
  --mount "type=bind,src=${scratch},dst=/out,rw" \
  --workdir /src \
  --env HOME=/tmp \
  --env TMPDIR=/tmp \
  --env PYTHONDONTWRITEBYTECODE=1 \
  --entrypoint /bin/sh "${PYTHON_IMAGE}" -ec \
  'python /src/download_assets.py /out/assets'

subnet_octet="$((($$ % 200) + 1))"
subnet="198.18.${subnet_octet}.0/24"
gateway="198.18.${subnet_octet}.1"
podman network create --driver bridge --internal --subnet "${subnet}" --gateway "${gateway}" \
  --route "0.0.0.0/0,${gateway}" "${network_name}" >/dev/null
network_created=true

printf '[envtest] stage=fresh-isolated-api-server-side-apply-dry-run mode=rootless,internal-no-egress\n'
podman run --rm --pull=never \
  --http-proxy=false \
  --network="${network_name}" \
  --userns=keep-id \
  --user "${uid}:${gid}" \
  --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --read-only \
  --tmpfs /tmp:rw,size=2g,mode=1777,nosuid,nodev \
  --tmpfs /workspace:rw,size=32m,mode=1777,nosuid,nodev,noexec \
  --workdir /workspace \
  --env HOME=/tmp \
  --env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  --mount "type=bind,src=${scratch}/envtest-runner,dst=/opt/envtest-runner,ro" \
  --mount "type=bind,src=${scratch}/assets/envtest,dst=/opt/envtest,ro" \
  --mount "type=bind,src=${CHART_ROOT}/charts,dst=/workspace/charts,ro" \
  --mount "type=bind,src=${CHART_ROOT}/tests/envtest,dst=/test-input,ro" \
  --mount "type=bind,src=${KNOWN_EMPTY},dst=/known-empty.json,ro" \
  --mount "type=bind,src=${KNOWN_UNVALIDATED},dst=/known-unvalidated.json,ro" \
  --mount "type=bind,src=${RENDER_DIR},dst=/render,ro" \
  --entrypoint /bin/sh "${GO_IMAGE}" -ec \
  'cp /opt/envtest-runner /tmp/envtest-runner && chmod 0755 /tmp/envtest-runner && exec /tmp/envtest-runner --chart-root /workspace --render-dir /render --assets-dir /opt/envtest --known-unvalidated /known-unvalidated.json --known-empty /known-empty.json'
