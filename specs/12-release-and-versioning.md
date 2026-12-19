# Release and versioning

## Current source contract

The [release guide](../docs/release-and-security-updates.md) documents independent chart SemVer, package identity, local dependency propagation, `platform-apps` release lines and OCI publication. Chart source path, `appVersion`, chart name/version and deployed release identity are different things. The [publisher definition](../.github/workflows/chart-publish.yaml) verifies candidate inputs and builds/packages once; it records archive SHA-256 separately from the OCI manifest digest. A tracked `Chart.lock` records resolution metadata, not dependency archive or image integrity. These are source properties, not proof of any remote run, published tag or registry immutability.

## Acceptance and compatibility

1. Classify consumer-visible changes using schema, default render, resource identity and upgrade behavior, not upstream version alone. Keep compatible fixes/additions narrow; version breaking contracts with migration guidance. Preserve legacy values unless a reviewed transition explicitly changes them. Propagate changed local pins and review real regenerated locks with affected parent charts.
2. Record exact candidate SHA and chart coordinate, dependency/source review, relevant advisory disposition, compatibility notes, and exact-SHA lint, lock, build, render and applicable runtime/upgrade checks. Report missing checks. `platform-apps` release-line metadata and changelog must match the candidate under the documented local rules.
3. Before release promotion, verify publication authority, coordinate availability and artifact identity; never reuse an issued coordinate. Link exact CI and publication evidence, archive hash and manifest digest, and record independent registry verification or its absence. Publication does not authorize deployment.
4. Consumer operators pin verified artifacts, review ownership and state changes, and adopt through the [lifecycle gates](09-lifecycle-and-recovery.md). Restore or issue a new version instead of rewriting existing tags or assuming configuration rollback reverses a data migration.

Applies to FR-02, FR-15, FR-33 and PR-09–PR-11, PR-25. Phase 00 local release review passed after the replay fix; remote validation remains outstanding in [progress](implementation/progress.md).
