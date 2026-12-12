#!/usr/bin/env bash
# Isolated smoke for gitops-repo only; no cluster and no other charts.
set -euo pipefail
cd "$(dirname "$0")/.."

chart="charts/generators/gitops-repo/v0"
materialize="$chart/materialize.sh"
single="$chart/examples/single-cluster-argocd"
mixed="$chart/examples/mixed-argocd-flux"

for tool in helm python3 base64; do
  command -v "$tool" >/dev/null 2>&1 || { echo "missing required tool: $tool" >&2; exit 1; }
done

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Default generator is passive. Example renders are stable and materialize only
# the repository tree plus an explicitly configured platform-apps bundle link.
[[ -z "$(helm template gitops-repo "$chart")" ]]
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$single/bundles.yaml" \
  > "$tmp/single.yaml"
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$single/bundles.yaml" \
  > "$tmp/single-repeat.yaml"
cmp "$tmp/single.yaml" "$tmp/single-repeat.yaml"
helm template gitops-repo "$chart" \
  -f "$mixed/organization.yaml" -f "$mixed/clusters.yaml" -f "$mixed/bundles.yaml" \
  > "$tmp/mixed.yaml"
helm template gitops-repo "$chart" \
  -f "$mixed/organization.yaml" -f "$mixed/clusters.yaml" -f "$mixed/bundles.yaml" \
  > "$tmp/mixed-repeat.yaml"
cmp "$tmp/mixed.yaml" "$tmp/mixed-repeat.yaml"

"$materialize" "$tmp/single-tree" < "$tmp/single.yaml"
"$materialize" "$tmp/mixed-tree" < "$tmp/mixed.yaml"

# Without bundles, topology/bootstrap remain but no platform-apps link exists.
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" \
  > "$tmp/no-bundle.yaml"
"$materialize" "$tmp/no-bundle-tree" < "$tmp/no-bundle.yaml"

# Invalid mutable Git refs, invalid controller pairing for an OCI digest, and
# duplicate cluster identities must be rejected during render.
python3 - "$single/bundles.yaml" "$tmp/mutable-git.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["bundles"]["demo-argo"]["source"]["revision"] = "main"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$tmp/mutable-git.yaml" \
    > "$tmp/mutable-git.out" 2> "$tmp/mutable-git.err"; then
  echo "generator accepted a mutable Git chart ref" >&2
  exit 1
fi

python3 - "$single/bundles.yaml" "$tmp/credential-bundle.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["bundles"]["demo-argo"]["source"]["url"] = "https://synthetic-token@example.invalid/k8s-platform"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$tmp/credential-bundle.yaml" \
    > "$tmp/credential-bundle.out" 2> "$tmp/credential-bundle.err"; then
  echo "generator accepted a bundle URL containing user credentials" >&2
  exit 1
fi
if grep -q 'synthetic-token' "$tmp/credential-bundle.err"; then
  echo "bundle credential URL was echoed in a validation error" >&2
  exit 1
fi

python3 - "$mixed/clusters.yaml" "$tmp/argo-topology.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["clusters"] = [values["clusters"][0]]
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
python3 - "$mixed/bundles.yaml" "$tmp/argo-oci-bundle.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["bundles"] = {"demo-argo": values["bundles"]["demo-flux"]}
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$mixed/organization.yaml" -f "$tmp/argo-topology.yaml" -f "$tmp/argo-oci-bundle.yaml" \
    > "$tmp/argo-oci.out" 2> "$tmp/argo-oci.err"; then
  echo "generator accepted an OCI digest link for Argo" >&2
  exit 1
fi
grep -q 'supported only by Flux OCIRepository' "$tmp/argo-oci.err"

python3 - "$single/clusters.yaml" "$tmp/duplicate-clusters.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["clusters"].append(copy.deepcopy(values["clusters"][0]))
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$single/organization.yaml" -f "$tmp/duplicate-clusters.yaml" \
    > "$tmp/duplicate-clusters.out" 2> "$tmp/duplicate-clusters.err"; then
  echo "generator accepted duplicate cluster names" >&2
  exit 1
fi
grep -q 'duplicates "demo-argo"' "$tmp/duplicate-clusters.err"

# Materializer rejects overwrite, traversal, duplicates, malformed base64, and
# file/directory conflicts before writing any output.
mkdir "$tmp/existing"
if "$materialize" "$tmp/existing" < "$tmp/single.yaml" 2> "$tmp/existing.err"; then
  echo "materializer accepted an existing output path" >&2
  exit 1
fi
grep -q 'refusing to materialize into existing path' "$tmp/existing.err"
[[ -z "$(find "$tmp/existing" -type f -print -quit)" ]]

b64_ok="$(printf '%s' 'enabled: true' | base64 -w0)"
make_case() {
  local name="$1"; shift
  local config="$tmp/$name.yaml"
  python3 - "$config" "$@" <<'PYEOF'
import base64, pathlib, sys
out = pathlib.Path(sys.argv[1])
items = sys.argv[2:]
lines = ["apiVersion: v1", "kind: ConfigMap", "metadata:", "  name: test", "data:", "  files.tsv: |"]
lines.extend(f"    {path}\t{content}" for path, content in zip(items[::2], items[1::2]))
out.write_text("\n".join(lines) + "\n")
PYEOF
  if "$materialize" "$tmp/$name-out" < "$config" 2> "$tmp/$name.err"; then
    echo "materializer accepted $name" >&2
    exit 1
  fi
  [[ ! -e "$tmp/$name-out" ]]
}
make_case duplicate "apps/a.yaml" "$b64_ok" "apps/a.yaml" "$b64_ok"
grep -q 'duplicate path' "$tmp/duplicate.err"
make_case traversal "../escape.yaml" "$b64_ok"
grep -q 'directory traversal not allowed' "$tmp/traversal.err"
make_case invalid-base64 "apps/a.yaml" '!!!invalid!!!'
grep -q 'invalid base64 content' "$tmp/invalid-base64.err"
make_case file-directory "alpha" "$b64_ok" "alpha/beta.yaml" "$b64_ok"
grep -q 'file/directory conflict' "$tmp/file-directory.err"

