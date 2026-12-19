#!/usr/bin/env bash
# Isolated render test for platform-apps only; no cluster and no other charts.
set -euo pipefail
cd "$(dirname "$0")/.."

chart="${1:-charts/compositions/platform-apps/0/1}"
preset="$chart/presets/minimal.yaml"
secure_preset="$chart/presets/secure-baseline.yaml"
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
helm template platform-apps "$chart" \
  -f "$secure_preset" -f "$single/topology.yaml" \
  > "$tmp/secure-baseline-argo.yaml"
python3 - "$tmp/secure-baseline-argo.yaml" <<'PYEOF'
import pathlib, sys, yaml

def load(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]

argo = load(sys.argv[1])
argo_apps = [doc for doc in argo if doc["kind"] == "Application"]
assert {doc["metadata"]["name"] for doc in argo_apps} == {"demo-argo-security", "demo-argo-tenants"}
assert all(doc["spec"]["destination"]["namespace"] == "argocd" for doc in argo_apps)
assert {doc["spec"]["source"]["path"] for doc in argo_apps} == {
    "charts/capabilities/security/v0",
    "charts/capabilities/tenants/v0",
}
assert all(doc["spec"]["source"]["targetRevision"] == "89abcdef0123456789abcdef0123456789abcdef"
           for doc in argo_apps)
assert not any(doc.get("spec", {}).get("source", {}).get("chart") == "argo-cd" for doc in argo_apps)
assert not any("otel" in doc["metadata"]["name"] or "trivy" in doc["metadata"]["name"]
               or "authentik" in doc["metadata"]["name"] for doc in argo)
PYEOF
python3 - "$chart/values.yaml" "$chart/examples/argo-native-bootstrap-values.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
chart = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
bootstrap = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
recipe = chart["catalog"]["argoCd"]
expected = copy.deepcopy(recipe["values"])
expected.setdefault("configs", {}).setdefault("params", {})["server.insecure"] = "true"
assert recipe["enabled"] is False
assert recipe["source"]["chart"] == "argo-cd"
assert recipe["source"]["version"] == "10.18.2"
assert recipe["source"]["url"] == "https://argoproj.github.io/argo-helm"
assert bootstrap == expected
PYEOF
python3 - "$chart/presets/secure-baseline.yaml" "$single/topology.yaml" "$tmp/secure-invalid.yaml" <<'PYEOF'
import pathlib, subprocess, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["catalog"]["security"]["source"]["revision"] = ""
pathlib.Path(sys.argv[3]).write_text(yaml.safe_dump(values, sort_keys=False))
result = subprocess.run(
    ["helm", "template", "platform-apps", str(pathlib.Path(sys.argv[1]).parents[1]),
     "-f", sys.argv[2], "-f", sys.argv[3]],
    text=True, capture_output=True,
)
assert result.returncode != 0
assert "catalog.security requires source.url, source.path, and a 40- or 64-character lowercase source.revision commit SHA" in result.stderr
PYEOF
echo "secure-baseline Argo-owned guardrail apps/no-Argo-CD-recipe/no-monitoring/no-scanner assertions passed"

# Ownership conflicts are rejected before either controller renderer emits
# resources. Existing single/mixed render cases above remain positive controls.
python3 - "$single/applications.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, sys, yaml
source = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
tmp = pathlib.Path(sys.argv[2])

duplicate_name = copy.deepcopy(source)
duplicate = copy.deepcopy(duplicate_name["applications"]["demo-argo"][0])
duplicate["namespace"] = "different-namespace"
duplicate_name["applications"]["demo-argo"].append(duplicate)
(tmp / "duplicate-app-name.yaml").write_text(yaml.safe_dump(duplicate_name, sort_keys=False))

duplicate_release = copy.deepcopy(source)
duplicate = copy.deepcopy(duplicate_release["applications"]["demo-argo"][0])
duplicate["name"] = "different-app-name"
duplicate_release["applications"]["demo-argo"].append(duplicate)
(tmp / "duplicate-release.yaml").write_text(yaml.safe_dump(duplicate_release, sort_keys=False))
PYEOF
for case in duplicate-app-name duplicate-release; do
  if helm template platform-apps "$chart" \
      -f "$preset" -f "$single/topology.yaml" -f "$tmp/$case.yaml" \
      > "$tmp/$case.out" 2> "$tmp/$case.err"; then
    echo "platform-apps accepted an ownership conflict: $case" >&2
    exit 1
  fi
done
grep -q 'application name duplicates' "$tmp/duplicate-app-name.err"
grep -q 'duplicates generated release resource name' "$tmp/duplicate-release.err"

# One resolver must produce identical Argo and Flux child values. Missing layers
# inherit; an empty scheduling map/list at unit or application priority clears.
python3 - "$tmp/layers.yaml" <<'PYEOF'
import pathlib, sys, yaml

sha = "0123456789abcdef0123456789abcdef01234567"
apps = []
for name, adapter, path, values in (
    ("telemetry-inherit", "telemetry-agent", "charts/agents/telemetry-agent/v0",
     {"agent": {"enabled": True}, "cluster": {"enabled": True, "resources": {"requests": {"cpu": "250m"}}},
      "exporter": {"endpoint": "clickstack.observability.svc.example.invalid:4317",
                   "authSecretRef": {"name": "telemetry-auth", "key": "api-key"}}}),
    ("telemetry-legacy", "telemetry-agent", "charts/agents/telemetry-agent/v0",
     {"nodeSelector": {"legacy-only": "yes"}}),
    ("telemetry-unit", "telemetry-agent-standalone", "charts/agents/telemetry-agent-standalone/v0",
     {"features": {"agent": {"enabled": True}, "gateway": {"enabled": True}}}),
    ("telemetry-standalone", "telemetry-agent-standalone", "charts/agents/telemetry-agent-standalone/v0",
     {"features": {"agent": {"enabled": True}, "gateway": {"enabled": True}},
       "global": {"environment": "app-environment"}, "gateway": {"nodeSelector": {}, "resources": {"requests": {"cpu": "300m"}}}}),
    ("applications-adapter", "applications", "charts/capabilities/applications/v0",
     {"deployments": {"worker": {"spec": {"template": {"spec": {"containers": [{"name": "worker", "image": "example.invalid/worker:1"}]}}}}}}),
):
    app = {
        "name": name,
        "namespace": "observability",
        "release": name,
        "platformDefaults": adapter,
        "source": {"type": "git-helm", "url": "https://git.example.invalid/platform",
                   "revision": sha, "path": path},
        "values": values,
    }
    apps.append(app)
external = {
    "name": "external-no-defaults", "namespace": "external", "release": "external-no-defaults",
    "source": {"type": "helm", "repositoryType": "http", "url": "https://charts.example.invalid",
               "chart": "external-chart", "version": "1.2.3"},
    "values": {"opaque": {"kept": True}},
}
apps.append(external)
values = {
    "enabled": True,
    "global": {
        "clusterName": "cluster-default",
        "environment": "cluster-environment",
        "domain": "cluster-only.example.invalid",
        "futureExtension": {"retained": True},
        "platform": {"scheduling": {
            "nodeSelector": {"cluster-only": "yes", "shared": "cluster"},
            "tolerations": [{"key": "cluster-only", "operator": "Exists"}],
        }},
    },
    "namespaceDefaults": {"observability": {
        "environment": "namespace-environment",
        "platform": {"scheduling": {
            "nodeSelector": {"namespace-only": "yes", "shared": "namespace"},
            "tolerations": [{"key": "namespace-only", "operator": "Exists"}],
        }},
    }},
    "unitDefaults": {"telemetry-standalone": {
        "environment": "unit-environment",
        "platform": {"scheduling": {"nodeSelector": {}, "tolerations": []}},
    }, "telemetry-unit": {
        "environment": "unit-environment",
        "platform": {"scheduling": {"nodeSelector": {"unit-only": "yes"}, "tolerations": []}},
    }},
    "applications": {"demo-argo": apps, "demo-flux": apps},
}
pathlib.Path(sys.argv[1]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps "$chart" -f "$mixed/topology.yaml" -f "$tmp/layers.yaml" \
  --kube-version 1.35.0 > "$tmp/layered.yaml"
python3 - "$tmp/layers.yaml" "$tmp/applications-wrong-source.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
for app in values["applications"]["demo-argo"]:
    if app["name"] == "applications-adapter":
        app["source"]["path"] = "charts/agents/telemetry-agent/v0"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" -f "$mixed/topology.yaml" \
    -f "$tmp/applications-wrong-source.yaml" > "$tmp/applications-wrong-source.out" \
    2> "$tmp/applications-wrong-source.err"; then
  echo "applications adapter accepted a mismatched source path" >&2
  exit 1
fi
grep -q 'platformDefaults applications requires the matching Git Helm chart path charts/capabilities/applications/v0' \
  "$tmp/applications-wrong-source.err"
python3 - "$tmp/layered.yaml" "$tmp/operator-values.yaml" "$tmp/standalone-values.yaml" <<'PYEOF'
import pathlib, sys, yaml

docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
global_defaults = yaml.safe_load(pathlib.Path("charts/compositions/platform-apps/0/1/values.yaml").read_text())
def argo(name):
    return yaml.safe_load(next(doc["spec"]["source"]["helm"]["values"] for doc in docs
                               if doc["kind"] == "Application" and doc["metadata"]["name"] == name))
def flux(name):
    return next(doc["spec"]["values"] for doc in docs
                if doc["kind"] == "HelmRelease" and doc["metadata"]["name"] == name)

for suffix in ("telemetry-inherit", "telemetry-legacy", "telemetry-unit", "telemetry-standalone", "applications-adapter", "external-no-defaults"):
    assert argo(f"demo-argo-{suffix}") == flux(f"demo-flux-{suffix}")

operator = argo("demo-argo-telemetry-inherit")
assert operator["global"]["clusterName"] == "cluster-default"
assert operator["global"]["environment"] == "namespace-environment"
assert set(operator["global"]) == {"clusterName", "environment", "platform"}
assert set(operator["global"]["platform"]) == {"telemetry"}
assert "futureExtension" not in operator["global"]
assert operator["cluster"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace"
}
assert operator["cluster"]["tolerations"] == [{"key": "namespace-only", "operator": "Exists"}]
assert operator["cluster"]["resources"]["requests"]["cpu"] == "250m"

legacy = argo("demo-argo-telemetry-legacy")
assert legacy["nodeSelector"] == {"legacy-only": "yes"}
assert legacy["cluster"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace", "legacy-only": "yes"
}

standalone = argo("demo-argo-telemetry-standalone")
assert standalone["global"]["clusterName"] == "cluster-default"
assert standalone["global"]["environment"] == "app-environment"
assert standalone["gateway"]["nodeSelector"] == {}
assert standalone["gateway"]["tolerations"] == []
assert standalone["gateway"]["resources"]["requests"]["cpu"] == "300m"

unit = argo("demo-argo-telemetry-unit")
assert unit["global"]["environment"] == "unit-environment"
assert unit["gateway"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace", "unit-only": "yes"
}
assert unit["gateway"]["tolerations"] == []

external = argo("demo-argo-external-no-defaults")
assert external == {"opaque": {"kept": True}}

applications = argo("demo-argo-applications-adapter")
assert applications["global"]["clusterName"] == "cluster-default"
assert applications["global"]["environment"] == "namespace-environment"
assert set(applications["global"]["platform"]) == {"security", "scheduling"}
assert applications["global"]["platform"]["scheduling"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace"
}
assert applications["global"]["platform"]["scheduling"]["tolerations"] == [
    {"key": "namespace-only", "operator": "Exists"}
]
assert applications["global"]["platform"]["security"] == global_defaults["global"]["platform"]["security"]

pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(operator, sort_keys=False))
pathlib.Path(sys.argv[3]).write_text(yaml.safe_dump(unit, sort_keys=False))
pathlib.Path(sys.argv[2]).with_name("applications-values.yaml").write_text(
    yaml.safe_dump(applications, sort_keys=False))
