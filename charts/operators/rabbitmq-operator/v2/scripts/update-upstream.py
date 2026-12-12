#!/usr/bin/env python3
"""Refresh/check pinned official RabbitMQ manifests; requires PyYAML.

Renovate edits upstream.yaml's version. Run this script in that PR, review the
RBAC/CRD diff, then commit generated files. --check is offline and fails on stale
generated files; --verify-download additionally verifies the recorded upstream
SHA256. This script never connects to Kubernetes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--verify-download", action="store_true")
    args = parser.parse_args()
    lock = yaml.safe_load((ROOT / "upstream.yaml").read_text())
    version = lock["version"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise SystemExit("Expected a stable vMAJOR.MINOR.PATCH upstream version")
    generated = (ROOT / "files/upstream-version.txt").read_text().strip()
    docs = json.loads((ROOT / "files/upstream.json").read_text())
    deployment = next(d for d in docs if d["kind"] == "Deployment")
    image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
    chart = yaml.safe_load((ROOT / "Chart.yaml").read_text())
    if args.check:
        if generated != version or chart["appVersion"] != version[1:] or not image.endswith(":" + version[1:]):
            raise SystemExit("Vendored RabbitMQ source is stale; run update-upstream.py and commit its output")
        if not args.verify_download:
            print("RabbitMQ vendored version, chart appVersion and operator image agree")
            return 0
    url = f"https://github.com/rabbitmq/cluster-operator/releases/download/{version}/cluster-operator.yml"
    with urllib.request.urlopen(url, timeout=60) as response:
        raw = response.read()
    sha = hashlib.sha256(raw).hexdigest()
    fresh = [d for d in yaml.safe_load_all(raw) if d and d["kind"] != "Namespace"]
    if args.check:
        if sha != lock["sha256"] or fresh != docs:
            raise SystemExit("Downloaded RabbitMQ manifest does not match the recorded source hash/content")
        print("Upstream RabbitMQ manifest hash and vendored content verified")
        return 0
    (ROOT / "files/upstream.json").write_text(json.dumps(fresh, indent=2) + "\n")
    (ROOT / "files/upstream-version.txt").write_text(version + "\n")
    # Retain comments, especially the Renovate marker, and replace only the digest.
    lock_text = (ROOT / "upstream.yaml").read_text()
    lock_text = re.sub(r"(?m)^sha256: .*", "sha256: " + sha, lock_text)
    (ROOT / "upstream.yaml").write_text(lock_text)
    chart_text = (ROOT / "Chart.yaml").read_text()
    chart_text = re.sub(r"(?m)^appVersion: .*", "appVersion: " + version[1:], chart_text)
    (ROOT / "Chart.yaml").write_text(chart_text)
    print(f"Refreshed {version}; review CRD/RBAC changes and bump the wrapper chart version before publishing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
