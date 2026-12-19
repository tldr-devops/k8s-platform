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
python3 - "$single/clusters.yaml" "$tmp/no-tracking-branch.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["repository"]["branch"] = ""
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$single/organization.yaml" -f "$tmp/no-tracking-branch.yaml" -f "$single/bundles.yaml" \
    > "$tmp/no-tracking-branch.out" 2> "$tmp/no-tracking-branch.err"; then
  echo "Argo bundle did not require a tracking repository branch" >&2
  exit 1
fi
python3 - "$single/bundles.yaml" "$tmp/invalid-default-overlay.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["bundles"]["demo-argo"]["defaults"]["namespaceDefaults"]["observability"]["platform"]["scheduling"]["tolerations"] = {}
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template gitops-repo "$chart" \
    -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$tmp/invalid-default-overlay.yaml" \
    > "$tmp/invalid-default-overlay.out" 2> "$tmp/invalid-default-overlay.err"; then
  echo "gitops-repo accepted an invalid sparse global overlay" >&2
  exit 1
fi
python3 - "$tmp/no-tracking-branch.err" "$tmp/invalid-default-overlay.err" <<'PYEOF'
import pathlib, sys
branch_error = pathlib.Path(sys.argv[1]).read_text()
overlay_error = pathlib.Path(sys.argv[2]).read_text()
assert "repository.url and repository.branch" in branch_error, branch_error
assert "tolerations" in overlay_error, overlay_error
PYEOF
secure_private_overlays=(
  "$single/secure-baseline.yaml"
  "$single/secure-authentik-db-controllers.yaml"
  "$single/secure-postgresql.yaml"
  "$single/secure-access-identity.yaml"
  "$single/secure-authentik.yaml"
  "$single/secure-delivery-identity.yaml"
  "$single/secure-gateway-crds.yaml"
  "$single/secure-networking-private.yaml"
)
secure_private_args=()
for overlay in "${secure_private_overlays[@]}"; do
  secure_private_args+=( -f "$overlay" )
done
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$single/bundles.yaml" \
  -f "$single/secure-baseline.yaml" \
  > "$tmp/single-secure-baseline.yaml"
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" -f "$single/bundles.yaml" \
  "${secure_private_args[@]}" \
  > "$tmp/single-secure-private.yaml"

bash "$materialize" "$tmp/single-tree" < "$tmp/single.yaml"
bash "$materialize" "$tmp/mixed-tree" < "$tmp/mixed.yaml"
bash "$materialize" "$tmp/single-secure-baseline-tree" < "$tmp/single-secure-baseline.yaml"
bash "$materialize" "$tmp/single-secure-private-tree" < "$tmp/single-secure-private.yaml"
python3 - "$tmp/single-secure-baseline-tree/clusters/demo-argo/argo/apps/platform-apps.yaml" \
  "$tmp/platform-apps-secure-baseline-values.yaml" <<'PYEOF'
import pathlib, sys, yaml
application = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values = yaml.safe_load(application["spec"]["sources"][0]["helm"]["values"])
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps charts/compositions/platform-apps/0/1 \
  -f "$tmp/single-secure-baseline-tree/clusters/demo-argo/argo/apps/platform-apps-defaults.yaml" \
  -f "$tmp/platform-apps-secure-baseline-values.yaml" --kube-version 1.36.0 \
  > "$tmp/platform-apps-secure-baseline.yaml"
python3 - "$tmp/single-secure-private-tree/clusters/demo-argo/argo/apps/platform-apps.yaml" \
  "$tmp/platform-apps-secure-private-values.yaml" <<'PYEOF'
import pathlib, sys, yaml
application = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values = yaml.safe_load(application["spec"]["sources"][0]["helm"]["values"])
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps charts/compositions/platform-apps/0/1 \
  -f "$tmp/single-secure-private-tree/clusters/demo-argo/argo/apps/platform-apps-defaults.yaml" \
  -f "$tmp/platform-apps-secure-private-values.yaml" --kube-version 1.36.0 \
  > "$tmp/platform-apps-secure-private.yaml"
