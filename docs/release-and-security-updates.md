# Chart releases and security updates

This architecture-review recommendation describes the checked-in publication path and proposes how maintainers and consumers should handle updates. It does not change release authority, establish a support commitment, or certify production readiness.

## Current publication path

`ci.yaml` compares the exact PR base/head or push before/head revisions. On a
main push, it calls [the reusable chart publisher](../.github/workflows/chart-publish.yaml)
in the same workflow run only for affected charts with a new `Chart.yaml` version
coordinate and only after every applicable check passes. A source change without
an eligible new coordinate is not published. There is no `workflow_run` release
trigger. Explicit full and scheduled validation runs do not publish.

The reusable publisher rechecks the exact coordinate, version propagation, and
tracked locks; it builds locked dependencies and packages once in its verify job.
The final job downloads that package, verifies its SHA-256, enters the GitHub
`release` environment, and receives `packages: write`. The registry token is
exposed only to the final login, exact-tag preflight, and push step. Publication
records the archive SHA-256, source commit, chart coordinate, and OCI manifest
digest returned by Helm. It does not deploy anything.

[Manual recovery](../.github/workflows/publish.yaml) requires the run ID and head
SHA of a completed `Catalog validation` main push whose scope and
`checks-passed` jobs succeeded; the overall run may have failed at publication.
It also requires one exact eligible chart and, for `platform-apps`, its `X/Y`
line. Recovery checks run metadata, current-main ancestry, and the scope artifact
before checking out old source or installing its dependencies. Pinned Helm is
installed first. The exact scope is then recomputed and targeted chart renders,
strict envtest, and applicable chart-specific checks are rerun before the same
reusable publisher is called. Scope evidence is retained for 30 days; recovery
fails closed if it is unavailable or expired.

- **Push destination:** `oci://ghcr.io/<lowercase-repository-owner>/k8s-platform`
- **Chart pull reference:** `oci://ghcr.io/<lowercase-repository-owner>/k8s-platform/<chart-name>` with `--version <Chart.yaml version>`. The version becomes the OCI tag; the package name comes from `Chart.yaml`, which must match the chart directory name for this workflow.

These are workflow definitions, not evidence of hosted enforcement. Referencing `main` and the `release` environment does not establish that branch rules, required checks, environment reviewers, or registry writer restrictions are configured. Verify branch protections and required checks separately. Version propagation is checked for applicable PR and push chart scopes and rechecked against the publication base/head. Registry tag immutability and external writer restrictions are unverified.

Automatic and manual publishers share a concurrency group keyed by repository,
chart name, and version. This is intentionally a canonical **chart + version**
lock: the OCI tag is the collision boundary, and different `platform-apps`
lines have different SemVer coordinates. It is not a repository-global lock.
GitHub Actions concurrency is not a FIFO queue: a group can have one running
job and one pending job, and a newer pending job can replace an older pending
job even when `cancel-in-progress` is false. This can supersede a same-coordinate
retry, but cannot displace a different chart-version coordinate. Re-dispatch the
exact eligible recovery if a same-coordinate pending run was replaced.

The final job accepts only the pinned Helm exact-tag-not-found response as proof
that the tag is missing; existing tags and every ambiguous/auth/network/error
response fail closed. That client-side check is not atomic with the push and
does not serialize writers outside this workflow. Before relying on
no-overwrite behavior, restrict package-write access to the protected release
workflow/environment or enforce registry-side tag immutability. Neither setting
is verified or changed by this repository patch.

## Names and versions

Use a stable, lowercase, hyphenated name unique across all charts published under the shared OCI prefix. A source directory, Git branch, chart role, or GitOps release name is not a separate OCI namespace. Allocate stable `MAJOR.MINOR.PATCH` independently per chart: patch for a compatible fix, minor for compatible functionality, major for an incompatible contract change. Judge compatibility by consumer-visible values, rendered resources, and upgrade behavior, not just by upstream version numbers. `Chart.yaml` `version` identifies the package; `appVersion` is application metadata, not the package version or proof of which image runs. Never overwrite, delete and reuse, or otherwise reissue a published chart name/version tag, even for a correction.

