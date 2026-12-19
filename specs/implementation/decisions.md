# PHASE 00 — Decisions

## D-01: Do not rerun `make validate`

Decision: `make validate` was already executed by the coordinator (147 total, 145 passed, 2 DNS skipped; sync-common/Gateway passed). This session did not rerun it.
Rationale: Avoid duplicate work; results already recorded and verified.
Scope: Local validation only; no production impact.

## D-02: Defer `make build` / `make render`

Decision: `make build` and `make render` were not executed.
Rationale: `make build` performs `helm repo add` (network access) and `helm dependency build`; the safe-environment condition was not confirmed. `tests/render.py` (offline render) was run instead and passed.
Scope: Phase 00 local checks; conditional on safe environment per TASK-00.03.

## D-03: Do not install missing host tools

Decision: kubectl, kind, kustomize were not installed.
Rationale: No host installation without explicit user approval. These tools are optional for Phase 00 read-only checks.
Scope: Tool availability assessment only.

## D-04: Do not delete or alter tmpcharts archives

Decision: The six untracked tmpcharts `.tgz` archives were left untouched.
Rationale: Origin and safety not yet confirmed; TASK-00.04 requires confirmation before deletion. No index changes permitted.
Scope: Baseline preservation.

## D-05: No Chart.lock regeneration or commit proposed without user authorization

Decision: The 7 Chart.lock differences vs HEAD were observed but not treated as proof of staleness. No `make lock` run, no regeneration, and no commit proposed.
Rationale: `check-locks.sh` exit 1 is an expected dirty-tree gate; it does not by itself establish staleness or a regeneration requirement. Any lock change requires explicit user authorization.
Scope: Lock disposition pending user decision.

## D-06: No secret values exposed

Decision: No secret values, credentials, tokens, or PII were read, logged, or committed.
Rationale: security-core secrets guardrail; tmpcharts archive listings contain only file names, no contents.