python3 - "$tmp/platform-apps-secure-private.yaml" "$tmp" <<'PYEOF'
import pathlib, sys, yaml
out = pathlib.Path(sys.argv[2])
defaults = yaml.safe_load(pathlib.Path("charts/compositions/platform-apps/0/1/values.yaml").read_text())["catalog"]
docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
applications = {doc["metadata"]["name"]: doc for doc in docs if doc["kind"] == "Application"}
for recipe in ("security", "tenants", "access", "delivery", "postgresql", "networking"):
    app_name = f"demo-argo-{defaults[recipe]['release']}"
    assert app_name in applications, (recipe, sorted(applications))
    (out / f"private-{recipe}-values.yaml").write_text(
        yaml.safe_dump(
            yaml.safe_load(applications[app_name]["spec"]["source"]["helm"]["values"]),
            sort_keys=False))
PYEOF
helm template secure-security charts/capabilities/security/v0 \
  -f "$tmp/private-security-values.yaml" --kube-version 1.36.0 \
  --api-versions admissionregistration.k8s.io/v1/MutatingAdmissionPolicy \
  --api-versions admissionregistration.k8s.io/v1/MutatingAdmissionPolicyBinding \
  --api-versions node.k8s.io/v1/RuntimeClass \
  > "$tmp/security-rendered.yaml"
helm template secure-tenants charts/capabilities/tenants/v0 \
  -f "$tmp/private-tenants-values.yaml" --kube-version 1.36.0 \
  > "$tmp/tenants-rendered.yaml"
helm template secure-postgresql charts/instances/postgresql/v18 \
  -f "$tmp/private-postgresql-values.yaml" --kube-version 1.36.0 \
  > "$tmp/postgresql-rendered.yaml"
helm template secure-access charts/capabilities/access/v0 \
  -f "$tmp/private-access-values.yaml" --kube-version 1.36.0 \
  > "$tmp/access-rendered.yaml"
helm template secure-delivery charts/capabilities/delivery/v3 \
  -f "$tmp/private-delivery-values.yaml" --kube-version 1.36.0 \
  > "$tmp/delivery-rendered.yaml"
helm template secure-networking-private charts/capabilities/networking/v0 \
  -f "$tmp/private-networking-values.yaml" --kube-version 1.36.0 \
  > "$tmp/networking-private-rendered.yaml"

# Without bundles, topology/bootstrap remain but no platform-apps link exists.
helm template gitops-repo "$chart" \
  -f "$single/organization.yaml" -f "$single/clusters.yaml" \
  > "$tmp/no-bundle.yaml"
bash "$materialize" "$tmp/no-bundle-tree" < "$tmp/no-bundle.yaml"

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
printf '%s\n' 'consumer-owned: keep' > "$tmp/existing/owned.yaml"
if bash "$materialize" "$tmp/existing" < "$tmp/single.yaml" 2> "$tmp/existing.err"; then
  echo "materializer accepted an existing output path" >&2
  exit 1
fi
grep -q 'refusing to materialize into existing path' "$tmp/existing.err"
[[ "$(<"$tmp/existing/owned.yaml")" == 'consumer-owned: keep' ]]
[[ "$(find "$tmp/existing" -type f | wc -l)" -eq 1 ]]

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
  if bash "$materialize" "$tmp/$name-out" < "$config" 2> "$tmp/$name.err"; then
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
repo = pathlib.Path.cwd()


def load(path):
    return yaml.safe_load(path.read_text())


def files(path):
    return {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}


def check_kustomization(directory):
    manifest = load(directory / "kustomization.yaml")
    expected = {p.name for p in directory.iterdir()
                if p.name not in ("kustomization.yaml", "platform-apps-defaults.yaml")}
    assert manifest["kind"] == "Kustomization"
    assert set(manifest["resources"]) == expected
    if "configMapGenerator" in manifest:
        assert manifest["namespace"] == "flux-system"
        assert manifest["configMapGenerator"] == [{
            "name": "pa-demo-flux-defaults", "files": ["values.yaml=platform-apps-defaults.yaml"]
        }]
        assert manifest["generatorOptions"]["disableNameSuffixHash"] is True
        assert manifest["generatorOptions"]["labels"]["reconcile.fluxcd.io/watch"] == "Enabled"
    elif (directory / "platform-apps-defaults.yaml").is_file():
        assert "configMapGenerator" not in manifest