When the selected Git baseline contains no tracked `charts/` content, `scripts/version-charts.py` applies a separate first-release gate: every current chart identity must appear in its explicit initial-version map and match that exact candidate version. A partial or unrecognized `charts/` tree does not qualify as empty. Once chart roots exist in the baseline, the tool requires every current identity in the current bounded layout and compares package-relative source files. It does not recognize old flat paths, alternate role layouts, or retired package names. Major-stream paths (`vN`) remain matched by identity within the same approved role/name root; a changed role/name root or a missing current identity fails for explicit migration review. This source-baseline exception is not evidence that an OCI tag is unused; publication still requires the registry preflight and collision controls above.

## Dependency and CVE updates

### platform-apps source lines and release preparation

The chart uses `X/Y` directories (initially `0/1`). Every checked-in
line remains supported by this workflow; this is not an SLA. The release manager
prepares from the current target branch commit, using one of:

```sh
python3 scripts/platform-release.py --base origin/main --prepare patch --line 0/1 --summary 'Describe the compatible fix'
python3 scripts/platform-release.py --base origin/main --prepare minor --line 0 --summary 'Describe the compatible feature'
python3 scripts/platform-release.py --base origin/main --prepare major --summary 'Describe the breaking change and migration'
```

Apply a patch fix to the intended line before preparation. Minor copies the
latest numeric line of the selected major; major copies the latest numeric line
globally. Edit the new line after copying. Preparation writes only local files;
CI compares with the target baseline and rejects stale versions, skipped
coordinates, and dropped lines. Rebase and re-prepare on a competing promotion;
configure required up-to-date CI or a merge queue before relying on this against
concurrent merges. Repository history is not proof of registry tag availability.

Renovate can prepare the same release candidate before it commits an update
branch. The repository config passes Renovate's update metadata to
`scripts/renovate_platform_release.py`; the helper accepts only one exact
stable-SemVer `patch`, `minor`, or `major` update in a YAML pin file under
`charts/compositions/platform-apps/X/Y/production/`. Patch updates stay on that
line. Minor and major updates must be on the latest eligible source line; the
helper leaves that line unchanged, copies it through `platform-release.py`, and
moves only Renovate's exact pin edit to the new line. It then runs the release
line checks. The version transition follows the
Renovate update type as a candidate heuristic, not a compatibility assessment;
maintainers must review the chart contract and edit the generated release
summary before merge. Grouped/multiple updates, digests, replacements, other
non-SemVer updates, and consumer-owned `production/platform-apps/` inventories
are not automatically prepared. They need a separately reviewed release
preparation where a chart source line changed.

The actual trigger is Renovate's `postUpgradeTasks` before its branch commit,
followed by the existing pull-request CI checks. Renovate blocks post-upgrade
commands by default: its administrator must allow the exact repository command
`python3 scripts/renovate_platform_release.py --data-file "$RENOVATE_POST_UPGRADE_COMMAND_DATA_FILE"`
in the global `allowedCommands` policy. This repository cannot establish that
external setting, and no Renovate host configuration was changed here. The
pre-existing `bash scripts/refresh-dependencies.sh origin/main` task is subject
to the same host policy; its allowlist state is also unknown. If the preparation
command is not allowed, the existing CI release-transition check will reject an
unprepared chart-source update; use the manual commands above. This hook adds no
token, API permission, auto-merge, or publication authority. `publish.yaml`
remains manually dispatched and is not triggered by Renovate.

No production pin inventory currently exists under a versioned
`platform-apps` line; checked-in default pin values are empty and example values
are synthetic. Therefore there is no current actual pin update on which to
exercise this Renovate trigger, and no pin was added to create one. The hook is
configured for a future real pin in the matched versioned path; actual Renovate
host activation and a live pin-driven PR remain unverified.

