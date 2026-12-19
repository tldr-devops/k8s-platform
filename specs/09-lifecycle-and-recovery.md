# Lifecycle and recovery

The [lifecycle guide](../docs/lifecycle.md) and provider READMEs describe current procedures and constraints. The gates below are acceptance targets (FR-05, FR-25, FR-32, FR-33; PR-12, PR-13, PR-14, PR-17, PR-18, PR-20); they are not results.

| Gate | Required control | Acceptance evidence |
| --- | --- | --- |
| Install | Verify infrastructure and namespaces; establish CRDs and controller readiness before instances; bind app after service readiness. | Stage-by-stage inventory and service transaction. |
| Upgrade | Review pins, APIs, hooks, rendered ownership, selectors, claims and irreversible schema changes. Rehearse exact old/new versions and stage promotion. | Health and data checks at both versions, plus tested rollback or provider restore. Stop if the recovery path is unknown. |
| Backup | Identify data, metadata, keys/access, consistency method, destination and approved retention. | Record backup identity/completion, verify integrity and access; replicas and retained claims do not count as backups. |
| Restore | Recover dependencies and provider data in documented order into an isolated clean target. | Read/write or equivalent integrity test and observed outcome against consumer-approved RPO/RTO. |
| Migrate | Confirm format and version compatibility; rehearse state copy/restore, fence writes and verify before cutover. Retain source/backup until approved. | Compare integrity and service semantics and demonstrate fallback without overlapping writers. |
| Remove | Review owner graph, finalizers, pruning, PVC/reclaim settings and external references. Retain data by default; require separate destructive approval. | Demonstrate that app removal preserves readable retained data and does not delete external resources. |

Platform maintainers document supported transitions and limits; consumer operators own execution, backups, observations and approvals. Roll back configuration only if compatible with current state; do not assume configuration rollback reverses a migration. No forced upgrades, automated state handoff or persistent-resource pruning guarantee is introduced.
