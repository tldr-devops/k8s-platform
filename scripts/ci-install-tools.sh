#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../ci/versions.conf
source "$root/ci/versions.conf"
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || {
  echo 'This CI installer supports Linux amd64. Install tools natively elsewhere.' >&2
  exit 1
}
tools_dir="${PLATFORM_TOOLS_DIR:-$root/.tools/bin}"
mkdir -p "$tools_dir"
tools_dir="$(cd "$tools_dir" && pwd)"
download_dir="$(mktemp -d)"
trap 'rm -rf "$download_dir"' EXIT
fetch() { curl --fail --silent --show-error --location --retry 3 --max-time 180 "$1" -o "$2"; }
[[ $# -gt 0 ]] || set -- helm kind kubectl
for tool in "$@"; do
  case "$tool" in
    helm)
      archive="helm-${HELM_VERSION}-linux-amd64.tar.gz"
      fetch "https://get.helm.sh/$archive" "$download_dir/$archive"
      fetch "https://get.helm.sh/$archive.sha256sum" "$download_dir/helm.sha256"
      (cd "$download_dir" && sha256sum --check helm.sha256)
      tar -xzf "$download_dir/$archive" -C "$download_dir" linux-amd64/helm
      install -m 0755 "$download_dir/linux-amd64/helm" "$tools_dir/helm"
      ;;
    kind)
      base="https://github.com/kubernetes-sigs/kind/releases/download/$KIND_VERSION"
      fetch "$base/kind-linux-amd64" "$download_dir/kind-linux-amd64"
      fetch "$base/kind-linux-amd64.sha256sum" "$download_dir/kind.sha256"
      (cd "$download_dir" && sha256sum --check kind.sha256)
      install -m 0755 "$download_dir/kind-linux-amd64" "$tools_dir/kind"
      ;;
    kubectl)
      base="https://dl.k8s.io/release/$KUBECTL_VERSION/bin/linux/amd64"
      fetch "$base/kubectl" "$download_dir/kubectl"
      fetch "$base/kubectl.sha256" "$download_dir/kubectl.sha256"
      (cd "$download_dir" && printf '%s  kubectl\n' "$(cat kubectl.sha256)" | sha256sum --check)
      install -m 0755 "$download_dir/kubectl" "$tools_dir/kubectl"
      ;;
    coredns)
      version="${COREDNS_VERSION#v}"
      archive="coredns_${version}_linux_amd64.tgz"
      base="https://github.com/coredns/coredns/releases/download/$COREDNS_VERSION"
      fetch "$base/$archive" "$download_dir/$archive"
      fetch "$base/$archive.sha256" "$download_dir/coredns.sha256"
      (cd "$download_dir" && printf '%s  %s\n' "$(awk '{print $1}' coredns.sha256)" "$archive" | sha256sum --check)
      tar -xzf "$download_dir/$archive" -C "$download_dir" coredns
      install -m 0755 "$download_dir/coredns" "$tools_dir/coredns"
      ;;
    *) echo "Unknown tool: $tool" >&2; exit 1 ;;
  esac
done
if [[ -n "${GITHUB_PATH:-}" ]]; then
  printf '%s\n' "$tools_dir" >> "$GITHUB_PATH"
fi
printf 'Tools installed at %s\n' "$tools_dir"