Each released coordinate requires a nonempty `## platform-apps X.Y.Z` section in
`CHANGELOG.md` and the matching deterministic `release-notes/platform-apps/X.Y.Z.md`
generated by preparation (or refresh after editing a candidate with
`python3 scripts/platform-release.py --generate-notes`). CI checks the pair and
renders affected lines; explicit full runs render every line. Manual recovery
reruns affected line tests, and the publisher rechecks notes and exact
coordinate eligibility before packaging. Dispatch `chart: platform-apps` and
the exact `line: X/Y` from `main` for recovery.
Rollback is consumer-owned: revert to a previously verified exact pin only after
checking controller ownership, CRD/data compatibility, and security exposure.

No production endpoint or initial external artifact has been selected in this
template repository. For a consumer production inventory, annotate every exact
HTTP Helm `version` with `# renovate: datasource=helm depName=<chart> registryUrl=<canonical-index-url>`
immediately above the field. For Git `revision` or Flux OCI `digest`, put the
inventory in `production/platform-apps/` or the chart line's `production/`
directory and put `# renovate-digest: datasource=<git-refs-or-docker> depName=<git-url-or-oci-package> track=<approved-ref-or-tag>`
immediately above the field. The tracking ref/tag is lookup metadata only; the
renderer consumes the SHA/digest. Annotate other version fields using their
appropriate datasource. Pin production images by digest and use the existing
image managers or explicit annotations for nonstandard fields. Copy equivalent
Renovate config into a separate consumer repo if it owns those pins. Test actual
extraction on the installed Renovate version; configure private registry access
externally. Digest-only updates still need provenance and age review where
Renovate cannot establish publication age. No automatic production adoption.

The release maintainer prepares the update; the security reviewer handles material provenance concerns and unresolved serious findings under the applicable approval process. Project owners must name the actual approvers for each role where needed.

1. Record the advisory IDs, check date and coverage, and the exact direct and transitive components affected or newly resolved. Record canonical upstream source, chart name and version, and the selected artifact (OCI manifest or exact archive); for vendored source, record its immutable revision and identify any release binary separately. Compare against authenticated upstream digests or verify a signature or attestation against the expected publisher identity and artifact. If no authoritative digest or verifiable provenance is available, record a strong first-fetch hash and the evidence gap: it can detect later differences, not authenticate the first fetch. Investigate mismatches; do not replace expected hashes silently. A Helm `Chart.lock` records dependency resolution metadata, not hashes of downloaded archives or the images they render.
2. Check applicable upstream or ecosystem advisories and fixed versions. Render the affected chart and its parents with defaults and representative enabled features and consumer overrides. Inventory actual images, including controllers, init containers, and hooks; resolve their platform-specific digest where relevant. Check the affected component, version, platform, and whether the vulnerable feature or path is present, enabled, or exposed in the effective configuration. Record the rationale for non-applicability, mitigations, or remaining uncertainty. A disabled default does not make an opt-in path safe, and missing advisory coverage is not a clean result. Choose a verified fixed artifact where practical; escalate unresolved applicable high or critical findings rather than treating them as cleared.
3. Update the versioned chart root (`charts/<domain>/<package>/vN`), affected values and schemas, tests, and docs together. Run `make refresh` on an approved build runner with reviewed inputs. `scripts/version-charts.py` compares against `origin/main` by default, updates local `file://` pins, and applies patch bumps where needed. Review both passes of version propagation and lock resolution, including affected local parents and chart-owned upstream source files. Commit actual Helm-generated `Chart.lock` files with the reviewed changes; do not hand-edit or fabricate locks.
4. Require strict lock/build checks for each changed chart root on the exact SHA intended for release, with committed, unchanged locks and no silent dependency update. Infrastructure-only changes run infrastructure checks rather than every chart suite; mixed changes run both scopes. Require successful CI for that same SHA, not an earlier PR head or bootstrap run. Check lint, chart-specific fixtures, strict envtest, and relevant runtime/upgrade tests; record what did not run. Resolve/fetch separately from execution where practical, and keep untrusted PR validation away from publication credentials.

