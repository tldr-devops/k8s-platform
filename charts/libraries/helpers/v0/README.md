# helpers

Common Helm template functions.

The directory basename and the `Chart.yaml` `name` are both `helpers`; this is the OCI/dependency identity. Resolve the root by package name with `python3 scripts/chart_paths.py helpers`, never a generic `charts/<role>/<name>` path.

See `values.yaml` and `values.schema.json` for the configuration contract. Build dependencies with `helm dependency build` after committing a Helm-generated lock; see the root README for first-time packaging.