single = root / "single-tree"
mixed = root / "mixed-tree"
single_secure_baseline = root / "single-secure-baseline-tree"
single_secure_private = root / "single-secure-private-tree"
assert files(single) == {
    "org/example-org/teams.yaml",
    "controllers/argocd/README.md",
    "clusters/demo-argo/cluster.yaml",
    "clusters/demo-argo/argo/apps/kustomization.yaml",
    "clusters/demo-argo/argo/apps/platform-apps.yaml",
    "clusters/demo-argo/argo/apps/platform-apps-defaults.yaml",
    "bootstrap/argocd/demo-argo-root-application.yaml",
}
assert files(single_secure_baseline) == files(single)
assert files(single_secure_private) == files(single)
assert "not install" in (single / "controllers/argocd/README.md").read_text()
cluster = load(single / "clusters/demo-argo/cluster.yaml")
assert cluster["delivery"]["controller"] == "argo"
app = load(single / "clusters/demo-argo/argo/apps/platform-apps.yaml")
assert app["kind"] == "Application"
app_sources = app["spec"]["sources"]
chart_source, defaults_source = app_sources
assert chart_source["targetRevision"] == "89abcdef0123456789abcdef0123456789abcdef"
assert chart_source["path"] == "charts/compositions/platform-apps/0/1"
assert chart_source["helm"]["valueFiles"] == [
    "$clusterDefaults/clusters/demo-argo/argo/apps/platform-apps-defaults.yaml"
]
assert defaults_source == {
    "repoURL": "https://git.example.invalid/example-org/gitops-repo",
    "targetRevision": "main", "ref": "clusterDefaults"
}
assert app["spec"]["destination"]["namespace"] == "platform-system"
app_values = yaml.safe_load(chart_source["helm"]["values"])
assert app_values["enabled"] is True
assert app_values["preset"] == "minimal"
assert app_values["clusters"][0]["name"] == "demo-argo"
assert app_values["catalog"]["gatewayCrdsGit"]["source"]["revision"] == "0123456789abcdef0123456789abcdef01234567"
assert app_values["catalog"]["otelCollectorHelmDaemonSet"]["source"]["version"] == "0.0.0-example"
assert "global" not in app_values and "namespaceDefaults" not in app_values and "unitDefaults" not in app_values
cluster_defaults = load(single / "clusters/demo-argo/argo/apps/platform-apps-defaults.yaml")
assert cluster_defaults["global"]["clusterName"] == "demo-argo"
assert cluster_defaults["global"]["environment"] == "staging"
assert cluster_defaults["namespaceDefaults"]["observability"]["platform"]["scheduling"]["nodeSelector"] == {"workload": "telemetry"}
assert cluster_defaults["unitDefaults"] == {}

secure_baseline_bundle = load(single_secure_baseline / "clusters/demo-argo/argo/apps/platform-apps.yaml")
assert secure_baseline_bundle["metadata"]["namespace"] == "argocd"
assert secure_baseline_bundle["spec"]["destination"]["namespace"] == "argocd"
assert secure_baseline_bundle["spec"]["sources"][0]["targetRevision"] == "89abcdef0123456789abcdef0123456789abcdef"
secure_bundle_values = yaml.safe_load(secure_baseline_bundle["spec"]["sources"][0]["helm"]["values"])
assert secure_bundle_values["preset"] == "secure-baseline"
assert secure_bundle_values["catalog"].get("argoCd", {}).get("enabled", False) is False
secure_preset = load(repo / "charts/compositions/platform-apps/0/1/presets/secure-baseline.yaml")
for recipe in ("security", "tenants"):
    assert secure_bundle_values["catalog"][recipe] == secure_preset["catalog"][recipe]
