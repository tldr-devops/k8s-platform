#!/usr/bin/env python3
"""Refresh/check pinned CRDs at build time; never deploys to a cluster."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import yaml
from chart_paths import resolve_chart

NETWORKING = resolve_chart("networking")
GATEWAY_CHART = resolve_chart("gateway-crds")
GATEWAY_FILES = GATEWAY_CHART / "files"
GATEWAY_API_SOURCE = GATEWAY_CHART / "sources/gateway-api"
ENVOY_SOURCE = GATEWAY_CHART / "sources/envoy-gateway"
def sha(data):
    return hashlib.sha256(data).hexdigest()
def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()
def check():
    meta = json.loads((GATEWAY_API_SOURCE / "source.json").read_text())
    data = (GATEWAY_FILES / "standard-install.yaml").read_bytes()
    assert sha(data) == meta["sha256"], "Gateway API hash mismatch"
    docs = [d for d in yaml.safe_load_all(data) if d]
    assert all(d["kind"] in {"CustomResourceDefinition", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"} for d in docs)
    assert all(d["metadata"]["annotations"]["gateway.networking.k8s.io/bundle-version"] == meta["version"] for d in docs), "Gateway API pin changed: refresh CRDs"
    em = json.loads((ENVOY_SOURCE / "source.json").read_text())
    deps = yaml.safe_load((NETWORKING / "Chart.yaml").read_text())["dependencies"]
    pin = next(d["version"] for d in deps if d["name"] == "gateway-helm")
    assert pin == em["version"], "Envoy chart changed: refresh CRDs"
    for entry in em["files"]:
        assert sha((GATEWAY_FILES / entry["file"]).read_bytes()) == entry["sha256"], entry["file"]
    print("Pinned Gateway API / Envoy CRDs verified")
def update():
    meta = json.loads((GATEWAY_API_SOURCE / "source.json").read_text())
    version = meta["version"]
    assert version.startswith("v") and all(x.isdigit() for x in version[1:].split(".")), "Invalid version"
    url = f"https://github.com/kubernetes-sigs/gateway-api/releases/download/{version}/standard-install.yaml"
    data = fetch(url)
    (GATEWAY_FILES / "standard-install.yaml").write_bytes(data)
    (GATEWAY_API_SOURCE / "LICENSE").write_bytes(fetch(f"https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/{version}/LICENSE"))
    meta.update(url=url, sha256=sha(data))
    (GATEWAY_API_SOURCE / "source.json").write_text(json.dumps(meta, indent=2) + "\n")
    deps = yaml.safe_load((NETWORKING / "Chart.yaml").read_text())["dependencies"]
    dep = next(d for d in deps if d["name"] == "gateway-helm")
    assert dep["repository"] == "oci://docker.io/envoyproxy", "Review changed Envoy source"
    if not shutil.which("helm"):
        raise SystemExit("Helm is required")
    with tempfile.TemporaryDirectory(prefix="platform-vendor-") as temporary:
        subprocess.run(["helm", "pull", dep["repository"] + "/gateway-helm", "--version", dep["version"], "--destination", temporary], check=True)
        package = next(Path(temporary).glob("*.tgz"))
        entries = []
        with tarfile.open(package) as archive:
            for member in archive.getmembers():
                if member.name.startswith("gateway-helm/charts/crds/crds/generated/") and member.name.endswith(".yaml"):
                    data = archive.extractfile(member).read()
                    name = Path(member.name).name
                    (GATEWAY_FILES / name).write_bytes(data)
                    entries.append({"file": name, "sha256": sha(data)})
        assert entries, "No Envoy CRDs found"
        keep = {x["file"] for x in entries}
        for stale in GATEWAY_FILES.glob("gateway.envoyproxy.io_*.yaml"):
            if stale.name not in keep:
                stale.unlink()
        (ENVOY_SOURCE / "LICENSE").write_bytes(fetch(f"https://raw.githubusercontent.com/envoyproxy/gateway/v{dep['version']}/LICENSE"))
        (ENVOY_SOURCE / "source.json").write_text(json.dumps({"source": dep["repository"] + "/gateway-helm", "version": dep["version"], "packageSha256": sha(package.read_bytes()), "files": entries}, indent=2) + "\n")
    check()
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    check() if args.check else update()