operator_defaults = yaml.safe_load(pathlib.Path("charts/agents/telemetry-agent/v0/values.yaml").read_text())
assert operator_defaults["nodeSelector"] == {"kubernetes.io/os": "linux"}
assert operator_defaults["agent"]["tolerations"] == [{"operator": "Exists"}]
assert operator_defaults["cluster"]["nodeSelector"] == {}
assert operator_defaults["cluster"]["tolerations"] == []

standalone_defaults = yaml.safe_load(pathlib.Path("charts/agents/telemetry-agent-standalone/v0/values.yaml").read_text())
assert standalone_defaults["nodeAgent"]["nodeSelector"] == {"kubernetes.io/os": "linux"}
assert standalone_defaults["nodeAgent"]["tolerations"] == [{"operator": "Exists"}]
assert standalone_defaults["gateway"]["nodeSelector"] == {}
assert standalone_defaults["gateway"]["tolerations"] == []
PYEOF
python3 - "$chart" "$mixed/topology.yaml" "$tmp/layers.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, subprocess, sys, yaml

chart, topology, layers, output = sys.argv[1:]
base = yaml.safe_load(pathlib.Path(layers).read_text())
cases = (
    ("bad-selector", lambda v: v["namespaceDefaults"]["observability"]["platform"]["scheduling"].update(nodeSelector="not-a-map"), "nodeSelector"),
    ("bad-tolerations", lambda v: v["unitDefaults"]["telemetry-standalone"]["platform"]["scheduling"].update(tolerations={}), "tolerations"),
)
for name, mutate, diagnostic in cases:
    invalid = copy.deepcopy(base)
    mutate(invalid)
    values_path = pathlib.Path(output) / f"{name}.yaml"
    values_path.write_text(yaml.safe_dump(invalid, sort_keys=False))
    result = subprocess.run(
        ["helm", "template", "platform-apps", chart, "-f", topology, "-f", str(values_path)],
        text=True, capture_output=True,
    )
    assert result.returncode != 0, name
    assert diagnostic in result.stderr, result.stderr
PYEOF
helm lint charts/agents/telemetry-agent/v0 --strict --kube-version 1.35.0
helm template telemetry-agent charts/agents/telemetry-agent/v0 \
  -f "$tmp/operator-values.yaml" --kube-version 1.35.0 > "$tmp/telemetry-agent.yaml"
python3 - "$tmp/operator-values.yaml" "$tmp/legacy-global.yaml" "$tmp/invalid-global.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml

values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
legacy = {
    "global": {
        "legacyTopLevel": {"kept": True},
        "platform": {"futureExtension": {"enabled": True},
                     "telemetry": {"futureTransport": "ignored"}},
    },
}
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(legacy, sort_keys=False))
invalid = copy.deepcopy(values)
invalid["global"]["clusterName"] = {"not": "a string"}
pathlib.Path(sys.argv[3]).write_text(yaml.safe_dump(invalid, sort_keys=False))
PYEOF
helm template telemetry-agent charts/agents/telemetry-agent/v0 \
  -f "$tmp/operator-values.yaml" -f "$tmp/legacy-global.yaml" \
  --kube-version 1.35.0 > "$tmp/telemetry-agent-legacy-global.yaml"
cmp "$tmp/telemetry-agent.yaml" "$tmp/telemetry-agent-legacy-global.yaml"
if helm template telemetry-agent charts/agents/telemetry-agent/v0 \
    -f "$tmp/invalid-global.yaml" --kube-version 1.35.0 \
    > "$tmp/invalid-global.out" 2> "$tmp/invalid-global.err"; then
  echo "standalone chart accepted a bad consumed global type" >&2
  exit 1
fi
python3 - "$tmp/telemetry-agent.yaml" <<'PYEOF'
import pathlib, sys, yaml
docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
collectors = [doc for doc in docs if doc["kind"] == "OpenTelemetryCollector"]
agent = next(doc for doc in collectors if doc["metadata"]["name"].endswith("-agent"))
cluster = next(doc for doc in collectors if doc["metadata"]["name"].endswith("-cluster"))
assert agent["spec"]["nodeSelector"] == {"kubernetes.io/os": "linux"}
assert agent["spec"]["tolerations"] == [{"operator": "Exists"}]
assert cluster["spec"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace"
}
assert cluster["spec"]["tolerations"] == [{"key": "namespace-only", "operator": "Exists"}]
agent_attributes = agent["spec"]["config"]["processors"]["resource/platform"]["attributes"]
cluster_attributes = cluster["spec"]["config"]["processors"]["resource/log_count_platform"]["attributes"]
for attributes in (agent_attributes, cluster_attributes):
    values = {item["key"]: item["value"] for item in attributes}
    assert values["k8s.cluster.name"] == "cluster-default"
    assert values["deployment.environment.name"] == "namespace-environment"
PYEOF
helm lint charts/agents/telemetry-agent-standalone/v0 --strict --kube-version 1.35.0
helm template telemetry-agent-standalone charts/agents/telemetry-agent-standalone/v0 \
  -f "$tmp/standalone-values.yaml" --kube-version 1.35.0 > "$tmp/telemetry-agent-standalone.yaml"
helm lint charts/capabilities/applications/v0 --strict --kube-version 1.35.0
helm template applications charts/capabilities/applications/v0 \
  -f "$tmp/applications-values.yaml" --kube-version 1.35.0 > "$tmp/applications-adapter.yaml"
python3 - "$tmp/telemetry-agent-standalone.yaml" <<'PYEOF'
import pathlib, sys, yaml
docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
agent = next(doc for doc in docs if doc["kind"] == "DaemonSet")
gateway = next(doc for doc in docs if doc["kind"] == "Deployment")
assert agent["spec"]["template"]["spec"]["nodeSelector"] == {"kubernetes.io/os": "linux"}
assert agent["spec"]["template"]["spec"].get("tolerations", []) == [{"operator": "Exists"}]
assert gateway["spec"]["template"]["spec"]["nodeSelector"] == {
    "cluster-only": "yes", "namespace-only": "yes", "shared": "namespace", "unit-only": "yes"
}
assert gateway["spec"]["template"]["spec"].get("tolerations", []) == []
agent_attributes = next(env["value"] for env in agent["spec"]["template"]["spec"]["containers"][0]["env"]
                        if env["name"] == "OTEL_RESOURCE_ATTRIBUTES")
assert "k8s.cluster.name=cluster-default" in agent_attributes
assert "deployment.environment.name=unit-environment" in agent_attributes
gateway_config = next(doc for doc in docs if doc["kind"] == "ConfigMap" and "gateway" in doc["metadata"]["name"])
relay = yaml.safe_load(gateway_config["data"]["relay"])
attributes = relay["processors"]["resource/platform"]["attributes"]
assert {item["key"]: item["value"] for item in attributes} == {
    "k8s.cluster.name": "cluster-default",
    "deployment.environment.name": "unit-environment",
}
PYEOF
python3 - "$tmp/applications-adapter.yaml" <<'PYEOF'
import pathlib, sys, yaml
docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
deployment = next(doc for doc in docs if doc["kind"] == "Deployment")
assert deployment["spec"]["template"]["spec"]["containers"][0]["image"] == "example.invalid/worker:1"
PYEOF
echo "shared cluster/namespace/unit resolver, explicit adapter, Argo/Flux parity and telemetry scheduling assertions passed"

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

python3 - "$chart/values.yaml" "$tmp/catalog-credential-url.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["enabled"] = True
values["catalog"]["harbor"]["enabled"] = True
values["catalog"]["harbor"]["source"]["url"] = "https://synthetic-token@example.invalid/charts"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$tmp/catalog-credential-url.yaml" -f "$single/topology.yaml" \
    > "$tmp/catalog-credential-url.out" 2> "$tmp/catalog-credential-url.err"; then
  echo "platform-apps accepted credentials in a catalog URL" >&2
  exit 1
fi
if grep -q 'synthetic-token' "$tmp/catalog-credential-url.err"; then
  echo "catalog credential URL was echoed in a validation error" >&2
  exit 1
fi

python3 - "$chart/values.yaml" "$tmp/catalog-range.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["enabled"] = True
values["catalog"]["harbor"]["enabled"] = True
values["catalog"]["harbor"]["source"]["version"] = "^1.19.4"
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
if helm template platform-apps "$chart" \
    -f "$tmp/catalog-range.yaml" -f "$single/topology.yaml" \
    > "$tmp/catalog-range.out" 2> "$tmp/catalog-range.err"; then
  echo "platform-apps accepted a catalog HTTP Helm version range" >&2
  exit 1