assert "argocd" not in secure_bundle_values["catalog"]["tenants"]["values"]["foundation"]["infrastructure"]
assert not any("flux" in path for path in files(single_secure_baseline))
assert not any("flux" in path for path in files(single_secure_private))

bootstrap_namespace = load(repo / "charts/generators/gitops-repo/v0/examples/single-cluster-argocd/bootstrap/argocd-namespace.yaml")
assert bootstrap_namespace["kind"] == "Namespace"
assert bootstrap_namespace["metadata"]["name"] == "argocd"
assert bootstrap_namespace["metadata"]["labels"]["platform.example.org/security-profile"] == "infrastructure"
assert not any(path.endswith("bootstrap/argocd-namespace.yaml") for path in files(single_secure_baseline))
assert not any(d["kind"] == "Namespace" and d["metadata"]["name"] == "argocd"
               for d in yaml.safe_load_all((root / "tenants-rendered.yaml").read_text()) if d)

native_bootstrap = load(repo / "charts/compositions/platform-apps/0/1/examples/argo-native-bootstrap-values.yaml")
platform_defaults = load(repo / "charts/compositions/platform-apps/0/1/values.yaml")
argo_recipe = platform_defaults["catalog"]["argoCd"]
assert argo_recipe["source"]["chart"] == "argo-cd"
assert argo_recipe["source"]["version"] == "10.18.2"
assert argo_recipe["source"]["url"] == "https://argoproj.github.io/argo-helm"
expected_native_values = yaml.safe_load(yaml.safe_dump(argo_recipe["values"]))
expected_native_values.setdefault("configs", {}).setdefault("params", {})["server.insecure"] = "true"
assert native_bootstrap == expected_native_values

def apps(path):
    docs = [d for d in yaml.safe_load_all(path.read_text()) if d]
    assert not any(d["kind"] in ("HelmRelease", "GitRepository", "HelmRepository", "OCIRepository")
                   for d in docs)
    return {d["metadata"]["name"]: d for d in docs if d["kind"] == "Application"}

baseline_apps = apps(root / "platform-apps-secure-baseline.yaml")
assert set(baseline_apps) == {"demo-argo-security", "demo-argo-tenants"}
assert not any(app["spec"]["source"].get("chart") == "argo-cd" for app in baseline_apps.values())
assert all(app["metadata"]["namespace"] == "argocd" for app in baseline_apps.values())
assert all(app["spec"]["destination"]["namespace"] == "argocd" for app in baseline_apps.values())

private_apps = apps(root / "platform-apps-secure-private.yaml")
expected_suffixes = {
    "security", "tenants", "cnpg", "barman-cloud", "authentik-database",
    "access", "authentik", "delivery", "gateway-crds", "networking",
}
assert {name.removeprefix("demo-argo-") for name in private_apps} == expected_suffixes
assert all(app["metadata"]["namespace"] == "argocd" for app in private_apps.values())
assert all(app["spec"]["destination"]["namespace"] == "argocd" for app in private_apps.values()
           if app["metadata"]["name"].endswith(("-security", "-tenants")))
assert not any(app["spec"]["source"].get("chart") == "argo-cd" for app in private_apps.values())
assert not any("flux" in app["metadata"]["name"] for app in private_apps.values())
assert not any("otel" in name or "trivy" in name for name in private_apps)

def app_values(resources, suffix):
    return yaml.safe_load(resources[f"demo-argo-{suffix}"]["spec"]["source"]["helm"]["values"])