**Lock verification note:** `scripts/check-locks.sh` verifies that `Chart.lock` files are Git-tracked, nonempty, and unchanged from `HEAD`. Untracked lock files in a working tree do not satisfy this release gate; verify the committed locks on the exact SHA intended for release.

## Publication and artifact verification

Review the candidate coordinates and CI evidence for a main push; automatic publication attempts each eligible coordinate after its checks pass, while manual recovery handles one exact coordinate at a time. Freeze the reviewed SHA, package version, and dependency inputs; record the release notes, advisory disposition, relevant CI evidence, and affected consumers. Confirm that the tag has not been issued; treat ambiguous lookups as blockers rather than as permission to push. Verify the actual registry writer restrictions and GitHub protections separately before relying on them. Prefer registry-enforced immutability; otherwise restrict external writers and use the shared chart-version concurrency lock, without treating either measure as registry immutability.

**Implemented package and digest evidence:** the workflow packages once from the validated SHA, transfers that package as a workflow artifact, verifies the artifact transfer digest, and separately checks the downloaded package's SHA-256 against the value emitted by `verify`. After the push, it records the archive SHA-256 and the OCI manifest digest returned by Helm in the run summary. The artifact file itself is retained for one day; longer retention follows repository Actions settings. The workflow does not independently pull the published chart back to verify the tag, emit or verify provenance/attestation, or establish registry tag immutability. Exact-SHA CI and the package checksum do not prove that the registry tag remains bound to that manifest indefinitely.

The workflow run summary records the OCI **manifest digest** alongside the **archive SHA-256**, chart coordinate, and source SHA. They identify different objects; do not substitute the archive hash for the OCI manifest digest. The digest is evidence returned by Helm during push; a separate pull-back comparison remains a recommended release check before announcing availability. If an issued version is wrong, stop promotion and issue a new version rather than replacing the tag.

Publish and verify a changed child before publishing or promoting a parent or GitOps adapter **when that child version is separately consumed** from OCI. If a child is used only as a bundled `file://` dependency, verify the embedded package in the parent; no separate push is needed solely for the bundle. Publication order does not establish deployment readiness order.

## Consumer rollout and recovery

The designated deployment owner in the consuming organization chooses when and where to adopt a release. Pin the exact chart version and verify the recorded digest, or use the digest directly where supported. Use a reviewed values or GitOps change; compare rendered output with the deployed release, including image changes, CRDs and hooks, RBAC, PVCs, and potential deletions. Apply upstream ordering and compatibility guidance for controllers, CRDs, and stateful instances. Test on a representative environment, confirm backups and restore procedures before stateful changes, stage rollout in small batches, and watch readiness, reconciliation, and service/data health before expanding.

Publishing a patch does not force an upgrade or authorize pruning. If checks fail, pause rollout and assess whether a compatible fix-forward, containment, rollback, or restore is safer. Rollback can reintroduce the CVE and may not reverse CRD changes, hooks, or storage migrations. Only use a prior verified artifact after checking security exposure and state compatibility; otherwise use the tested recovery or restore path. Keep pruning and removal of persistent resources out of automatic recovery.

## Fix forward by default

The designated release maintainer should default to fixing on `main` and publishing a new compatible chart version where possible. Consider a maintenance branch only with an explicit support commitment and a named consumer blocked from upgrading, a documented blocker, a verified applicable fix, an accountable owner and EOL, and a collision-free SemVer allocation across both release lines. Require equivalent strict CI and exact-SHA evidence plus separately approved publication authority. The current main-only workflow cannot publish a maintenance ref; do not work around that guard. This recommendation establishes no support term or SLA.

## Related guides

- [Lifecycle and safety](lifecycle.md)
- [CI and release gates](../ci/README.md)