fi

# Valkey authentication and Secret-reference rules apply to the named catalog
# recipe and to a direct inline HTTP source with chart `valkey`, regardless
# of repository URL. Other chart identities (renamed charts) are not
# recognized by this rule.
python3 - "$chart/values.yaml" "$single/applications.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, sys, yaml
chart_values = pathlib.Path(sys.argv[1])
apps_source = pathlib.Path(sys.argv[2])
tmp = pathlib.Path(sys.argv[3])

named = yaml.safe_load(chart_values.read_text())
named["enabled"] = True
named["preset"] = ""
named["catalog"]["valkey"]["enabled"] = True
named["catalog"]["valkey"]["values"]["auth"]["enabled"] = False
named["catalog"]["valkey"]["values"]["sentinel"]["password"] = "synthetic-sentinel-password"
(tmp / "catalog-valkey-insecure.yaml").write_text(yaml.safe_dump(named, sort_keys=False))

def inline_apps(url, values, chart="valkey"):
    apps = yaml.safe_load(apps_source.read_text())
    apps["applications"]["demo-argo"].append({
        "name": "inline-cache",
        "namespace": "cache",
        "release": "inline-cache",
        "source": {
            "type": "helm",
            "repositoryType": "http",
            "url": url,
            "chart": chart,
            "version": "1.0.0",
        },
        "values": values,
    })
    return apps

insecure = inline_apps("https://valkey.io/valkey-helm", {
    "auth": {"enabled": False, "aclUsers": {"default": {"password": "synthetic-inline-password"}}},
    "sentinel": {"enabled": False, "password": "synthetic-sentinel-password"},
})
(tmp / "inline-valkey-insecure.yaml").write_text(yaml.safe_dump(insecure, sort_keys=False))

compliant = {
    "auth": {
        "enabled": True,
        "usersExistingSecret": "fixture-valkey-users",
        "aclUsers": {"default": {"passwordKey": "default"}},
    },
    "sentinel": {"enabled": True, "replicas": 3, "existingSecret": "fixture-valkey-sentinel"},
    "replica": {"enabled": True, "replicas": 3},
}
passworded = copy.deepcopy(compliant)
passworded["auth"]["aclUsers"]["default"]["password"] = "synthetic-inline-password"
(tmp / "inline-valkey-password.yaml").write_text(
    yaml.safe_dump(inline_apps("https://valkey.io/valkey-helm/", passworded), sort_keys=False)
)
(tmp / "inline-valkey-compliant.yaml").write_text(
    yaml.safe_dump(inline_apps("https://valkey.io/valkey-helm/", compliant), sort_keys=False)
)
mirror_insecure_values = {
    "auth": {"enabled": False, "aclUsers": {"default": {"password": "synthetic-inline-password"}}},
    "sentinel": {"enabled": False, "password": "synthetic-sentinel-password"},
}
(tmp / "inline-valkey-mirror-insecure.yaml").write_text(
    yaml.safe_dump(inline_apps("https://mirror.example.com/valkey-helm", mirror_insecure_values), sort_keys=False)
)
(tmp / "inline-valkey-renamed-insecure.yaml").write_text(
    yaml.safe_dump(inline_apps("https://mirror.example.com/valkey-helm", mirror_insecure_values, chart="valkey-copy"), sort_keys=False)
)
PYEOF
if helm template platform-apps "$chart" \
    -f "$tmp/catalog-valkey-insecure.yaml" -f "$single/topology.yaml" \
    > "$tmp/catalog-valkey-insecure.out" 2> "$tmp/catalog-valkey-insecure.err"; then
  echo "platform-apps accepted a named Valkey recipe without authentication" >&2
  exit 1
fi
grep -q 'catalog.valkey: Valkey authentication is required' "$tmp/catalog-valkey-insecure.err"
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-valkey-insecure.yaml" \
    > "$tmp/inline-valkey-insecure.out" 2> "$tmp/inline-valkey-insecure.err"; then
  echo "platform-apps accepted an inline Valkey source without authentication" >&2
  exit 1
fi
grep -q 'Valkey authentication is required' "$tmp/inline-valkey-insecure.err"
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-valkey-password.yaml" \
    > "$tmp/inline-valkey-password.out" 2> "$tmp/inline-valkey-password.err"; then
  echo "platform-apps accepted an inline Valkey password" >&2
  exit 1
fi
grep -q 'Do not set inline Valkey passwords' "$tmp/inline-valkey-password.err"
if grep -q 'synthetic-inline-password\|synthetic-sentinel-password' \
    "$tmp/catalog-valkey-insecure.err" "$tmp/inline-valkey-insecure.err" "$tmp/inline-valkey-password.err"; then
  echo "a synthetic Valkey password was echoed in a validation error" >&2
  exit 1
fi
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-valkey-mirror-insecure.yaml" \
    > "$tmp/inline-valkey-mirror-insecure.out" 2> "$tmp/inline-valkey-mirror-insecure.err"; then
  echo "platform-apps accepted an inline mirror Valkey source without authentication" >&2
  exit 1
fi
grep -q 'Valkey authentication is required' "$tmp/inline-valkey-mirror-insecure.err"
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-valkey-renamed-insecure.yaml" \
  > "$tmp/inline-valkey-renamed-insecure.out"
grep -q 'demo-argo-inline-cache' "$tmp/inline-valkey-renamed-insecure.out"
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-valkey-compliant.yaml" \
  > "$tmp/inline-valkey-compliant.yaml.out"
grep -q 'demo-argo-inline-cache' "$tmp/inline-valkey-compliant.yaml.out"

# Authentik guard: external PostgreSQL only, no inline secret_key/database
# password, an existing configuration Secret is required, the access-chart
# blueprint ConfigMap must be mounted, and the upstream ServiceAccount must
# not be created (access chart owns authentik-runtime). Rules apply to the
# named catalog recipe and to a direct inline HTTP source with chart
# `authentik`, regardless of repository URL.
python3 - "$chart/values.yaml" "$single/applications.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, sys, yaml
chart_values = pathlib.Path(sys.argv[1])
apps_source = pathlib.Path(sys.argv[2])
tmp = pathlib.Path(sys.argv[3])

def catalog_case(mutate):
    values = yaml.safe_load(chart_values.read_text())
    values["enabled"] = True
    values["preset"] = ""
    values["catalog"]["authentik"]["enabled"] = True
    values["catalog"]["authentik"]["values"]["authentik"]["existingSecret"]["secretName"] = "fixture-authentik"
    mutate(values["catalog"]["authentik"]["values"])
    return values

cases = {
    "catalog-authentik-inline-secret": lambda v: v["authentik"].update({"secret_key": "synthetic-secret-key"}),
    "catalog-authentik-bundled-db": lambda v: v["postgresql"].update({"enabled": True}),
    "catalog-authentik-missing-blueprint": lambda v: v["blueprints"].update({"configMaps": []}),
    "catalog-authentik-inline-db-password": lambda v: v["authentik"]["postgresql"].update({"password": "synthetic-db-password"}),
}
for name, mutate in cases.items():
    (tmp / f"{name}.yaml").write_text(yaml.safe_dump(catalog_case(mutate), sort_keys=False))

def inline_apps(values):
    apps = yaml.safe_load(apps_source.read_text())
    apps["applications"]["demo-argo"].append({
        "name": "inline-auth",
        "namespace": "access",
        "release": "inline-auth",
        "source": {
            "type": "helm",
            "repositoryType": "http",
            "url": "https://charts.goauthentik.io",
            "chart": "authentik",
            "version": "2026.8.5",
        },
        "values": values,
    })
    return apps

defaults = yaml.safe_load(chart_values.read_text())
compliant = copy.deepcopy(defaults["catalog"]["authentik"]["values"])
compliant["authentik"]["existingSecret"]["secretName"] = "fixture-authentik"
(tmp / "inline-authentik-compliant.yaml").write_text(
    yaml.safe_dump(inline_apps(compliant), sort_keys=False))
passworded = copy.deepcopy(compliant)
passworded["authentik"]["postgresql"]["password"] = "synthetic-db-password"
(tmp / "inline-authentik-password.yaml").write_text(
    yaml.safe_dump(inline_apps(passworded), sort_keys=False))
PYEOF
for case in catalog-authentik-inline-secret catalog-authentik-bundled-db \
    catalog-authentik-missing-blueprint catalog-authentik-inline-db-password; do
  if helm template platform-apps "$chart" \
      -f "$tmp/$case.yaml" -f "$single/topology.yaml" \
      > "$tmp/$case.out" 2> "$tmp/$case.err"; then
    echo "platform-apps accepted an insecure Authentik recipe: $case" >&2
    exit 1
  fi
done
grep -q 'do not pass passwords through Helm values' "$tmp/catalog-authentik-inline-secret.err"
grep -q 'bundled database disabled' "$tmp/catalog-authentik-bundled-db.err"
grep -q 'must contain platform-authentik-applications' "$tmp/catalog-authentik-missing-blueprint.err"
grep -q 'do not pass passwords through Helm values' "$tmp/catalog-authentik-inline-db-password.err"
if grep -q 'synthetic-secret-key\|synthetic-db-password' \
    "$tmp/catalog-authentik-inline-secret.err" "$tmp/catalog-authentik-inline-db-password.err"; then
  echo "a synthetic Authentik secret was echoed in a validation error" >&2
  exit 1
fi
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-authentik-password.yaml" \
    > "$tmp/inline-authentik-password.out" 2> "$tmp/inline-authentik-password.err"; then
  echo "platform-apps accepted an inline Authentik database password" >&2
  exit 1
fi
grep -q 'do not pass passwords through Helm values' "$tmp/inline-authentik-password.err"
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-authentik-compliant.yaml" \
  > "$tmp/inline-authentik-compliant.yaml.out"
grep -q 'demo-argo-inline-auth' "$tmp/inline-authentik-compliant.yaml.out"

# ExternalDNS public-DNS guard: the former networking validate-dns checks
# (explicit domainFilters, labelFilter pinned to the dns-public label, and
# the gateway-httproute source) now guard the catalog.externalDns recipe and
# direct inline external-dns applications whose source has chart
# `external-dns`, regardless of repository URL.
python3 - "$chart/values.yaml" "$single/applications.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, sys, yaml
chart_values = pathlib.Path(sys.argv[1])
apps_source = pathlib.Path(sys.argv[2])
tmp = pathlib.Path(sys.argv[3])

