# Pinned gVisor provisioning example for k0s

This is a pinned provisioning contract, not evidence that any node
has gVisor installed. The repository has a k0s v1.36.6 configuration fixture
and uses Ubuntu 24.04 runners in CI; it does **not** declare a production node
OS. The narrow example target here is Ubuntu 24.04 LTS amd64, Linux kernel
>=5.9, k0s `v1.36.6+k0s.0` with k0s-managed containerd v2. Other distros,
architectures, k0s versions and user-managed containerd are not covered by this
artifact.

The upstream installation guide recommends a Debian package repository, but
the repo doesn't maintain an apt repository key or snapshot policy. This
example instead pins the official `google/gvisor` release tarball and verifies
its SHA-256 before extraction. `provisioning/k0s/gvisor-runsc.lock.json` is
the machine-readable pin; the asset digest was verified during review, but the
asset was not extracted, executed or installed. The release API reports
`release-20261207.4` published at `2026-12-12T00:07:56Z`; the checked asset
digest matches its `SHA256SUMS` entry. OSV returned no record for the exact Go
module/release strings queried and the upstream GitHub advisory page listed no
published advisory at review time; neither is a vulnerability-free guarantee.
The upstream release asset has no separately verified signed provenance in
this repository; the install pin is the GitHub release asset SHA-256 plus its
upstream checksum manifest. If local policy requires signed provenance, hold
host rollout until that evidence is verified.

## Host provisioning steps (operator action; not run by this repository)

Stage and verify the pinned archive on an approved networked artifact host:

```bash
asset=gvisor-x86_64.tar.bz2
curl --fail --silent --show-error --location --retry 3 --max-time 180 \
  "https://github.com/google/gvisor/releases/download/release-20261207.4/gvisor-x86_64.tar.bz2" -o "$asset"
printf '%s  %s\n' \
  'f157f9b3e4d3697e66fa94fec803355471de95640a7588a4657b300a8bd89556' \
  "$asset" | sha256sum --check
tar -tjf "$asset" | grep -Fx runsc
tar -tjf "$asset" | grep -Fx containerd-shim-runsc-v1
tar -tjf "$asset" | grep -Fx gvisor-bin/
```

Transfer the verified archive to the worker using the existing approved offline
artifact-transfer path. The target host does not need HTTPS access. On a
maintenance-managed worker that meets the narrow target above, run the following
as root after reviewing the target and rollback plan:

```bash
set -eu
test "$(. /etc/os-release && printf '%s:%s' "$ID" "$VERSION_ID")" = "ubuntu:24.04"
test "$(uname -m)" = "x86_64"
k0s version | grep -F 'v1.36.6+k0s.0'
kernel_version="$(uname -r | cut -d- -f1)"
dpkg --compare-versions "$kernel_version" ge 5.9

asset=/var/tmp/gvisor-x86_64.tar.bz2 # copied from the verified staging host
printf '%s  %s\n' \
  'f157f9b3e4d3697e66fa94fec803355471de95640a7588a4657b300a8bd89556' \
  "$asset" | sha256sum --check
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/unpacked"
tar -xjf "$asset" -C "$tmp/unpacked"
test ! -e /usr/local/bin/runsc
test ! -e /usr/local/bin/containerd-shim-runsc-v1
test ! -e /usr/local/bin/gvisor-bin
test ! -e /etc/k0s/containerd.d/gvisor.toml
install -o root -g root -m 0755 "$tmp/unpacked/runsc" /usr/local/bin/runsc
install -o root -g root -m 0755 "$tmp/unpacked/containerd-shim-runsc-v1" /usr/local/bin/containerd-shim-runsc-v1
install -d -o root -g root -m 0755 /usr/local/bin/gvisor-bin
cp -a "$tmp/unpacked/gvisor-bin/." /usr/local/bin/gvisor-bin/
install -d -o root -g root -m 0755 /etc/k0s/containerd.d
install -o root -g root -m 0644 \
  provisioning/k0s/runsc-containerd.toml \
  /etc/k0s/containerd.d/gvisor.toml
```

Run the snippet as root only after review. If any target already exists, stop;
do not overwrite a different runtime without an independently reviewed
upgrade/rollback plan. The gVisor tarball contains its sidecars; do not use
`runsc install` or any `latest` URL, since the upstream legacy auto-download
path was scheduled for removal in 2026.

The artifact
[`provisioning/k0s/runsc-containerd.toml`](../provisioning/k0s/runsc-containerd.toml)
is installed at `/etc/k0s/containerd.d/gvisor.toml` by the steps above. Do not edit k0s-generated
`/etc/k0s/containerd.toml`; the k0s v1.36 configuration contract requires a
managed containerd v3 drop-in:

```toml
version = 3

[plugins."io.containerd.cri.v1.runtime".containerd.runtimes.runsc]
  runtime_type = "io.containerd.runsc.v1"
```

The handler name `runsc` matches the chart-owned `RuntimeClass/runsc` and its
`runtime_type` matches the bundled `containerd-shim-runsc-v1`. This repository
does not restart k0s/containerd, install on a host, or label a node.

## Readiness and no-fallback contract

Before adding `platform.example.org/runtime=gvisor` to a node, the operator must
verify the installed `runsc --version` equals `20261207.4`, the shim and
`gvisor-bin/` are present, k0s has loaded the v3 drop-in and the node-local CRI
handler can start a non-production sandbox. Apply the node label only to those
verified workers. The RuntimeClass's scheduling selector then restricts
sandbox Pods to those nodes, while the sandbox-only admission policy requires
`spec.runtimeClassName: runsc`. If the RuntimeClass, handler or labelled node
is unavailable, Pods are rejected or remain unschedulable; no `runc` or other
default-runtime fallback is configured. The chart and this fixture do not
install gVisor on nodes or prove storage/CSI compatibility.

For rollback, first stop scheduling new sandbox Pods and move/recreate existing
`runsc` Pods using their owning workload release. Only after no Pod references
the RuntimeClass should the operator disable the sandbox admission policy,
remove the RuntimeClass, remove the `containerd.d/gvisor.toml` drop-in and
versioned binaries, and restart/reconcile the worker through its existing k0s
owner. Do not remove a runtime handler from a node that still hosts `runsc`
Pods. This recovery plan is not executed here.