db_values = app_values(private_apps, "authentik-database")
db_instance = db_values["services"]["postgresql"]["authentik-db"]
assert db_instance["backup"]["enabled"] is True
assert db_instance["backup"]["existingObjectStore"] == "authentik-backups"
assert "password" not in yaml.safe_dump(db_values).lower()
access_values = app_values(private_apps, "access")
assert access_values["identity"]["enabled"] is True
assert access_values["networkPolicy"]["database"]["clusterName"] == "authentik-db"
delivery_values = app_values(private_apps, "delivery")
assert delivery_values["identity"]["enabled"] is True
assert delivery_values["networkPolicy"]["gitHosts"] == ["git.example.invalid"]
auth_values = app_values(private_apps, "authentik")
assert auth_values["authentik"]["existingSecret"]["secretName"] == "authentik-config"
assert auth_values["postgresql"]["enabled"] is False
network_values = app_values(private_apps, "networking")
assert network_values["routing"]["publicEnabled"] is True
assert network_values["routing"]["identityRoutes"] == {"authentik": "private", "argocd": "private"}
assert network_values["global"]["platform"]["network"]["gateways"]["private"]["enabled"] is True
assert network_values["global"]["platform"]["network"]["gateways"]["private"]["loadBalancerClass"] == ""
assert network_values["global"]["platform"]["network"]["gateways"]["private"]["sourceRanges"] == ["192.0.2.0/24"]
assert network_values["global"]["platform"]["network"]["gateways"]["public"]["enabled"] is True
assert network_values["global"]["platform"]["network"]["gateways"]["public"]["sourceRanges"] == ["192.0.2.0/24"]
assert network_values["global"]["platform"]["dns"]["public"]["enabled"] is False
assert "tailscaleOperator" not in secure_bundle_values["catalog"]
assert app_values(private_apps, "tenants")["foundation"]["infrastructure"]["access"]["gatewayPublic"] is False

authentik_preset = load(repo / "charts/compositions/platform-apps/0/1/presets/minimal-authentik.yaml")
authentik_overlay = load(repo / "charts/generators/gitops-repo/v0/examples/single-cluster-argocd/secure-authentik.yaml")
assert authentik_overlay["bundles"]["demo-argo"]["values"]["catalog"]["authentik"] == authentik_preset["catalog"]["authentik"]
db_preset = load(repo / "charts/compositions/platform-apps/0/1/presets/minimal-authentik-database-controllers.yaml")
db_overlay = load(repo / "charts/generators/gitops-repo/v0/examples/single-cluster-argocd/secure-authentik-db-controllers.yaml")
assert db_overlay["bundles"]["demo-argo"]["values"]["catalog"] == db_preset["catalog"]

private_routes = [d for d in yaml.safe_load_all((root / "networking-private-rendered.yaml").read_text())
                  if d and d["kind"] == "HTTPRoute"]
assert {d["metadata"]["name"] for d in private_routes} == {"authentik", "argocd"}
assert all(d["metadata"]["labels"]["platform.example.org/exposure"] == "private" for d in private_routes)
assert all(d["spec"]["parentRefs"][0]["name"] == "private" for d in private_routes)
network_docs = [d for d in yaml.safe_load_all((root / "networking-private-rendered.yaml").read_text()) if d]
assert {d["metadata"]["name"] for d in network_docs if d["kind"] == "Gateway"} == {"private", "public"}
assert not any("tailscale.com/hostname" in d.get("metadata", {}).get("annotations", {})
                for d in network_docs if d["kind"] == "Gateway")
class_configs = {d["metadata"]["name"]: d for d in network_docs if d["kind"] == "CiliumGatewayClassConfig"}
assert class_configs["platform-private"]["spec"]["service"].get("loadBalancerClass", "") == ""
assert class_configs["platform-private"]["spec"]["service"]["loadBalancerSourceRanges"] == ["192.0.2.0/24"]
assert class_configs["platform-public"]["spec"]["service"]["loadBalancerSourceRanges"] == ["192.0.2.0/24"]

security_docs = [d for d in yaml.safe_load_all((root / "security-rendered.yaml").read_text()) if d]
assert any(d["kind"] == "MutatingAdmissionPolicy" for d in security_docs)
assert any(d["kind"] == "RuntimeClass" and d["metadata"]["name"] == "runsc" for d in security_docs)
sandbox_admission = next(d for d in security_docs
                         if d["kind"] == "ValidatingAdmissionPolicy"
                         and d["metadata"]["name"].endswith("-sandbox-runtime"))
