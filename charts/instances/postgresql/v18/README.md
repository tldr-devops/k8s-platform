# postgresql

Creates operator custom resources, not the operator. Install the matching operator and CRDs first, wait for readiness, and pre-create service namespaces. Set `services.postgresql` to a map of instance names and overrides. Empty map renders nothing. `retainOnDelete` defaults true but does not replace backups or prevent namespace deletion. See `examples/` and `docs/lifecycle.md`.
