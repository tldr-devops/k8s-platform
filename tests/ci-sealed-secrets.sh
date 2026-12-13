#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ctx=kind-platform-ci
ns=platform-ci-secrets
chart_path=$(python3 scripts/chart_paths.py secrets)
# Never run against any other cluster. Fixtures contain no real credentials.
[[ "$(kubectl config current-context)" == "$ctx" ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Keep the direct controller bootstrap pinned to the existing platform-apps
# recipe and verify the fetched chart archive against the official Bitnami
# Helm index checksum; review the pin and checksum together on update.
sealed_chart=sealed-secrets
sealed_chart_version=2.22.0
sealed_chart_repository=https://bitnami.github.io/sealed-secrets
sealed_chart_sha256=1ed23bb224652aa6c8477979d4bddccd207205b27b12b120f62f360890c80606
python3 - "$tmp/sealed-controller-values.yaml" <<'PY'
import json,sys,yaml
from pathlib import Path

recipe=yaml.safe_load(Path('charts/compositions/platform-apps/0/1/values.yaml').read_text())['catalog']['sealedSecrets']
source=recipe['source']
assert recipe['enabled'] is False
assert source == {
    'type':'helm', 'repositoryType':'http', 'url':'https://bitnami.github.io/sealed-secrets',
    'chart':'sealed-secrets', 'version':'2.22.0',
}
approved=json.loads(Path('ci/approved-chart-sources.json').read_text())
assert {'repository':source['url'],'name':source['chart']} in approved
assert recipe['values'] == {'fullnameOverride':'sealed-secrets','createController':True}
with open(sys.argv[1],'w') as out:
    yaml.safe_dump(recipe['values'],out,sort_keys=False)
PY
# Pinned official amd64 CLI and upstream SHA-256. Review both together on update.
version=0.41.2
asset="kubeseal-${version}-linux-amd64.tar.gz"
# The release metadata contains the server-recorded asset digest. Fail closed if absent.
sha=$(curl --fail --silent --show-error --location "https://api.github.com/repos/bitnami/sealed-secrets/releases/tags/v${version}" | python3 -c 'import sys,json,re; a=next(x for x in json.load(sys.stdin)["assets"] if x["name"]==sys.argv[1]); d=a.get("digest", ""); assert re.fullmatch(r"sha256:[a-f0-9]{64}",d);print(d.split(":")[1])' "$asset")
curl --fail --silent --show-error --location "https://github.com/bitnami/sealed-secrets/releases/download/v${version}/${asset}" -o "$tmp/$asset"
printf '%s  %s\n' "$sha" "$tmp/$asset" | sha256sum --check --status
tar -xzf "$tmp/$asset" -C "$tmp" kubeseal
helm pull --repo "$sealed_chart_repository" "$sealed_chart" --version "$sealed_chart_version" --destination "$tmp"
printf '%s  %s\n' "$sealed_chart_sha256" "$tmp/${sealed_chart}-${sealed_chart_version}.tgz" | sha256sum --check --status
helm upgrade --install sealed-controller "$tmp/${sealed_chart}-${sealed_chart_version}.tgz" --kube-context "$ctx" -n "$ns" --create-namespace -f "$tmp/sealed-controller-values.yaml" --wait --timeout 8m
kubectl --context "$ctx" wait --for=condition=Established crd/sealedsecrets.bitnami.com --timeout=120s
kubectl --context "$ctx" -n "$ns" rollout status deployment/sealed-secrets --timeout=180s
kubectl --context "$ctx" -n "$ns" create secret generic ci-sealed --from-literal=probe=disposable-test-value --dry-run=client -o json | "$tmp/kubeseal" --context "$ctx" --controller-name sealed-secrets --controller-namespace "$ns" --scope strict --format json > "$tmp/sealed.json"
python3 - "$tmp/sealed.json" "$tmp/values.yaml" "$ns" <<'PY2'
import json,sys,yaml
sealed=json.load(open(sys.argv[1]))
assert sealed['metadata']['namespace']==sys.argv[3]
with open(sys.argv[2],'w') as out:yaml.safe_dump({'sealedSecretResources':{'ci-sealed':{'namespace':sys.argv[3],'encryptedData':sealed['spec']['encryptedData']}}},out)
PY2
helm upgrade --install sealed-fixture "$chart_path" --kube-context "$ctx" -n "$ns" -f "$tmp/values.yaml" --wait --timeout 3m
kubectl --context "$ctx" -n "$ns" wait --for=condition=Synced sealedsecret/ci-sealed --timeout=120s
[[ "$(kubectl --context "$ctx" -n "$ns" get secret ci-sealed -o jsonpath='{.data.probe}' | base64 -d)" == disposable-test-value ]]
echo 'Sealed Secrets strict-scope Helm resource successfully decrypted by controller.'
