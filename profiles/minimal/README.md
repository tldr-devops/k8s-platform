# Minimal profile inputs

These are reference values bundles, not installable Helm releases. Merge
`values.yaml` with the selected overlays and consumer values outside Helm. For
each independently installed chart, pass only its section (without the bundle
`enabled` selector) and the applicable `global` settings. Keep controllers and
stateful instances in separate release lifecycles, and verify CNI, TLS, DNS and
namespace prerequisites before enabling dependent resources.

See [lifecycle and safety](../../docs/lifecycle.md) and the
[gitops-repo chart examples](../../charts/generators/gitops-repo/v0/examples/).
