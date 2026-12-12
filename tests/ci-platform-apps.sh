#!/usr/bin/env bash
# Isolated render test for platform-apps only; no cluster and no other charts.
set -euo pipefail
cd "$(dirname "$0")/.."

chart="${1:-charts/compositions/platform-apps/0/1}"
preset="$chart/presets/minimal.yaml"
single="$chart/examples/single-cluster-argocd"
mixed="$chart/examples/mixed-argocd-flux"

for tool in helm python3; do
  command -v "$tool" >/dev/null 2>&1 || { echo "missing required tool: $tool" >&2; exit 1; }
done

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

helm lint "$chart" --strict --kube-version 1.35.0
[[ -z "$(helm template platform-apps "$chart")" ]]
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$single/applications.yaml" \
  > "$tmp/single.yaml"
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$single/applications.yaml" \
  > "$tmp/single-repeat.yaml"
cmp "$tmp/single.yaml" "$tmp/single-repeat.yaml"
helm template platform-apps "$chart" \
  -f "$preset" -f "$mixed/topology.yaml" -f "$mixed/applications.yaml" \
  > "$tmp/mixed.yaml"

# Add one Flux OCI application to prove that digest is rendered into the native
# OCIRepository pin and that HelmRelease.chartRef consumes that same source.
python3 - "$mixed/applications.yaml" "$tmp/oci-applications.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["applications"]["demo-flux"].append({
    "name": "oci-worker",
    "namespace": "workers",
    "release": "oci-worker",
    "source": {
        "type": "helm",
        "repositoryType": "oci",
        "url": "oci://registry.example.invalid/charts/oci-worker",
        "digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    },
    "values": {"replicas": 1},
})
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps "$chart" \
  -f "$preset" -f "$mixed/topology.yaml" -f "$tmp/oci-applications.yaml" \
  > "$tmp/oci.yaml"

# Exact source pin rules reject mutable Git refs, Helm ranges, and unsupported
# Argo OCI digest fields before resources can be emitted.
python3 - "$single/applications.yaml" "$tmp/bad-git.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["applications"]["demo-argo"][0]["source"]["revision"] = "main"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/bad-git.yaml" \
    > "$tmp/bad-git.out" 2> "$tmp/bad-git.err"; then
  echo "platform-apps accepted a mutable Git ref" >&2
  exit 1
fi

python3 - "$single/applications.yaml" "$tmp/helm-range.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["applications"]["demo-argo"][0]["source"]["version"] = "^1.2.3"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/helm-range.yaml" \
    > "$tmp/helm-range.out" 2> "$tmp/helm-range.err"; then
  echo "platform-apps accepted an HTTP Helm version range" >&2
  exit 1
fi

python3 - "$single/applications.yaml" "$tmp/credential-url.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["applications"]["demo-argo"][0]["source"]["url"] = "https://synthetic-token@example.invalid/charts"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/credential-url.yaml" \
    > "$tmp/credential-url.out" 2> "$tmp/credential-url.err"; then
  echo "platform-apps accepted a URL containing user credentials" >&2
  exit 1
fi
if grep -q 'synthetic-token' "$tmp/credential-url.err"; then
  echo "credential URL was echoed in a validation error" >&2
  exit 1
fi

