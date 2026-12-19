# Configuration and inheritance

## Current contract

The [settings guide](../docs/settings.md) describes the canonical packaged shared values/schema in `gitops-repo` and their chart-specific projections. `platform-apps` applies chart/cluster `global`, namespace and unit partial overlays, explicit supported component projections, then existing application `values`. Empty scheduling `nodeSelector: {}` and `tolerations: []` clear inherited values; absence inherits. Standalone charts consume only their documented fields and keep native values behavior. Third-party charts do not receive arbitrary platform settings. Generated cluster defaults are editable delivery inputs, not a second canonical schema.

## Target contract and ownership

The [Application Contract](04-application-contract.md#resolution-and-validation) defines the opt-in precedence and merge semantics. Platform maintainers own versioned field definitions and projections; operators own environment policy, bindings and allowed overrides; workload owners own portable base intent. Mandatory policy is checked after merge, not overridden by higher precedence. Keep environment differences in independently reviewable inputs, provider options scoped to the selected implementation, and secret payloads outside values. Do not silently reinterpret legacy standalone or composition inputs.

## Evidence and acceptance

[`test_contract.py`](../tests/test_contract.py) and the [composition smoke suite](../tests/ci-platform-apps.sh) are current checks for projections and scoped resolution, not evidence of a universal merger. Accept the new path only when fixtures prove inheritance, omission, replacement/clearing, policy rejection, deterministic output and unchanged legacy renders for equivalent existing inputs; compare effective workload intent across both GitOps adapters. See FR-03, FR-24 and FR-26.