def catalog_case(mutate):
    values = yaml.safe_load(chart_values.read_text())
    values["enabled"] = True
    values["preset"] = ""
    values["catalog"]["externalDns"]["enabled"] = True
    mutate(values["catalog"]["externalDns"]["values"])
    return values

cases = {
    "catalog-externaldns-empty-domains": lambda v: v.update({"domainFilters": []}),
    "catalog-externaldns-bad-labelfilter": lambda v: v.update({
        "domainFilters": ["example.invalid"], "labelFilter": "example.org/dns-public=true"}),
    "catalog-externaldns-bad-sources": lambda v: v.update({
        "domainFilters": ["example.invalid"], "sources": ["service"]}),
}
for name, mutate in cases.items():
    (tmp / f"{name}.yaml").write_text(yaml.safe_dump(catalog_case(mutate), sort_keys=False))
compliant = catalog_case(lambda v: v.update({"domainFilters": ["example.invalid"]}))
(tmp / "catalog-externaldns-compliant.yaml").write_text(
    yaml.safe_dump(compliant, sort_keys=False))

apps = yaml.safe_load(apps_source.read_text())
defaults = yaml.safe_load(chart_values.read_text())
inline_values = copy.deepcopy(defaults["catalog"]["externalDns"]["values"])
inline_values["domainFilters"] = ["example.invalid"]
inline_values["labelFilter"] = "example.org/dns-public=true"
apps["applications"]["demo-argo"].append({
    "name": "inline-externaldns",
    "namespace": "external-dns",
    "release": "inline-externaldns",
    "source": {
        "type": "helm",
        "repositoryType": "http",
        "url": "https://kubernetes-sigs.github.io/external-dns/",
        "chart": "external-dns",
        "version": "1.23.0",
    },
    "values": inline_values,
})
(tmp / "inline-externaldns-bad-labelfilter.yaml").write_text(
    yaml.safe_dump(apps, sort_keys=False))
PYEOF
for case in catalog-externaldns-empty-domains catalog-externaldns-bad-labelfilter \
    catalog-externaldns-bad-sources; do
  if helm template platform-apps "$chart" \
      -f "$tmp/$case.yaml" -f "$single/topology.yaml" \
      > "$tmp/$case.out" 2> "$tmp/$case.err"; then
    echo "platform-apps accepted an unguarded ExternalDNS recipe: $case" >&2
    exit 1
  fi
done
grep -q 'Set explicit domainFilters before enabling public DNS' "$tmp/catalog-externaldns-empty-domains.err"
grep -q 'must equal platform.example.org/dns-public=true to publish only approved public routes' "$tmp/catalog-externaldns-bad-labelfilter.err"
grep -q 'externalDns.sources must include gateway-httproute' "$tmp/catalog-externaldns-bad-sources.err"
helm template platform-apps "$chart" \
  -f "$tmp/catalog-externaldns-compliant.yaml" -f "$single/topology.yaml" \
  > "$tmp/catalog-externaldns-compliant.out"
grep -q 'demo-argo-external-dns' "$tmp/catalog-externaldns-compliant.out"
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-externaldns-bad-labelfilter.yaml" \
    > "$tmp/inline-externaldns-bad-labelfilter.out" 2> "$tmp/inline-externaldns-bad-labelfilter.err"; then
  echo "platform-apps accepted an unguarded inline ExternalDNS application" >&2
  exit 1
fi
grep -q 'must equal platform.example.org/dns-public=true to publish only approved public routes' "$tmp/inline-externaldns-bad-labelfilter.err"

# Tailscale guard: the former connectivity validate.yaml checks (no inline
# oauth.clientId/clientSecret/audience; apiServerProxyConfig mode and
# allowImpersonation must remain the string "false") now guard the
# catalog.tailscaleOperator recipe and direct inline HTTP applications whose
# source has chart `tailscale-operator`, regardless of repository URL.
python3 - "$chart/values.yaml" "$single/applications.yaml" "$tmp" <<'PYEOF'
import copy, pathlib, sys, yaml
chart_values = pathlib.Path(sys.argv[1])
apps_source = pathlib.Path(sys.argv[2])
tmp = pathlib.Path(sys.argv[3])

def catalog_case(mutate):
    values = yaml.safe_load(chart_values.read_text())
    values["enabled"] = True
    values["preset"] = ""
    values["catalog"]["tailscaleOperator"]["enabled"] = True
    mutate(values["catalog"]["tailscaleOperator"]["values"])
    return values

cases = {
    "catalog-tailscale-oauth-client-id": lambda v: v["oauth"].update(clientId="fixture"),
    "catalog-tailscale-oauth-client-secret": lambda v: v["oauth"].update(clientSecret="fixture"),
    "catalog-tailscale-oauth-audience": lambda v: v["oauth"].update(audience="fixture"),
    "catalog-tailscale-api-mode": lambda v: v["apiServerProxyConfig"].update(mode="true"),
    "catalog-tailscale-api-impersonation": lambda v: v["apiServerProxyConfig"].update(allowImpersonation="true"),
}
for name, mutate in cases.items():
    (tmp / f"{name}.yaml").write_text(yaml.safe_dump(catalog_case(mutate), sort_keys=False))
(tmp / "catalog-tailscale-compliant.yaml").write_text(
    yaml.safe_dump(catalog_case(lambda v: None), sort_keys=False))
mirror_tailscale_values = catalog_case(lambda v: v["oauth"].update(clientId="fixture"))
mirror_tailscale_values["catalog"]["tailscaleOperator"]["source"]["url"] = "https://mirror.example.com/helmcharts"
(tmp / "catalog-tailscale-mirror-oauth-client-id.yaml").write_text(
    yaml.safe_dump(mirror_tailscale_values, sort_keys=False))

apps = yaml.safe_load(apps_source.read_text())
defaults = yaml.safe_load(chart_values.read_text())
inline_values = copy.deepcopy(defaults["catalog"]["tailscaleOperator"]["values"])
bad_inline = copy.deepcopy(inline_values)
bad_inline["oauth"]["clientSecret"] = "fixture"
apps["applications"]["demo-argo"].append({
    "name": "inline-tailscale",
    "namespace": "connectivity",
    "release": "inline-tailscale",
    "source": {
        "type": "helm",
        "repositoryType": "http",
        "url": "https://pkgs.tailscale.com/helmcharts",
        "chart": "tailscale-operator",
        "version": "1.104.7",
    },
    "values": bad_inline,
})
(tmp / "inline-tailscale-bad-oauth.yaml").write_text(
    yaml.safe_dump(apps, sort_keys=False))
mirror_apps = yaml.safe_load(apps_source.read_text())
mirror_apps["applications"]["demo-argo"].append({
    "name": "inline-tailscale-mirror",
    "namespace": "connectivity",
    "release": "inline-tailscale-mirror",
    "source": {
        "type": "helm",
        "repositoryType": "http",
        "url": "https://mirror.example.com/helmcharts",
        "chart": "tailscale-operator",
        "version": "1.104.7",
    },
    "values": bad_inline,
})
(tmp / "inline-tailscale-mirror-bad-oauth.yaml").write_text(
    yaml.safe_dump(mirror_apps, sort_keys=False))
renamed_apps = yaml.safe_load(apps_source.read_text())
renamed_apps["applications"]["demo-argo"].append({
    "name": "inline-tailscale-mirror",
    "namespace": "connectivity",
    "release": "inline-tailscale-mirror",
    "source": {
        "type": "helm",
        "repositoryType": "http",
        "url": "https://mirror.example.com/helmcharts",
        "chart": "tailscale-operator-copy",
        "version": "1.104.7",
    },
    "values": bad_inline,
})
(tmp / "inline-tailscale-renamed-bad-oauth.yaml").write_text(
    yaml.safe_dump(renamed_apps, sort_keys=False))
PYEOF
for case in catalog-tailscale-oauth-client-id catalog-tailscale-oauth-client-secret \
    catalog-tailscale-oauth-audience catalog-tailscale-api-mode \
    catalog-tailscale-api-impersonation; do
  if helm template platform-apps "$chart" \
      -f "$tmp/$case.yaml" -f "$single/topology.yaml" \
      > "$tmp/$case.out" 2> "$tmp/$case.err"; then
    echo "platform-apps accepted an unguarded Tailscale recipe: $case" >&2
    exit 1
  fi
done
grep -q 'no OAuth credentials in Helm values' "$tmp/catalog-tailscale-oauth-client-id.err"
grep -q 'no OAuth credentials in Helm values' "$tmp/catalog-tailscale-oauth-client-secret.err"
grep -q 'no OAuth credentials in Helm values' "$tmp/catalog-tailscale-oauth-audience.err"
grep -q 'API server proxy/impersonation are outside the minimum private-Gateway integration' "$tmp/catalog-tailscale-api-mode.err"
grep -q 'API server proxy/impersonation are outside the minimum private-Gateway integration' "$tmp/catalog-tailscale-api-impersonation.err"
helm template platform-apps "$chart" \
  -f "$tmp/catalog-tailscale-compliant.yaml" -f "$single/topology.yaml" \
  > "$tmp/catalog-tailscale-compliant.out"
grep -q 'demo-argo-tailscale-operator' "$tmp/catalog-tailscale-compliant.out"
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-tailscale-bad-oauth.yaml" \
    > "$tmp/inline-tailscale-bad-oauth.out" 2> "$tmp/inline-tailscale-bad-oauth.err"; then
  echo "platform-apps accepted an unguarded inline Tailscale application" >&2
  exit 1
fi
grep -q 'no OAuth credentials in Helm values' "$tmp/inline-tailscale-bad-oauth.err"
if helm template platform-apps "$chart" \
    -f "$tmp/catalog-tailscale-mirror-oauth-client-id.yaml" -f "$single/topology.yaml" \
    > "$tmp/catalog-tailscale-mirror-oauth-client-id.out" 2> "$tmp/catalog-tailscale-mirror-oauth-client-id.err"; then
  echo "platform-apps accepted an unguarded Tailscale mirror catalog source" >&2
  exit 1
