# Delivery and ownership

| Current path | Responsibility | Boundary |
| --- | --- | --- |
| Standalone Helm | Independent package and release management. | Operator stages prerequisites and owns release changes. |
| Argo CD via `platform-apps` | Emit Applications from supported pinned inputs. | Argo reconciles objects, not Helm-managed child releases; the composition does not add an Application finalizer. Review orphaning at removal. |
| Flux via `platform-apps` | Emit source and release descriptors, including digest-pinned OCI sources where supported. | Flux owns release lifecycle; deletion can uninstall. Review each persistent dependency before deletion. |
| `gitops-repo` | Materialize repository topology and editable default inputs. | Does not apply or own workload reconciliation; not required for an existing GitOps repository. |

The [composition](../charts/compositions/platform-apps/0/1/README.md) and [generator](../charts/generators/gitops-repo/v0/README.md) document source kinds, field wiring and limitations. Platform operators own shared namespaces, policies and prerequisites; deployers own only assigned objects. Choose one owner per release/object, with target-specific credentials, scope and destinations. Separate CRDs/controllers from instances. Do not equate compatible workload intent with identical readiness, remediation, source pins or deletion semantics.

**Target and acceptance:** In each claimed path, prove destination, pin, readiness and non-overlapping ownership, and show that changing one cluster has no effect on others (FR-04, FR-13, FR-20, FR-31). Any handoff requires consumer approval, an owner/object inventory, a rehearsed pause and rollback, preservation of data, and explicit verification of the single new owner before resuming reconciliation. Equal names or a controller switch do not establish adoption. Current smoke suites check render/materialization; live handoff and deletion safety require separate evidence under [lifecycle](09-lifecycle-and-recovery.md).
