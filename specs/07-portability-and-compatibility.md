# Portability and compatibility

These are target requirements. Passing one combination does not qualify others. See the [Application Contract](04-application-contract.md) and [test and evidence rules](11-testing-and-acceptance.md).

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| PORT-01 | Base application has no mandatory cluster-specific endpoint. | Same base renders for two targets with different endpoints; environment supplies bindings. |
| PORT-02 | Separate application values from environment configuration. | Compare unchanged base inputs and prove one target's overlay changes no other target. |
| PORT-03 | No credentials in portable config. | Inspect fixtures and sanitized output for references only; reject inline secret inputs. |
| PORT-04 | Select storage in environment inputs. | Resolve two compatible storage classes without editing base; verify mount and persistence for each claimed target. |
| PORT-05 | Select DNS and Gateway in environment inputs. | Render per-target hostname and route attachment; test DNS, TLS and approved/denied access. |
| PORT-06 | Support managed and external service bindings. | Same app transaction through both bindings; external path creates no provider instance. |
| PORT-07 | Workload contract is independent of GitOps controller. | Compare normalized workload intent for Helm, Argo CD and Flux where claimed; verify live outcomes separately. |
| PORT-08 | Reassign registries for components declaring that support. | Inventory chart and image references, including hooks/init; verify equivalent approved artifacts and test pulls with upstream access disabled. Report unmapped components. |
| PORT-09 | Isolate provider-specific overrides. | Replace one provider overlay with another, with no change to the base or leakage of foreign provider keys. |
| PORT-10 | Document data portability limits. | Record backend formats, versions, CSI/access constraints and unsupported transitions; demonstrate verified recovery for each advertised state migration. |
| PORT-11 | Automate portability verification. | Repeat positive fixture matrix and negative assertions on versioned inputs; retain results per exact target and artifact. |
| PORT-12 | Reject unsupported combinations explicitly. | Negative test fails before apply with field/target, unmet prerequisite and remediation; no silent substitution or secret disclosure. |

**Qualification unit:** Record app/chart and artifact identities, source revision, target versions/APIs, controllers, provider versions, delivery path, topology, CNI/CSI, network/registry assumptions and test dimension. The [configured CI matrix](../ci/matrix.json) is a test selection, not universal compatibility. Evidence for the current scoped projections and delivery renders does not satisfy this end-to-end matrix. Use an unchanged base in a local target and a distinct Kubernetes environment, vary storage/domain/bindings and check the delivery methods being claimed. Report exclusions and skipped checks; state moves require independent compatibility and integrity proof.