assert sandbox_admission["spec"]["matchConstraints"]["namespaceSelector"]["matchLabels"] == {
    "platform.example.org/sandbox-runtime": "gvisor",
}
tenant_docs = [d for d in yaml.safe_load_all((root / "tenants-rendered.yaml").read_text()) if d]
sandbox_ns = next(d for d in tenant_docs
                  if d["kind"] == "Namespace" and d["metadata"]["name"] == "example-sandbox")
assert sandbox_ns["metadata"]["labels"]["platform.example.org/sandbox-runtime"] == "gvisor"
assert not any(d["kind"] == "Namespace" and d["metadata"]["name"] == "argocd" for d in tenant_docs)
access_ns = next(d for d in tenant_docs
                 if d["kind"] == "Namespace" and d["metadata"]["name"] == "access")
assert access_ns["metadata"]["labels"]["platform.example.org/gateway-public"] == "false"

postgres_docs = [d for d in yaml.safe_load_all((root / "postgresql-rendered.yaml").read_text()) if d]
db_cluster = next(d for d in postgres_docs if d["kind"] == "Cluster")
assert db_cluster["spec"]["bootstrap"]["initdb"]["database"] == "authentik"
assert db_cluster["spec"]["plugins"][0]["name"] == "barman-cloud.cloudnative-pg.io"
assert any(d["kind"] == "ScheduledBackup" for d in postgres_docs)
access_docs = [d for d in yaml.safe_load_all((root / "access-rendered.yaml").read_text()) if d]
assert any(d["kind"] == "ConfigMap" and d["metadata"]["name"] == "platform-authentik-applications"
           for d in access_docs)
delivery_docs = [d for d in yaml.safe_load_all((root / "delivery-rendered.yaml").read_text()) if d]
assert any(d["kind"] == "CiliumNetworkPolicy" for d in delivery_docs)
assert not any(d["kind"] in ("Deployment", "StatefulSet", "Secret") for d in access_docs)

root_app = load(single / "bootstrap/argocd/demo-argo-root-application.yaml")
assert root_app["spec"]["source"]["targetRevision"] == "main"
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
    "clusters/demo-argo/argo/apps/platform-apps-defaults.yaml",
    "clusters/demo-flux/cluster.yaml",
    "clusters/demo-flux/flux/apps/kustomization.yaml",
    "clusters/demo-flux/flux/apps/pa-demo-flux-ocirepository.yaml",
    "clusters/demo-flux/flux/apps/pa-demo-flux-helmrelease.yaml",
    "clusters/demo-flux/flux/apps/platform-apps-defaults.yaml",
    "bootstrap/argocd/demo-argo-root-application.yaml",
}
check_kustomization(mixed / "clusters/demo-argo/argo/apps")
check_kustomization(mixed / "clusters/demo-flux/flux/apps")
flux_defaults = load(mixed / "clusters/demo-flux/flux/apps/platform-apps-defaults.yaml")
assert flux_defaults["global"]["clusterName"] == "demo-flux"
assert flux_defaults["namespaceDefaults"] == {}
assert flux_defaults["unitDefaults"] == {}
oci = load(mixed / "clusters/demo-flux/flux/apps/pa-demo-flux-ocirepository.yaml")
assert oci["kind"] == "OCIRepository"
assert oci["spec"]["ref"]["digest"] == "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
release = load(mixed / "clusters/demo-flux/flux/apps/pa-demo-flux-helmrelease.yaml")
assert release["spec"]["chartRef"]["kind"] == "OCIRepository"
assert release["spec"]["chartRef"]["name"] == oci["metadata"]["name"]
assert release["spec"]["valuesFrom"] == [{
    "kind": "ConfigMap", "name": "pa-demo-flux-defaults", "valuesKey": "values.yaml"
}]
assert release["metadata"]["namespace"] == "flux-system"
assert release["spec"]["targetNamespace"] == "platform-system"
assert "install" not in release["spec"]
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

echo "gitops-repo generator smoke passed (native Argo bootstrap, staged Authentik/PostgreSQL, both gateways, private built-in routes and no VPN; exact pins and offline chart renders)"
