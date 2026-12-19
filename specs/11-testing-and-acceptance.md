# Testing and acceptance

Use the [scenario registry](03-user-scenarios.md) and [portability requirements](07-portability-and-compatibility.md) as test inputs, not pass records. Test at the smallest level that can substantiate each claim; passing a lower level does not pass a higher one.

| Evidence dimension | Acceptance | Current source or gap |
| --- | --- | --- |
| Static/contract | Check IDs, references, schemas, pins, scope and negative input rejection. | [Contract tests](../tests/test_contract.py) and [CI guide](../ci/README.md). |
| Render | Compare intended objects, defaults, overrides, owners and explicit failures. | [Offline render suite](../tests/render.py), composition and generator smoke definitions. |
| API/admission | Validate the actual API versions, CRDs and admission scope; record exclusions. | [Envtest runner](../tests/envtest/run.sh) and workflow definitions; no controller readiness implied. |
| Runtime/integration | Confirm health, service transactions, intended/denied access, reconciliation and target isolation. | [CI definition](../.github/workflows/ci.yaml) covers selected cases; a definition is not an execution result. |
| Upgrade/recovery | Exercise exact transitions, rollback or clean-target restore and data integrity. | Provider-specific; proposed qualification gates in [lifecycle](09-lifecycle-and-recovery.md). |

For each claim record FR/PR/US/PORT scope, check or workflow ID, exact commit and artifacts, tool/target versions and topology, fixture, expected result, outcome (`passed`, `failed`, `skipped`, `not run`), pertinent sanitized evidence and limitations. Report local, hosted and live evidence independently. Required skips, exclusions and failures block the scoped claim until resolved or explicitly accepted as a narrower scope. Do not classify a production installation on disposable-environment evidence alone. Use [implementation progress](implementation/progress.md) for observed local outcomes.
