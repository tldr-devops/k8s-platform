# Documentation requirements

## Target

Organize public documentation by user goal: preview offline, try a disposable platform, use an existing cluster, deploy a workload, add a service, select delivery, operate and recover. Start with the [project README](../README.md), [catalog](../docs/catalog.md) and [scenario registry](03-user-scenarios.md). Separate user guides, chart-specific reference, and contributor internals. A consumer should not need templates, build scripts, ADRs or test fixtures to complete a documented path (FR-27).

Each supported guide must label tested versions and topology, prerequisites and permissions, minimal inputs and replacements, the safe action sequence, expected observations, common failures, rollback or removal and remaining limits. Stateful guides must identify data owner, retention, backup and tested restore boundaries. Reference examples must use public versioned interfaces and verified pins, declare required substitutions and expected cost/footprint where known, and avoid real endpoints or credentials. They do not own an independent dependency catalog or imply production readiness.

## Evidence and acceptance

Current chart READMEs and examples are package-scoped; generator and composition synthetic examples are not runnable quickstarts, and test fixtures are not consumer profiles. Label assets as render-only, runnable on an explicitly tested target, or planned. A runnable label requires a repeatable scenario-specific execution record, including safe cleanup; a render-only check must not imply live success. Accept a guide when a new user can follow it on the claimed target, verify the expected outcome, and recover or remove it without using repository internals. Verify links, scenario IDs, inputs against the selected chart version, and evidence scope as part of the same review. See [testing and acceptance](11-testing-and-acceptance.md).
