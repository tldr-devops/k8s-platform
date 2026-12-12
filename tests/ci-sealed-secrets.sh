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
# Pinned official amd64 CLI and upstream SHA-256. Review both together on update.
version=0.41.2
asset="kubeseal-${version}-linux-amd64.tar.gz"
# The release metadata contains the server-recorded asset digest. Fail closed if absent.
sha=$(curl --fail --silent --show-error --location "https://api.github.com/repos/bitnami/sealed-secrets/releases/tags/v${version}" | python3 -c 'import sys,json,re; a=next(x for x in json.load(sys.stdin)["assets"] if x["name"]==sys.argv[1]); d=a.get("digest", ""); assert re.fullmatch(r"sha256:[a-f0-9]{64}",d);print(d.split(":")[1])' "$asset")
curl --fail --silent --show-error --location "https://github.com/bitnami/sealed-secrets/releases/download/v${version}/${asset}" -o "$tmp/$asset"
printf '%s  %s\n' "$sha" "$tmp/$asset" | sha256sum --check --status
tar -xzf "$tmp/$asset" -C "$tmp" kubeseal
helm upgrade --install sealed-controller "$chart_path" --kube-context "$ctx" -n "$ns" --create-namespace --set features.sealedSecrets.enabled=true --wait --timeout 8m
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