fi
grep -q 'no OAuth credentials in Helm values' "$tmp/catalog-tailscale-mirror-oauth-client-id.err"
if helm template platform-apps "$chart" \
    -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-tailscale-mirror-bad-oauth.yaml" \
    > "$tmp/inline-tailscale-mirror-bad-oauth.out" 2> "$tmp/inline-tailscale-mirror-bad-oauth.err"; then
  echo "platform-apps accepted an unguarded Tailscale mirror inline source" >&2
  exit 1
fi
grep -q 'no OAuth credentials in Helm values' "$tmp/inline-tailscale-mirror-bad-oauth.err"
helm template platform-apps "$chart" \
  -f "$preset" -f "$single/topology.yaml" -f "$tmp/inline-tailscale-renamed-bad-oauth.yaml" \
  > "$tmp/inline-tailscale-renamed-bad-oauth.out"
grep -q 'demo-argo-inline-tailscale-mirror' "$tmp/inline-tailscale-renamed-bad-oauth.out"

# Test-fixture Tailscale overlay: former connectivity.features.tailscale
# enablement moves to the named catalog recipe in the connectivity
# namespace with the exact catalog-default (former wrapper) values.
minimal_tailscale="tests/fixtures/platform-apps/minimal-tailscale-operator.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_tailscale" -f "$single/topology.yaml" -f "$single/applications.yaml" \
  > "$tmp/minimal-tailscale-argo.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_tailscale" -f "$mixed/topology.yaml" -f "$mixed/applications.yaml" \
  > "$tmp/minimal-tailscale-mixed.yaml"
python3 - "$chart/values.yaml" "$minimal_tailscale" \
    "$tmp/minimal-tailscale-argo.yaml" "$tmp/minimal-tailscale-mixed.yaml" <<'PYEOF'
import pathlib, sys, yaml

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())["catalog"]["tailscaleOperator"]
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
assert overlay["enabled"] is True
assert overlay["catalog"]["tailscaleOperator"] == {"enabled": True, "namespace": "connectivity"}
assert defaults["enabled"] is False
assert defaults["namespace"] == "tailscale"
expected = defaults["values"]
assert expected["oauth"] == {"clientId": "", "clientSecret": "", "audience": ""}
assert expected["oauthSecretVolume"] == {"secret": {"secretName": "operator-oauth"}}
assert expected["apiServerProxyConfig"] == {"mode": "false", "allowImpersonation": "false"}
assert expected["ingressClass"] == {"enabled": False}


def load(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]