python3 - "$single/topology.yaml" "$single/applications.yaml" "$tmp/argo-oci-topology.yaml" "$tmp/argo-oci-applications.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
topology = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
topology["clusters"][0]["delivery"]["controller"] = "argo"
pathlib.Path(sys.argv[3]).write_text(yaml.safe_dump(topology, sort_keys=False))
values = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
values["applications"]["demo-argo"].append({
    "name": "oci-app",
    "namespace": "demo",
    "release": "oci-app",
    "source": {
        "type": "helm",
        "repositoryType": "oci",
        "url": "oci://registry.example.invalid/charts/oci-app",
        "digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    },
    "values": {},
})
pathlib.Path(sys.argv[4]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$preset" -f "$tmp/argo-oci-topology.yaml" -f "$tmp/argo-oci-applications.yaml" \
    > "$tmp/argo-oci.out" 2> "$tmp/argo-oci.err"; then
  echo "platform-apps accepted an Argo OCI digest source" >&2
  exit 1
fi
grep -q 'supported only by Flux OCIRepository' "$tmp/argo-oci.err"

python3 - "$tmp/single.yaml" "$tmp/mixed.yaml" "$tmp/oci.yaml" <<'PYEOF'
import pathlib, sys, yaml
single = list(yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()))
mixed = list(yaml.safe_load_all(pathlib.Path(sys.argv[2]).read_text()))
oci = list(yaml.safe_load_all(pathlib.Path(sys.argv[3]).read_text()))


def by_kind(docs, kind):
    return [doc for doc in docs if doc and doc["kind"] == kind]


def by_name(docs, name):
    found = [doc for doc in docs if doc and doc["metadata"]["name"] == name]
    assert len(found) == 1, (name, [doc["metadata"]["name"] for doc in docs if doc])
    return found[0]

# The standalone single-cluster example renders three Argo Applications and no
# controller objects. Its source pins and workload values are direct resources.
assert {doc["metadata"]["name"] for doc in by_kind(single, "Application")} == {
    "demo-argo-demo-web", "demo-argo-gateway-crds", "demo-argo-otel-collector"
}
assert not any(doc["kind"] in ("GitRepository", "HelmRepository", "OCIRepository", "HelmRelease") for doc in single if doc)
for app in by_kind(single, "Application"):
    assert "syncPolicy" not in app["spec"]
    assert app["spec"]["destination"]["server"] == "https://argo.example.invalid"
gateway = by_name(single, "demo-argo-gateway-crds")
assert gateway["spec"]["source"]["targetRevision"] == "0123456789abcdef0123456789abcdef01234567"
assert gateway["spec"]["source"]["path"] == "charts/crds/gateway-crds/v1"
otel = by_name(single, "demo-argo-otel-collector")
assert otel["spec"]["source"]["targetRevision"] == "0.0.0-example"
assert yaml.safe_load(otel["spec"]["source"]["helm"]["values"])["mode"] == "daemonset"

# Mixed example routes Git/HTTP delivery to the native controller selected by
# the cluster topology. Git commits and HTTP chart versions remain exact.
apps = by_kind(mixed, "Application")
assert {doc["metadata"]["name"] for doc in apps} == {
    "demo-argo-git-api", "demo-argo-argo-web", "demo-argo-gateway-crds", "demo-argo-otel-collector"
}
assert not any(doc["metadata"]["name"].startswith("demo-flux-") for doc in apps)
git_api = by_name(mixed, "demo-argo-git-api")
assert git_api["spec"]["source"]["targetRevision"] == "89abcdef0123456789abcdef0123456789abcdef"
flux_git = by_name(mixed, "demo-flux-worker-source")
assert flux_git["kind"] == "GitRepository"
assert flux_git["spec"]["ref"]["commit"] == "fedcba9876543210fedcba9876543210fedcba98"
flux_web = by_name(mixed, "demo-flux-flux-web")
assert flux_web["kind"] == "HelmRelease"
assert flux_web["spec"]["chart"]["spec"]["version"] == "0.1.0"
assert flux_web["spec"]["chart"]["spec"]["sourceRef"]["kind"] == "HelmRepository"
flux_otel = by_name(mixed, "demo-flux-otel-collector")
assert flux_otel["spec"]["chart"]["spec"]["version"] == "0.0.0-example"
assert flux_otel["spec"]["values"]["mode"] == "daemonset"
flux_kustomization = by_name(mixed, "demo-flux-worker")
assert flux_kustomization["kind"] == "Kustomization"
assert flux_kustomization["spec"]["prune"] is False
assert not any(doc["kind"] == "Kustomization" and doc["spec"].get("prune") is True for doc in mixed if doc)

oci_source = by_name(oci, "demo-flux-oci-worker-source")
assert oci_source["kind"] == "OCIRepository"
assert oci_source["spec"]["ref"]["digest"] == "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
oci_release = by_name(oci, "demo-flux-oci-worker")
assert oci_release["kind"] == "HelmRelease"
assert oci_release["spec"]["chartRef"]["kind"] == "OCIRepository"
assert oci_release["spec"]["chartRef"]["name"] == oci_source["metadata"]["name"]
assert oci_release["spec"]["values"] == {"replicas": 1}

print("platform-apps Argo/Flux, exact-pin, and no-prune assertions passed")
PYEOF

echo "platform-apps chart smoke passed (passive defaults, standalone examples, Argo/Flux resources, exact pins, OCI digest source, invalid pin rejection)"