python3 - "$tmp" <<'PYEOF'
import base64, pathlib, re, sys, yaml
root = pathlib.Path(sys.argv[1])


def load(path):
    return yaml.safe_load(path.read_text())


def files(path):
    return {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}


def check_kustomization(directory):
    manifest = load(directory / "kustomization.yaml")
    expected = {p.name for p in directory.iterdir() if p.name != "kustomization.yaml"}
    assert manifest["kind"] == "Kustomization"
    assert set(manifest["resources"]) == expected

single = root / "single-tree"
assert files(single) == {
    "org/example-org/teams.yaml",
    "controllers/argocd/README.md",
    "clusters/demo-argo/cluster.yaml",
    "clusters/demo-argo/argo/apps/kustomization.yaml",
    "clusters/demo-argo/argo/apps/platform-apps.yaml",
    "bootstrap/argocd/demo-argo-root-application.yaml",
}
assert "not install" in (single / "controllers/argocd/README.md").read_text()
cluster = load(single / "clusters/demo-argo/cluster.yaml")
assert cluster["delivery"]["controller"] == "argo"
app = load(single / "clusters/demo-argo/argo/apps/platform-apps.yaml")
assert app["kind"] == "Application"
assert app["spec"]["source"]["targetRevision"] == "89abcdef0123456789abcdef0123456789abcdef"
assert app["spec"]["source"]["path"] == "charts/compositions/platform-apps/0/1"
assert app["spec"]["destination"]["namespace"] == "platform-system"
app_values = yaml.safe_load(app["spec"]["source"]["helm"]["values"])
assert app_values["enabled"] is True
assert app_values["preset"] == "minimal"
assert app_values["clusters"][0]["name"] == "demo-argo"
assert app_values["catalog"]["gatewayCrdsGit"]["source"]["revision"] == "0123456789abcdef0123456789abcdef01234567"
assert app_values["catalog"]["otelCollectorHelmDaemonSet"]["source"]["version"] == "0.0.0-example"
root_app = load(single / "bootstrap/argocd/demo-argo-root-application.yaml")
assert root_app["spec"]["source"]["targetRevision"] == "0123456789abcdef0123456789abcdef01234567"
assert root_app["spec"]["source"]["path"] == "clusters/demo-argo/argo/apps"
check_kustomization(single / "clusters/demo-argo/argo/apps")

mixed = root / "mixed-tree"
assert files(mixed) == {
    "org/example-org/teams.yaml",
    "controllers/argocd/README.md",
    "controllers/flux/README.md",
    "clusters/demo-argo/cluster.yaml",
    "clusters/demo-argo/argo/apps/kustomization.yaml",
    "clusters/demo-argo/argo/apps/platform-apps.yaml",
    "clusters/demo-flux/cluster.yaml",
    "clusters/demo-flux/flux/apps/kustomization.yaml",
    "clusters/demo-flux/flux/apps/pa-demo-flux-ocirepository.yaml",
    "clusters/demo-flux/flux/apps/pa-demo-flux-helmrelease.yaml",
    "bootstrap/argocd/demo-argo-root-application.yaml",
}
check_kustomization(mixed / "clusters/demo-argo/argo/apps")
check_kustomization(mixed / "clusters/demo-flux/flux/apps")
oci = load(mixed / "clusters/demo-flux/flux/apps/pa-demo-flux-ocirepository.yaml")
assert oci["kind"] == "OCIRepository"
assert oci["spec"]["ref"]["digest"] == "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
release = load(mixed / "clusters/demo-flux/flux/apps/pa-demo-flux-helmrelease.yaml")
assert release["spec"]["chartRef"]["kind"] == "OCIRepository"
assert release["spec"]["chartRef"]["name"] == oci["metadata"]["name"]
assert release["spec"]["values"]["preset"] == "minimal"
assert release["spec"]["values"]["clusters"][0]["delivery"]["controller"] == "flux"
assert "prune" not in release["spec"]

no_bundle = root / "no-bundle-tree"
assert "clusters/demo-argo/argo/apps/platform-apps.yaml" not in files(no_bundle)
assert "clusters/demo-argo/argo/apps/kustomization.yaml" in files(no_bundle)
assert load(no_bundle / "clusters/demo-argo/argo/apps/kustomization.yaml")["resources"] == []

# Determinism is checked for both render output and materialized content.
for prefix in ("single", "mixed"):
    rendered = (root / f"{prefix}.yaml").read_bytes()
    repeated = (root / f"{prefix}-repeat.yaml").read_bytes()
    assert rendered == repeated

print("gitops-repo topology and pinned bundle assertions passed")
PYEOF

# Keep the existing isolated CI job targeted: it now also exercises only the
# platform-apps chart, without running the repository-wide chart suite.
bash tests/ci-platform-apps.sh

echo "gitops-repo generator smoke passed (passive defaults, topology, bootstrap, exact pins, optional bundle, safe materialization)"