def by_name(docs, kind, name):
    found = [doc for doc in docs if doc["kind"] == kind and doc["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [doc["metadata"]["name"] for doc in docs])
    return found[0]


def argo_values(app):
    values = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(values) if isinstance(values, str) else values


def assert_tailscale_application(app):
    assert app["spec"]["source"]["repoURL"] == "https://pkgs.tailscale.com/helmcharts"
    assert app["spec"]["source"]["chart"] == "tailscale-operator"
    assert app["spec"]["source"]["targetRevision"] == "1.104.7"
    assert app["spec"]["source"]["helm"]["releaseName"] == "tailscale-operator"
    assert app["spec"]["destination"]["namespace"] == "connectivity"
    assert argo_values(app) == expected


argo_docs = load(sys.argv[3])
assert_tailscale_application(by_name(argo_docs, "Application", "demo-argo-tailscale-operator"))

flux_docs = load(sys.argv[4])
assert_tailscale_application(by_name(flux_docs, "Application", "demo-argo-tailscale-operator"))
release = by_name(flux_docs, "HelmRelease", "demo-flux-tailscale-operator")
assert release["spec"]["chart"]["spec"]["chart"] == "tailscale-operator"
assert release["spec"]["chart"]["spec"]["version"] == "1.104.7"
assert release["spec"]["targetNamespace"] == "connectivity"
assert release["spec"]["values"] == expected
print("minimal-tailscale-operator overlay assertions passed")
PYEOF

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

# Enable every built-in pinned HTTP recipe in test-only values. The same source
# and values maps must render through both native controller contracts.
python3 - "$chart/values.yaml" "$tmp/catalog-enabled.yaml" <<'PYEOF'
import pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
values["enabled"] = True
values["preset"] = ""
for name, recipe in values["catalog"].items():
    if name not in ("gatewayCrdsGit", "otelCollectorHelmDaemonSet") and recipe.get("source", {}).get("type") == "helm":
        recipe["enabled"] = True
        if name == "valkey":
            recipe["values"]["auth"]["usersExistingSecret"] = "fixture-valkey-users"
            recipe["values"]["sentinel"]["existingSecret"] = "fixture-valkey-sentinel"
        if name == "authentik":
            recipe["values"]["authentik"]["existingSecret"]["secretName"] = "fixture-authentik"
        if name == "externalDns":
            recipe["values"]["domainFilters"] = ["example.invalid"]
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps "$chart" \
  -f "$tmp/catalog-enabled.yaml" -f "$single/topology.yaml" \
  > "$tmp/catalog-argo.yaml"
helm template platform-apps "$chart" \
  -f "$tmp/catalog-enabled.yaml" -f "$mixed/topology.yaml" \
  > "$tmp/catalog-mixed.yaml"

# Optional minimal-vpa-recommender overlay carries the exact former
# minimal-bundle VPA subchart values (tests/fixtures/bundles/minimal.yaml:
# autoscaling.features.vpa.enabled=true with recommender only) into both
# controller contracts, while generic catalog defaults stay empty/passive.
minimal_vpa="$chart/presets/minimal-vpa-recommender.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_vpa" -f "$single/topology.yaml" \
  > "$tmp/minimal-vpa-argo.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_vpa" -f "$mixed/topology.yaml" \
  > "$tmp/minimal-vpa-flux.yaml"
python3 - "$chart/values.yaml" "$minimal_vpa" \
    "$tmp/minimal-vpa-argo.yaml" "$tmp/minimal-vpa-flux.yaml" <<'PYEOF'
import pathlib, sys, yaml

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
expected = {
    "recommender": {"enabled": True},
    "updater": {"enabled": False},
    "admissionController": {"enabled": False},
}
# The overlay file itself carries the values; generic defaults stay passive.
assert overlay["enabled"] is True
assert overlay["catalog"]["vpa"]["enabled"] is True
assert overlay["catalog"]["vpa"]["values"] == expected
assert defaults["enabled"] is False
assert defaults["catalog"]["vpa"]["enabled"] is False
assert defaults["catalog"]["vpa"]["values"] == {}


def load(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]


def by_name(docs, kind, name):
    found = [doc for doc in docs if doc["kind"] == kind and doc["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [doc["metadata"]["name"] for doc in docs])
    return found[0]


def argo_values(app):
    values = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(values) if isinstance(values, str) else values


def assert_vpa_application(app):
    assert app["spec"]["source"]["repoURL"] == "https://charts.fairwinds.com/stable"
    assert app["spec"]["source"]["chart"] == "vpa"
    assert app["spec"]["source"]["targetRevision"] == "5.2.0"
    assert app["spec"]["destination"]["namespace"] == "vpa"
    assert argo_values(app) == expected


argo_docs = load(sys.argv[3])
assert [doc["metadata"]["name"] for doc in argo_docs if doc["kind"] == "Application"] == [
    "demo-argo-vpa"
]
assert_vpa_application(by_name(argo_docs, "Application", "demo-argo-vpa"))

flux_docs = load(sys.argv[4])
assert_vpa_application(by_name(flux_docs, "Application", "demo-argo-vpa"))
release = by_name(flux_docs, "HelmRelease", "demo-flux-vpa")
assert release["spec"]["chart"]["spec"]["chart"] == "vpa"
assert release["spec"]["chart"]["spec"]["version"] == "5.2.0"
assert release["spec"]["targetNamespace"] == "vpa"
assert release["spec"]["values"] == expected
print("minimal-vpa-recommender overlay assertions passed")
PYEOF

# Test-fixture Argo CD overlays keep controller installation in the existing
# catalog recipe while the capability chart retains only identity resources.
minimal_argocd="tests/fixtures/platform-apps/minimal-argocd.yaml"
minimal_single_node_argocd="tests/fixtures/platform-apps/minimal-argocd-single-node.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_argocd" -f "$single/topology.yaml" \
  > "$tmp/minimal-argocd-argo.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_argocd" -f "$mixed/topology.yaml" \
  > "$tmp/minimal-argocd-mixed.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_argocd" -f "$minimal_single_node_argocd" -f "$single/topology.yaml" \
  > "$tmp/minimal-single-node-argocd.yaml"
python3 - "$chart/values.yaml" "$minimal_argocd" "$minimal_single_node_argocd" \
    "$tmp/minimal-argocd-argo.yaml" "$tmp/minimal-argocd-mixed.yaml" \
    "$tmp/minimal-single-node-argocd.yaml" <<'PYEOF'
import pathlib, sys, yaml

def load_docs(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]

def by_name(docs, kind, name):
    found = [doc for doc in docs if doc["kind"] == kind and doc["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [doc["metadata"]["name"] for doc in docs])
    return found[0]

def app_values(app):
    value = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(value) if isinstance(value, str) else value

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
single_node = yaml.safe_load(pathlib.Path(sys.argv[3]).read_text())
recipe = defaults["catalog"]["argoCd"]
expected_values = {
    "configs": {"params": {"server.insecure": True}},
    "server": {"replicas": 2},
    "repoServer": {"replicas": 2},
    "controller": {"replicas": 1},
    "applicationSet": {"replicas": 2},
}
assert recipe["enabled"] is False
assert overlay["enabled"] is True
assert {key for key, value in overlay["catalog"].items() if value["enabled"]} == {"argoCd"}
assert overlay["catalog"]["argoCd"]["values"] == expected_values
assert single_node["catalog"]["argoCd"]["values"] == {
    "server": {"replicas": 1},
    "repoServer": {"replicas": 1},
    "controller": {"replicas": 1},
    "applicationSet": {"replicas": 1},
}

def assert_argo_application(app, expected_replicas):
    source = recipe["source"]
    assert source["chart"] == "argo-cd" and source["version"] == "10.18.2"
    assert app["spec"]["source"]["repoURL"] == source["url"]
    assert app["spec"]["source"]["chart"] == source["chart"]
    assert app["spec"]["source"]["targetRevision"] == source["version"]
    assert app["spec"]["destination"]["namespace"] == recipe["namespace"]
    assert "syncPolicy" not in app["spec"]
    values = app_values(app)
    assert values["configs"]["params"]["server.insecure"] is True
    assert {name: values[name]["replicas"] for name in expected_replicas} == expected_replicas

argo_docs = load_docs(sys.argv[4])
argo_app = by_name(argo_docs, "Application", "demo-argo-argocd")
assert_argo_application(argo_app, {
    "server": 2, "repoServer": 2, "controller": 1, "applicationSet": 2,
})

mixed_docs = load_docs(sys.argv[5])
mixed_app = by_name(mixed_docs, "Application", "demo-argo-argocd")
assert_argo_application(mixed_app, {
    "server": 2, "repoServer": 2, "controller": 1, "applicationSet": 2,
})
flux_release = by_name(mixed_docs, "HelmRelease", "demo-flux-argocd")
assert flux_release["spec"]["chart"]["spec"]["chart"] == "argo-cd"
assert flux_release["spec"]["chart"]["spec"]["version"] == "10.18.2"
assert flux_release["spec"]["targetNamespace"] == recipe["namespace"]
assert flux_release["spec"]["values"]["configs"]["params"]["server.insecure"] is True
assert {name: flux_release["spec"]["values"][name]["replicas"]
        for name in ("server", "repoServer", "controller", "applicationSet")} == {
            "server": 2, "repoServer": 2, "controller": 1, "applicationSet": 2,
        }
assert not any(doc["kind"] == "Kustomization" and doc["spec"].get("prune") is True for doc in mixed_docs)

single_docs = load_docs(sys.argv[6])
single_app = by_name(single_docs, "Application", "demo-argo-argocd")
assert_argo_application(single_app, {
    "server": 1, "repoServer": 1, "controller": 1, "applicationSet": 1,
})
print("minimal Argo CD controller overlays and no-prune assertions passed")
PYEOF

# Optional test-fixture Cilium k0s overlay carries the Cilium subchart values
# from the former cross-chart bundle:
# networking.features.cilium.enabled=true with the k0s networking.cilium map)
# into both controller contracts through the catalog.cilium recipe, while
# generic catalog defaults stay passive.
minimal_cilium="tests/fixtures/platform-apps/minimal-cilium-k0s.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_cilium" -f "$single/topology.yaml" \
  > "$tmp/minimal-cilium-argo.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_cilium" -f "$mixed/topology.yaml" \
  > "$tmp/minimal-cilium-flux.yaml"
python3 - "$chart/values.yaml" "$minimal_cilium" \
    "$tmp/minimal-cilium-argo.yaml" "$tmp/minimal-cilium-flux.yaml" <<'PYEOF'
import pathlib, sys, yaml

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
expected = {
    "kubeProxyReplacement": True,
    "k8sServiceHost": "",
    "k8sServicePort": 6443,
    "k8s": {"requireIPv4PodCIDR": True},
    "ipam": {"mode": "kubernetes"},
    "gatewayAPI": {
        "enabled": True,
        "hostNetwork": {"enabled": False},
        "gatewayClass": {"create": False},
    },
    "socketLB": {"hostNamespaceOnly": True},
    "operator": {"replicas": 1},
    "envoy": {
        "enabled": True,
        "resources": {
            "requests": {"cpu": "100m", "memory": "128Mi"},
            "limits": {"memory": "512Mi"},
        },
    },
    "resources": {
        "requests": {"cpu": "100m", "memory": "256Mi"},
        "limits": {"memory": "1Gi"},
    },
}
assert overlay["enabled"] is True
assert overlay["catalog"]["cilium"]["enabled"] is True
assert overlay["catalog"]["cilium"]["values"] == expected
assert defaults["catalog"]["cilium"]["enabled"] is False
assert defaults["catalog"]["cilium"]["values"] == {}


def load(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]


def by_name(docs, kind, name):
    found = [doc for doc in docs if doc["kind"] == kind and doc["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [doc["metadata"]["name"] for doc in docs])
    return found[0]


def argo_values(app):
    values = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(values) if isinstance(values, str) else values


def assert_cilium_application(app):
    assert app["spec"]["source"]["repoURL"] == "https://helm.cilium.io"
    assert app["spec"]["source"]["chart"] == "cilium"
    assert app["spec"]["source"]["targetRevision"] == "1.20.5"
    assert app["spec"]["destination"]["namespace"] == "kube-system"
    assert argo_values(app) == expected


argo_docs = load(sys.argv[3])
assert [doc["metadata"]["name"] for doc in argo_docs if doc["kind"] == "Application"] == [
    "demo-argo-cilium"
]
assert_cilium_application(by_name(argo_docs, "Application", "demo-argo-cilium"))

flux_docs = load(sys.argv[4])
assert_cilium_application(by_name(flux_docs, "Application", "demo-argo-cilium"))
release = by_name(flux_docs, "HelmRelease", "demo-flux-cilium")
assert release["spec"]["chart"]["spec"]["chart"] == "cilium"
assert release["spec"]["chart"]["spec"]["version"] == "1.20.5"
assert release["spec"]["targetNamespace"] == "kube-system"
assert release["spec"]["values"] == expected
print("minimal-cilium-k0s overlay assertions passed")
PYEOF

# Optional database-controller overlay keeps the existing CNPG/Barman pins as
# two independent catalog sources; it does not deploy the PostgreSQL instance.
db_controllers="$chart/presets/minimal-authentik-database-controllers.yaml"
helm template platform-apps "$chart" \
  -f "$db_controllers" -f "$single/topology.yaml" \
  > "$tmp/minimal-authentik-db-controllers-argo.yaml"
helm template platform-apps "$chart" \
  -f "$db_controllers" -f "$mixed/topology.yaml" \
  > "$tmp/minimal-authentik-db-controllers-flux.yaml"
python3 - "$chart/values.yaml" "$db_controllers" \
    "$tmp/minimal-authentik-db-controllers-argo.yaml" \
    "$tmp/minimal-authentik-db-controllers-flux.yaml" <<'PYEOF'
import pathlib, sys, yaml

def load_docs(path):
    return [doc for doc in yaml.safe_load_all(pathlib.Path(path).read_text()) if doc]

def by_name(docs, kind, name):
    found = [doc for doc in docs if doc["kind"] == kind and doc["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [doc["metadata"]["name"] for doc in docs])
    return found[0]

def app_values(app):
    value = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(value) if isinstance(value, str) else value

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
expected = {
    "cloudnativePg": {
        "release": "cnpg", "namespace": "cnpg-system",
        "chart": "cloudnative-pg", "url": "https://cloudnative-pg.github.io/charts",
        "version": "0.29.2",
        "values": {
            "fullnameOverride": "cnpg",
            "config": {"clusterWide": True},
            "monitoring": {"podMonitorEnabled": False},
        },
    },
    "barmanCloud": {
        "release": "barman-cloud", "namespace": "cnpg-system",
        "chart": "plugin-barman-cloud", "url": "https://cloudnative-pg.github.io/charts",
        "version": "0.9.0", "values": {"fullnameOverride": "barman-cloud"},
    },
}
assert overlay["enabled"] is True
assert {name for name, recipe in overlay["catalog"].items() if recipe["enabled"]} == set(expected)
for name, item in expected.items():
    recipe = defaults["catalog"][name]
    assert recipe["enabled"] is False
    assert recipe["source"]["chart"] == item["chart"]
    assert recipe["source"]["url"] == item["url"]
    assert recipe["source"]["version"] == item["version"]
    assert recipe["namespace"] == item["namespace"]
    assert recipe["release"] == item["release"]
    assert recipe["values"] == item["values"]

argo_docs = load_docs(sys.argv[3])
argo_apps = [doc for doc in argo_docs if doc["kind"] == "Application"]
assert {doc["metadata"]["name"] for doc in argo_apps} == {
    "demo-argo-cnpg", "demo-argo-barman-cloud",
}
for item in expected.values():
    app = by_name(argo_apps, "Application", f"demo-argo-{item['release']}")
    assert app["spec"]["source"]["repoURL"] == item["url"]
    assert app["spec"]["source"]["chart"] == item["chart"]
    assert app["spec"]["source"]["targetRevision"] == item["version"]
    assert app["spec"]["destination"]["namespace"] == item["namespace"]
    assert app_values(app) == item["values"]

flux_docs = load_docs(sys.argv[4])
for item in expected.values():
    release_name = f"demo-flux-{item['release']}"
    release = by_name(flux_docs, "HelmRelease", release_name)
    repository = by_name(flux_docs, "HelmRepository", f"{release_name}-source")
    assert repository["spec"]["url"] == item["url"]
    assert release["spec"]["chart"]["spec"]["chart"] == item["chart"]
    assert release["spec"]["chart"]["spec"]["version"] == item["version"]
    assert release["spec"]["targetNamespace"] == item["namespace"]
    assert release["spec"]["values"] == item["values"]
    assert release["spec"]["chart"]["spec"]["sourceRef"]["name"] == repository["metadata"]["name"]
assert not any(doc["kind"] in ("Cluster", "ScheduledBackup") for doc in flux_docs)
print("minimal-authentik database controller source assertions passed")
PYEOF

# Optional minimal-authentik overlay carries the Authentik values from the
# former cross-chart bundle (tests/fixtures/bundles/minimal.yaml access
# authentik block: existingSecret authentik-config, external-PostgreSQL
# verify-full env with secretKeyRef password, CA-only postgres-ca volume)
# merged over the catalog.authentik recipe defaults into both controller
# contracts; the single-node overlay additionally sets one replica/no PDB.
minimal_auth="$chart/presets/minimal-authentik.yaml"
minimal_auth_single="$chart/presets/minimal-single-node-authentik.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_auth" -f "$single/topology.yaml" \
  > "$tmp/minimal-auth-argo.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_auth" -f "$mixed/topology.yaml" \
  > "$tmp/minimal-auth-flux.yaml"
helm template platform-apps "$chart" \
  -f "$minimal_auth" -f "$minimal_auth_single" -f "$single/topology.yaml" \
  > "$tmp/minimal-auth-single.yaml"
python3 - "$chart/values.yaml" "$minimal_auth" "$minimal_auth_single" \
    "$tmp/minimal-auth-argo.yaml" "$tmp/minimal-auth-flux.yaml" \
    "$tmp/minimal-auth-single.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml

def load(p):
    return [d for d in yaml.safe_load_all(pathlib.Path(p).read_text()) if d]

def merge(base, update):
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base

def by_name(docs, kind, name):
    found = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]
    assert len(found) == 1, (kind, name, [d["metadata"]["name"] for d in docs])
    return found[0]

def argo_values(app):
    values = app["spec"]["source"]["helm"]["values"]
    return yaml.safe_load(values) if isinstance(values, str) else values

defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
overlay = yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
single_overlay = yaml.safe_load(pathlib.Path(sys.argv[3]).read_text())
assert defaults["catalog"]["authentik"]["enabled"] is False
assert overlay["enabled"] is True and overlay["catalog"]["authentik"]["enabled"] is True
expected = merge(copy.deepcopy(defaults["catalog"]["authentik"]["values"]),
                 overlay["catalog"]["authentik"]["values"])
# Former minimal-bundle invariants, preserved verbatim in the test overlay.
assert expected["authentik"]["existingSecret"]["secretName"] == "authentik-config"
assert expected["postgresql"]["enabled"] is False
assert expected["serviceAccount"]["create"] is False
assert expected["blueprints"]["configMaps"] == ["platform-authentik-applications"]
for component in ("server", "worker"):
    env = {item["name"]: item for item in expected[component]["env"]}
    assert env["AUTHENTIK_POSTGRESQL__HOST"]["value"] == "authentik-db-rw"
    assert env["AUTHENTIK_POSTGRESQL__SSLMODE"]["value"] == "verify-full"
    assert env["AUTHENTIK_POSTGRESQL__SSLROOTCERT"]["value"] == "/postgres-ca/ca.crt"
    password = env["AUTHENTIK_POSTGRESQL__PASSWORD"]
    assert "value" not in password
    assert password["valueFrom"]["secretKeyRef"] == {"name": "authentik-db-app", "key": "password"}
    volume = next(v for v in expected[component]["volumes"] if v["name"] == "postgres-ca")
    assert volume["secret"]["items"] == [{"key": "ca.crt", "path": "ca.crt"}]

def assert_application(app, values):
    assert app["spec"]["source"]["repoURL"] == "https://charts.goauthentik.io"
    assert app["spec"]["source"]["chart"] == "authentik"
    assert app["spec"]["source"]["targetRevision"] == "2026.8.5"
    assert app["spec"]["destination"]["namespace"] == "access"
    assert argo_values(app) == values

argo_docs = load(sys.argv[4])
assert_application(by_name(argo_docs, "Application", "demo-argo-authentik"), expected)
flux_docs = load(sys.argv[5])
release = by_name(flux_docs, "HelmRelease", "demo-flux-authentik")
assert release["spec"]["chart"]["spec"]["chart"] == "authentik"
assert release["spec"]["chart"]["spec"]["version"] == "2026.8.5"
assert release["spec"]["targetNamespace"] == "access"
assert release["spec"]["values"] == expected

single_expected = merge(copy.deepcopy(expected), single_overlay["catalog"]["authentik"]["values"])
for component in ("server", "worker"):
    assert single_expected[component]["replicas"] == 1
    # Helm deep-merges the overlay PDB over recipe defaults, retaining
    # maxUnavailable while disabling the PDB, as the former test fixture did.
    assert single_expected[component]["pdb"]["enabled"] is False
    assert single_expected[component]["env"] == expected[component]["env"]
single_docs = load(sys.argv[6])
assert_application(by_name(single_docs, "Application", "demo-argo-authentik"), single_expected)
print("minimal-authentik overlay assertions passed")
PYEOF

python3 - "$chart/values.yaml" "$tmp/catalog-argo.yaml" "$tmp/catalog-mixed.yaml" \
    "$tmp/single.yaml" "$tmp/mixed.yaml" "$tmp/oci.yaml" <<'PYEOF'
import copy
import json
import pathlib, sys, yaml
import re

root = pathlib.Path.cwd()
defaults = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
local_names = {"security", "tenants", "access", "delivery", "postgresql", "networking"}
recipes = {
    name: recipe
    for name, recipe in defaults["catalog"].items()
    if name not in ("gatewayCrdsGit", "otelCollectorHelmDaemonSet", *local_names)
}
local_paths = {
    "security": "charts/capabilities/security/v0",
    "tenants": "charts/capabilities/tenants/v0",
    "access": "charts/capabilities/access/v0",
    "delivery": "charts/capabilities/delivery/v3",
    "postgresql": "charts/instances/postgresql/v18",
    "networking": "charts/capabilities/networking/v0",
}
for name, path in local_paths.items():
    recipe = defaults["catalog"][name]
    assert recipe["enabled"] is False, name
    assert recipe["source"]["type"] == "git-helm", name
    assert recipe["source"]["url"] == "" and recipe["source"]["revision"] == "", name
    assert recipe["source"]["path"] == path, name
    assert recipe["values"] == {}, name
# Valkey recipe in defaults has empty secret refs; use fixture refs for render comparison.
if "valkey" in recipes:
    recipes["valkey"]["values"]["auth"]["usersExistingSecret"] = "fixture-valkey-users"
    recipes["valkey"]["values"]["sentinel"]["existingSecret"] = "fixture-valkey-sentinel"
# Authentik recipe defaults have an empty existingSecret name; the enabled
# render above uses a fixture Secret reference (never an inline secret).
if "authentik" in recipes:
    recipes["authentik"]["values"]["authentik"]["existingSecret"]["secretName"] = "fixture-authentik"
# ExternalDNS recipe defaults carry no domainFilters (the validator requires
# an explicit filter when enabled); the enabled render above uses a fixture
# domain filter, never a wildcard.
if "externalDns" in recipes:
    recipes["externalDns"]["values"]["domainFilters"] = ["example.invalid"]
catalog_argo = list(yaml.safe_load_all(pathlib.Path(sys.argv[2]).read_text()))
catalog_mixed = list(yaml.safe_load_all(pathlib.Path(sys.argv[3]).read_text()))
single = list(yaml.safe_load_all(pathlib.Path(sys.argv[4]).read_text()))
mixed = list(yaml.safe_load_all(pathlib.Path(sys.argv[5]).read_text()))
oci = list(yaml.safe_load_all(pathlib.Path(sys.argv[6]).read_text()))


def by_kind(docs, kind):
    return [doc for doc in docs if doc and doc["kind"] == kind]


def by_name(docs, name):
    found = [doc for doc in docs if doc and doc["metadata"]["name"] == name]
    assert len(found) == 1, (name, [doc["metadata"]["name"] for doc in docs if doc])
    return found[0]


def different_paths(left, right, path="values"):
    if isinstance(left, dict) and isinstance(right, dict):
        paths = []
        for key in left.keys() | right.keys():
            if key not in left or key not in right:
                paths.append(f"{path}.{key}")
            else:
                paths.extend(different_paths(left[key], right[key], f"{path}.{key}"))
        return paths
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return [f"{path}[length]"]
        return [item for index, (a, b) in enumerate(zip(left, right)) for item in different_paths(a, b, f"{path}[{index}]")]
    return [] if left == right else [f"{path} ({type(left).__name__}/{type(right).__name__})"]


# Every remaining HTTP dependency from active capability charts is mapped
# one-to-one from Chart.yaml + Chart.lock and its exact dependency-alias values.
# Former dependency wrappers and other separately packaged sources are checked
# against their exact catalog pins below.
approved = {
    (item["repository"].rstrip("/"), item["name"])
    for item in json.loads((root / "ci" / "approved-chart-sources.json").read_text())
}
expected = {}
for chart_path in sorted((root / "charts" / "capabilities").glob("*/*/Chart.yaml")):
    chart = yaml.safe_load(chart_path.read_text())
    dependencies = chart.get("dependencies", [])
    if not dependencies:
        continue
    capability_values = yaml.safe_load((chart_path.parent / "values.yaml").read_text())
    lock = yaml.safe_load((chart_path.parent / "Chart.lock").read_text())
    for dependency in dependencies:
        repository = dependency["repository"]
        if not repository.startswith("https://"):
            continue
        key = (dependency["name"], repository, dependency["version"])
        assert key not in expected, key
        matches = [
            item for item in lock["dependencies"]
            if item["name"] == dependency["name"]
            and item["repository"] == repository
            and item["version"] == dependency["version"]
        ]
        assert len(matches) == 1, (chart["name"], dependency)
        assert (repository.rstrip("/"), dependency["name"]) in approved, key
        alias = dependency.get("alias", dependency["name"])
        expected[key] = capability_values.get(alias, {})

# Valkey is a standalone recipe in platform-apps (migrated from retired cache capability).
valkey_values = yaml.safe_load((root / "charts" / "compositions" / "platform-apps" / "0" / "1" / "values.yaml").read_text())
valkey_recipe = valkey_values["catalog"]["valkey"]
valkey_source = valkey_recipe["source"]
valkey_key = (valkey_source["chart"], valkey_source["url"], valkey_source["version"])
assert valkey_key not in expected
assert (valkey_source["url"].rstrip("/"), valkey_source["chart"]) in approved
# Use test fixture secret refs to match the enabled recipe in catalog-enabled.yaml
valkey_expected_values = copy.deepcopy(valkey_recipe["values"])
valkey_expected_values["auth"]["usersExistingSecret"] = "fixture-valkey-users"
valkey_expected_values["sentinel"]["existingSecret"] = "fixture-valkey-sentinel"
# Use fixture secret refs to match the enabled recipe in catalog-enabled.yaml and recipes dict.
expected[valkey_key] = valkey_expected_values

# Velero is a standalone recipe in platform-apps (migrated from the backup
# capability chart subchart dependency).
velero_values = yaml.safe_load((root / "charts" / "compositions" / "platform-apps" / "0" / "1" / "values.yaml").read_text())
velero_recipe = velero_values["catalog"]["velero"]
velero_source = velero_recipe["source"]
velero_key = (velero_source["chart"], velero_source["url"], velero_source["version"])
assert velero_key not in expected
assert (velero_source["url"].rstrip("/"), velero_source["chart"]) in approved
# Velero keeps its former recipe values (a Secret reference, not inline secrets).
expected[velero_key] = velero_recipe["values"]

# Argo CD/Rollouts/Workflows/Flux (narrowed delivery), metrics-server/VPA/KEDA
# (narrowed autoscaling), the Rook Ceph operator/cluster (narrowed storage),
# NATS/Strimzi (retired messaging capability), Authentik/OAuth2 Proxy
# (narrowed access), Cilium/ExternalDNS (narrowed networking), Kyverno/Trivy
# Operator (narrowed security), Sealed Secrets/ESO/OpenBao (narrowed secrets), Tailscale
# (retired connectivity capability), ClickStack/OpenTelemetry operators
# (narrowed observability) and database controllers are standalone
# platform-apps recipes. Derive their expected
# sources and values from chart-owned recipes instead of local subcharts.
# Generic metrics-server, VPA and KEDA recipes carry no explicit values and
# must not adopt generic upstream chart defaults. Recommendation-only VPA
# values live only in presets/minimal-vpa-recommender.yaml (above).
for minimal_name in ("metricsServer", "vpa", "keda"):
    assert recipes[minimal_name]["values"] == {}, minimal_name

for standalone_name in (
    "argoCd", "argoRollouts", "argoWorkflows", "flux", "harbor",
    "metricsServer", "vpa", "keda", "rookOperator", "rookCluster",
    "nats", "strimziKafkaOperator", "authentik", "oauth2Proxy",
    "cilium", "externalDns", "kyverno", "trivyOperator",
    "sealedSecrets", "externalSecrets", "openbao",
    "tailscaleOperator",
    "clickstackOperators", "opentelemetryOperator",
    "barmanCloud", "cloudnativePg", "clickhouseOperator", "perconaMongo", "perconaMysql",
):
    standalone_source = recipes[standalone_name]["source"]
    standalone_key = (standalone_source["chart"], standalone_source["url"], standalone_source["version"])
    assert standalone_key not in expected, standalone_name
    assert (standalone_source["url"].rstrip("/"), standalone_source["chart"]) in approved, standalone_name
    expected[standalone_key] = recipes[standalone_name]["values"]

database_controller_pins = {
    "barmanCloud": (
        "plugin-barman-cloud", "https://cloudnative-pg.github.io/charts", "0.9.0",
        "cnpg-system", "barman-cloud", {"fullnameOverride": "barman-cloud"},
    ),
    "cloudnativePg": (
        "cloudnative-pg", "https://cloudnative-pg.github.io/charts", "0.29.2",
        "cnpg-system", "cnpg", {
            "fullnameOverride": "cnpg",
            "config": {"clusterWide": True},
            "monitoring": {"podMonitorEnabled": False},
        },
    ),
    "clickhouseOperator": (
        "altinity-clickhouse-operator", "https://helm.altinity.com", "0.27.4",
        "clickhouse-system", "clickhouse-operator", {},
    ),
    "perconaMongo": (
        "psmdb-operator", "https://percona.github.io/percona-helm-charts/", "1.23.2",
        "percona-mongo-operator", "psmdb-operator", {},
    ),
    "perconaMysql": (
        "pxc-operator", "https://percona.github.io/percona-helm-charts/", "1.20.1",
        "percona-mysql-operator", "pxc-operator", {},
    ),
}
for name, (chart_name, url, version, namespace, release, values) in database_controller_pins.items():
    recipe = recipes[name]
    assert recipe["source"] == {
        "type": "helm", "repositoryType": "http", "url": url,
        "chart": chart_name, "version": version,
    }, name
    assert (recipe["namespace"], recipe["release"], recipe["values"]) == (
        namespace, release, values,
    ), name

observability_operator_pins = {
    "clickstackOperators": (
        "clickstack-operators", "https://clickhouse.github.io/ClickStack-helm-charts", "1.1.1",
        "observability", "clickstack-operators", {},
    ),
    "opentelemetryOperator": (
        "opentelemetry-operator", "https://open-telemetry.github.io/opentelemetry-helm-charts", "0.129.2",
        "observability", "opentelemetry-operator", {
            "manager": {"createRbacPermissions": False},
            "admissionWebhooks": {
                "certManager": {"enabled": True},
                "autoGenerateCert": {"enabled": False},
            },
        },
    ),
}
for name, (chart_name, url, version, namespace, release, values) in observability_operator_pins.items():
    recipe = recipes[name]
    assert recipe["source"] == {
        "type": "helm", "repositoryType": "http", "url": url,
        "chart": chart_name, "version": version,
    }, name
    assert (recipe["namespace"], recipe["release"], recipe["values"]) == (
        namespace, release, values,
    ), name

# ClickStack's old dependency map uses null tombstones for secret inputs. Helm
# removes nulls while coalescing this chart's own values, so the existing object
# contract cannot preserve the downstream deletion semantics; keep it in the
# capability chart until the contract has an explicit null-preserving form.
clickstack_key = ("clickstack", "https://clickhouse.github.io/ClickStack-helm-charts", "3.8.0")
assert clickstack_key in expected
assert any(value is None for value in expected.pop(clickstack_key)["clickstack"]["secrets"].values())

actual = {}
for recipe_name, recipe in recipes.items():
    assert recipe["enabled"] is False, recipe_name
    source = recipe["source"]
    assert source["type"] == "helm" and source["repositoryType"] == "http", recipe_name
    assert source["url"].startswith("https://"), (recipe_name, source)
    assert re.fullmatch(r"\d+\.\d+\.\d+", source["version"]), (recipe_name, source)
    key = (source["chart"], source["url"], source["version"])
    assert key not in actual, key
    actual[key] = recipe

assert len(recipes) == 31
assert set(actual) == set(expected), (set(expected) - set(actual), set(actual) - set(expected))
for key, expected_values in expected.items():
    recipe = actual[key]
    assert recipe["values"] == expected_values, key

secret_value_keys = {
    "clientsecret", "secret_key", "password", "api_key", "hyperdx_api_key",
    "clickhouse_password", "clickhouse_app_password", "mongodb_password", "otlp_auth_token",
}

def assert_no_secret_literals(value, path="values"):
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in secret_value_keys:
                assert child in (None, ""), f"{path}.{key} must remain empty/null or use a Secret reference"
            else:
                assert_no_secret_literals(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_no_secret_literals(child, f"{path}[{index}]")

for key, recipe in actual.items():
    assert_no_secret_literals(recipe["values"], key[0])

argo_apps = by_kind(catalog_argo, "Application")
expected_argo_names = {f"demo-argo-{recipe['release']}" for recipe in recipes.values()}
assert {item["metadata"]["name"] for item in argo_apps} == expected_argo_names
for recipe in recipes.values():
    app = by_name(argo_apps, f"demo-argo-{recipe['release']}")
    source = recipe["source"]
    assert app["spec"]["source"]["repoURL"] == source["url"]
    assert app["spec"]["source"]["chart"] == source["chart"]
    assert app["spec"]["source"]["targetRevision"] == source["version"]
    assert app["spec"]["destination"]["namespace"] == recipe["namespace"]
    rendered_values = yaml.safe_load(app["spec"]["source"]["helm"]["values"])
    assert rendered_values == recipe["values"], (recipe["name"], different_paths(recipe["values"], rendered_values))

flux_releases = by_kind(catalog_mixed, "HelmRelease")
flux_repositories = by_kind(catalog_mixed, "HelmRepository")
expected_flux_names = {f"demo-flux-{recipe['release']}" for recipe in recipes.values()}
assert {item["metadata"]["name"] for item in flux_releases} == expected_flux_names
assert {item["metadata"]["name"] for item in flux_repositories} == {
    f"{name}-source" for name in expected_flux_names
}
for recipe in recipes.values():
    release = by_name(flux_releases, f"demo-flux-{recipe['release']}")
    source = recipe["source"]
    assert release["spec"]["chart"]["spec"]["chart"] == source["chart"]
    assert release["spec"]["chart"]["spec"]["version"] == source["version"]
    assert release["spec"]["targetNamespace"] == recipe["namespace"]
    assert release["spec"]["values"] == recipe["values"]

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

print("platform-apps source inventory, disabled local chart recipes, Argo/Flux, exact-pin, and no-prune assertions passed")
PYEOF

# Selection marshalling must preserve application order and quoted string
# scalar types through the helper's YAML round trip and controller templates.
python3 - "$single/applications.yaml" "$tmp/selection-roundtrip.yaml" <<'PYEOF'
import copy, pathlib, sys, yaml
values = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
first = values["applications"]["demo-argo"][0]
apps = [first, copy.deepcopy(first)]
for app, name, sentinel in zip(apps, ("first", "second"), ("yes", "on")):
    app["name"] = name
    app["release"] = name
    app["values"] = {"sentinel": sentinel, "stringTrue": "true", "leadingZero": "0123"}
values["applications"]["demo-argo"] = apps
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(values, sort_keys=False))
PYEOF
helm template platform-apps "$chart" -f "$preset" -f "$single/topology.yaml" \
  -f "$tmp/selection-roundtrip.yaml" > "$tmp/selection-roundtrip.yaml.out"
python3 - "$tmp/selection-roundtrip.yaml.out" <<'PYEOF'
import pathlib, sys, yaml
docs = [doc for doc in yaml.safe_load_all(pathlib.Path(sys.argv[1]).read_text()) if doc]
apps = [doc for doc in docs if doc["kind"] == "Application"
        and doc["metadata"]["name"] in ("demo-argo-first", "demo-argo-second")]
assert [doc["metadata"]["name"] for doc in apps] == ["demo-argo-first", "demo-argo-second"]
for doc, sentinel in zip(apps, ("yes", "on")):
    values = yaml.safe_load(doc["spec"]["source"]["helm"]["values"])
    for key, expected in (("sentinel", sentinel), ("stringTrue", "true"), ("leadingZero", "0123")):
        assert values[key] == expected and isinstance(values[key], str), (key, values[key], type(values[key]))
print("selection round-trip preserves application order and string scalar types")
PYEOF
echo "platform-apps chart smoke passed (passive defaults, local catalog contracts, pinned source inventory, Argo/Flux resources, exact pins, OCI digest source, invalid pin rejection, VPA, Authentik database, and secure baseline)"
