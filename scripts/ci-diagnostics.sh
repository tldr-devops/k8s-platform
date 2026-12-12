#!/usr/bin/env bash
set -uo pipefail
context="${1:?pass the disposable kind context}"
[[ "$context" == kind-platform-ci ]] || exit 1
mkdir -p build/diagnostics
# Deliberately omit Secrets, kubeconfig, Helm values and Pod YAML/environment.
kubectl --context "$context" get nodes -o wide > build/diagnostics/nodes.txt 2>&1 || true
kubectl --context "$context" get pods,deployments,statefulsets,pvc,svc -A -o wide > build/diagnostics/workloads.txt 2>&1 || true
kubectl --context "$context" get events -A --sort-by=.lastTimestamp > build/diagnostics/events.txt 2>&1 || true
kubectl --context "$context" get clusters.postgresql.cnpg.io -A -o wide > build/diagnostics/postgresql.txt 2>&1 || true
