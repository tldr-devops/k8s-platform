#!/usr/bin/env python3
"""Run the discovered Kubernetes API corpus on verified, same-minor kind images."""

import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
IMAGE_PATTERN = re.compile(r"^kindest/node:v(?P<version>1\.\d+\.\d+)@sha256:(?P<digest>[0-9a-f]{64})$")
HTTP_IMAGE_PATTERN = re.compile(r"^[a-z0-9]+([.-][a-z0-9]+)*(:[0-9]{1,5})?(/[a-z0-9]+([._-]+[a-z0-9]+)*)+@sha256:[a-f0-9]{64}$")
API_VERSION_PATTERN = re.compile(r"actual_api_version=(v1\.\d+\.\d+)")
API_RESULT_PATTERN = re.compile(r"result=(complete|partial) actual_api_version=v1\.\d+\.\d+")
HTTP_STATUS_PATTERN = re.compile(r"HTTP GET / -> (2\d\d)")
VALIDATE_RELEASES = runpy.run_path(str(ROOT / "scripts/run-kubernetes-compatibility.py"))["validate_releases"]

RENDER_TIMEOUT = 900
KIND_CREATE_TIMEOUT = 900
API_TEST_TIMEOUT = 1500
HTTP_SMOKE_TIMEOUT = 900
CLUSTER_CLEANUP_TIMEOUT = 300
KIND_LIST_TIMEOUT = 30
IDENTITY_COMMAND_TIMEOUT = 10
ASSET_DOWNLOAD_TIMEOUT = 600
WORKFLOW_TIMEOUT_MINUTES = 359
MAX_TARGETS = 4
SETUP_BUDGET_SECONDS = 30 * 60
REPORT_BUDGET_SECONDS = 4 * 60
PER_TARGET_BUDGET_SECONDS = (
    RENDER_TIMEOUT + KIND_CREATE_TIMEOUT + API_TEST_TIMEOUT + HTTP_SMOKE_TIMEOUT
    + CLUSTER_CLEANUP_TIMEOUT + KIND_LIST_TIMEOUT * 2 + IDENTITY_COMMAND_TIMEOUT * 16
)


def workflow_budget_fits():
    return (
        MAX_TARGETS * PER_TARGET_BUDGET_SECONDS + SETUP_BUDGET_SECONDS + REPORT_BUDGET_SECONDS
        <= WORKFLOW_TIMEOUT_MINUTES * 60
    )


class LaneError(RuntimeError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r"1\.\d+\.\d+", version):
        raise ValueError("Invalid stable Kubernetes version")
    return tuple(map(int, version.split(".")))


def load_image_pins(root=ROOT):
    matrix = json.loads((root / "ci/matrix.json").read_text(encoding="utf-8"))
    rolling = json.loads((root / "ci/kind-compatibility-images.json").read_text(encoding="utf-8"))
    if not isinstance(matrix, dict) or set(matrix) != {"include"} or not isinstance(matrix["include"], list):
        raise ValueError("Fixed kind image matrix is invalid")
    if not isinstance(rolling, dict) or set(rolling) != {"kind_release", "kind_release_url", "include"}:
        raise ValueError("Rolling kind image pins are invalid")
    kind_release = rolling["kind_release"]
    expected_source = f"https://github.com/kubernetes-sigs/kind/releases/tag/{kind_release}"
    if (
        not isinstance(kind_release, str)
        or not re.fullmatch(r"v\d+\.\d+\.\d+", kind_release)
        or rolling["kind_release_url"] != expected_source
        or not isinstance(rolling["include"], list)
    ):
        raise ValueError("Rolling kind image provenance is invalid")

    pins = {}

    def add_pin(image, expected_version=None):
        if not isinstance(image, str):
            raise ValueError("A kind node image pin is not a string")
        match = IMAGE_PATTERN.fullmatch(image)
        if not match:
            raise ValueError("A kind node image pin is not digest-pinned")
        version = match.group("version")
        if expected_version is not None and version != expected_version:
            raise ValueError("Kind image tag does not match its declared version")
        key = _version_key(version)
        pin = {"minor": ".".join(version.split(".")[:2]), "version": version, "image": image}
        previous = pins.get(version)
        if previous is not None and previous != pin:
            raise ValueError("Conflicting digest pins exist for a Kubernetes patch version")
        pins[version] = pin
        return key

    for entry in matrix["include"]:
        if not isinstance(entry, dict) or set(entry) != {"kubernetes", "image"}:
            raise ValueError("Fixed kind matrix entry is invalid")
        key = add_pin(entry["image"])
        if entry["kubernetes"] != ".".join(map(str, key[:2])):
            raise ValueError("Fixed kind matrix image is not pinned to its declared minor")

    for entry in rolling["include"]:
        if not isinstance(entry, dict) or set(entry) != {"version", "image"}:
            raise ValueError("Rolling kind image entry is invalid")
        add_pin(entry["image"], entry["version"])

    return sorted(pins.values(), key=lambda pin: _version_key(pin["version"]), reverse=True)


def load_kubectl_version(root=ROOT):
    lock = json.loads((root / "tests/envtest/assets.lock.json").read_text(encoding="utf-8"))
    if not isinstance(lock, dict) or set(lock) != {"envtest"}:
        raise ValueError("Pinned kubectl asset lock is invalid")
    entry = lock["envtest"]
    if not isinstance(entry, dict):
        raise ValueError("Pinned kubectl asset lock entry is invalid")
    version = entry.get("version")
    _version_key(version)
    downloader = (root / "tests/envtest/download_assets.py").read_text(encoding="utf-8")
    if f'EXPECTED_VERSION = "{version}"' not in downloader:
        raise ValueError("Pinned kubectl asset downloader and lock versions differ")
    return version


def resolve_image(release, pins):
    target_version = release["version"]
    target_minor = release["minor"]
    target_key = _version_key(target_version)
    candidates = [
        pin for pin in pins
        if pin["minor"] == target_minor and _version_key(pin["version"]) <= target_key
    ]
    return max(candidates, key=lambda pin: _version_key(pin["version"])) if candidates else None


def build_plan(releases, pins, kubectl_version=None):
    if kubectl_version is None:
        kubectl_version = load_kubectl_version()
    kubectl_minor = _version_key(kubectl_version)[1]
    rows = []
    for release in releases:
        image = resolve_image(release, pins)
        status = "PENDING" if image else "NOT RUN"
        reason = "" if image else "no_verified_same_minor_image"
        if image and abs(_version_key(image["version"])[1] - kubectl_minor) > 1:
            status = "NOT RUN"
            reason = "kubectl_client_out_of_skew"
        rows.append({
            "target_minor": release["minor"],
            "target_version": release["version"],
            "image": image["image"] if image else None,
            "image_version": image["version"] if image else None,
            "actual_api_version": None,
            "status": status,
            "reason": reason,
            "cleanup": "not-created",
            "http_smoke": {
                "status": "NOT RUN",
                "image": None,
                "http_status": None,
                "reason": "no_caller_approved_image",
                "runtime_digest_comparison": "not_performed",
            },
        })
    return rows


def _child_environment(source, runner_temp, docker_config, private_home, kubeconfig=None):
    keys = (
        "PATH", "HOME", "TMPDIR", "RUNNER_TEMP", "GITHUB_ACTIONS", "GITHUB_RUN_ID",
        "GITHUB_RUN_ATTEMPT", "GITHUB_STEP_SUMMARY", "HTTP_PROXY", "HTTPS_PROXY",
        "NO_PROXY", "ALL_PROXY",
    )
    result = {key: source[key] for key in keys if source.get(key)}
    result.setdefault("PATH", os.defpath)
    result.setdefault("TMPDIR", str(runner_temp))
    result["HOME"] = str(private_home / "home")
    result["RUNNER_TEMP"] = str(runner_temp)
    result["PYTHONDONTWRITEBYTECODE"] = "1"
    result["DOCKER_CONFIG"] = str(docker_config)
    result["HELM_CONFIG_HOME"] = str(private_home / "helm-config")
    result["HELM_CACHE_HOME"] = str(private_home / "helm-cache")
    result["HELM_DATA_HOME"] = str(private_home / "helm-data")
    if kubeconfig is not None:
        result["KUBECONFIG"] = str(kubeconfig)
    return result


def _log_output(label, text):
    for line in text.splitlines():
        # Prefix output from renderers and tools so it cannot be interpreted as a workflow command.
        print(f"[{label}] {line}", flush=True)


def _call(runner, command, *, env, label, timeout=600, check=True, emit=True):
    try:
        result = runner(
            command, cwd=ROOT, env=env, capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise LaneError(f"{label}_command_failed") from error
    if emit:
        if result.stdout:
            _log_output(label, result.stdout)
        if result.stderr:
            _log_output(label, result.stderr)
    if check and result.returncode:
        raise LaneError(f"{label}_exit_{result.returncode}")
    return result


def _get_kind_clusters(runner, env):
    isolated = env.copy()
    isolated.pop("KUBECONFIG", None)
    result = _call(runner, ["kind", "get", "clusters"], env=isolated, label="kind-list", timeout=KIND_LIST_TIMEOUT, emit=False)
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def _write_owner_marker(path, contents):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as marker:
        marker.write(contents)


def _private_kubeconfig(path):
    try:
        info = path.lstat()
    except OSError as error:
        raise LaneError("kind_kubeconfig_missing") from error
    if not path.is_file() or path.is_symlink() or info.st_mode & 0o077:
        raise LaneError("kind_kubeconfig_not_private")


def _summary(report, smoke_report, summary_path):
    if not summary_path:
        return
    rows = [
        "## Rolling kind API compatibility",
        "",
        f"Overall status: **{report['overall_status']}**. Missing same-minor image pins or unsupported kubectl/server minor skew are reported as **NOT RUN**; the fixed release gate is unchanged.",
        f"Pinned kubectl client: `{report['kubectl_client_version']}`.",
        "",
        "| Discovered release | Pinned kind image | Actual API server | Status | Detail |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in report["results"]:
        image = row["image"] or "NOT PINNED"
        actual = row["actual_api_version"] or "NOT RUN"
        detail = row["reason"].replace("_", " ") or "verified"
        rows.append(
            f"| {row['target_version']} | `{image}` | {actual} | **{row['status']}** | {detail} |"
        )
    rows.extend([
        "",
        "## Optional manual HTTP smoke (separate evidence)",
        "",
        f"Smoke status: **{smoke_report['overall_status']}**. Caller-approved image: `{smoke_report['requested_image'] or 'NOT PROVIDED'}`.",
        "",
        "| Discovered release | Actual API server | Workload image | HTTP status | Smoke status | Detail |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for row in smoke_report["results"]:
        actual = row["actual_api_version"] or "NOT RUN"
        image = row["image"] or "NOT PROVIDED"
        http_status = row["http_status"] or "NOT RUN"
        detail = row["reason"].replace("_", " ") or "runtime digest not compared"
        rows.append(
            f"| {row['target_version']} | {actual} | `{image}` | {http_status} | **{row['status']}** | {detail} |"
        )
    path = Path(summary_path)
    with path.open("a", encoding="utf-8") as output:
        output.write("\n".join(rows) + "\n")


def _report(rows, kubectl_version):
    failures = sum(row["status"] == "FAIL" for row in rows)
    not_run = sum(row["status"] == "NOT RUN" for row in rows)
    partial = sum(row["status"] == "PARTIAL" for row in rows)
    pending = sum(row["status"] == "PENDING" for row in rows)
    executed = len(rows) - not_run - pending
    if failures or pending or executed == 0:
        overall = "failed"
    elif not_run or partial:
        overall = "partial"
    else:
        overall = "complete"
    return {
        "schema_version": 1,
        "overall_status": overall,
        "kubectl_client_version": kubectl_version,
        "counts": {"pass": sum(row["status"] == "PASS" for row in rows), "partial": partial,
                   "not_run": not_run, "fail": failures, "pending": pending},
        "results": [
            {key: value for key, value in row.items() if key != "http_smoke"}
            for row in rows
        ],
    }


def _smoke_report(rows, requested_image, request_reason):
    smoke_rows = [
        {
            "target_minor": row["target_minor"],
            "target_version": row["target_version"],
            "kind_image": row["image"],
            "actual_api_version": row["actual_api_version"],
            **row["http_smoke"],
        }
        for row in rows
    ]
    statuses = [row["status"] for row in smoke_rows]
    if "FAIL" in statuses or request_reason == "invalid_caller_approved_digest":
        overall = "failed"
    elif "PASS" in statuses:
        overall = "partial" if "NOT RUN" in statuses else "complete"
    else:
        overall = "not-run"
    return {
        "schema_version": 1,
        "overall_status": overall,
        "requested_image": requested_image,
        "request_status": request_reason,
        "runtime_digest_comparison": "not_performed",
        "results": smoke_rows,
    }


def _write_report(path, rows, kubectl_version):
    report = _report(rows, kubectl_version)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    if temporary.is_symlink() or path.is_symlink():
        raise LaneError("report_path_is_symlink")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    return report


def _write_smoke_report(path, rows, requested_image, request_reason):
    report = _smoke_report(rows, requested_image, request_reason)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    if temporary.is_symlink() or path.is_symlink():
        raise LaneError("smoke_report_path_is_symlink")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    return report


def _identity_environment(source, runner_temp, docker_config, private_home, kubeconfig, names, minor):
    matrix_id = minor.replace(".", "-")
    run_id = f"{source['GITHUB_RUN_ID']}-{source['GITHUB_RUN_ATTEMPT']}"
    context = f"kind-{names['kind_cluster']}"
    env = _child_environment(source, runner_temp, docker_config, private_home, kubeconfig)
    env.update({
        "CI_RUN_ID": run_id,
        "CI_MATRIX_VERSION": minor,
        "CI_MATRIX_ID": matrix_id,
        "CI_TARGET_ID": names["target_id"],
        "CI_CLUSTER_NAME": names["kind_cluster"],
        "CI_CONTEXT": "kind-platform-ci",
        "CI_KIND_CONTEXT": context,
    })
    return env, run_id, matrix_id, context


def classify_smoke_request(image, event_name):
    if event_name != "workflow_dispatch":
        return None, "no_caller_approved_image" if not image else "manual_dispatch_required", bool(image)
    if not image:
        return None, "no_caller_approved_image", False
    if not HTTP_IMAGE_PATTERN.fullmatch(image):
        return None, "invalid_caller_approved_digest", True
    return image, "manual_digest_supplied", True


def _bounded_identity_runner(runner):
    def invoke(command, **kwargs):
        kwargs["timeout"] = min(kwargs.get("timeout", 45), IDENTITY_COMMAND_TIMEOUT)
        return runner(command, **kwargs)

    return invoke


def _set_smoke_status(row, status, reason, image=None):
    row["http_smoke"].update({
        "status": status,
        "image": image,
        "http_status": None,
        "reason": reason,
        "runtime_digest_comparison": "not_performed",
    })


def _run_http_smoke(row, image, *, identity_env, names, kubeconfig, marker,
                    context, runner_temp, kubectl_asset, kubectl_version, runner):
    smoke_env = identity_env.copy()
    smoke_env.update({
        "HTTP_TEST_IMAGE": image,
        "HTTP_TEST_KUBECTL": str(kubectl_asset),
        "HTTP_TEST_KUBECTL_VERSION": kubectl_version,
        "KIND_EXPERIMENTAL_PROVIDER": "podman",
    })
    command = [
        "bash", "tests/e2e-kind.sh", "--existing-run-owned-cluster",
        "--kubeconfig", str(kubeconfig), "--context", context,
        "--cluster-name", names["kind_cluster"], "--owner-marker", str(marker),
        "--runner-temp", str(runner_temp),
    ]
    try:
        result = _call(
            runner, command, env=smoke_env, label="http-smoke-" + row["target_minor"],
            timeout=HTTP_SMOKE_TIMEOUT, check=False,
        )
    except LaneError as error:
        _set_smoke_status(row, "FAIL", error.reason, image)
        return
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    match = HTTP_STATUS_PATTERN.search(output)
    if result.returncode:
        _set_smoke_status(row, "FAIL", f"http_smoke_exit_{result.returncode}", image)
    elif not match:
        _set_smoke_status(row, "FAIL", "http_response_evidence_missing", image)
    else:
        _set_smoke_status(row, "PASS", "http_ok_runtime_digest_not_compared", image)
        row["http_smoke"]["http_status"] = int(match.group(1))


def _cleanup_owned_cluster(runner, verifier, env, runner_temp, names, run_id, matrix_id,
                           kubeconfig, marker, context):
    expected_marker = f"{names['target_id']}\n{names['kind_cluster']}\nowned\n"
    if marker.is_symlink() or marker.read_text(encoding="utf-8") != expected_marker:
        raise LaneError("cluster_owner_marker_mismatch")
    if names["kind_cluster"] in _get_kind_clusters(runner, env):
        verifier(
            run_id=run_id, matrix_id=matrix_id, kubeconfig=str(kubeconfig),
            owner_marker=str(marker), runner_temp=str(runner_temp),
            context_name=context, command_runner=_bounded_identity_runner(runner), environ=env,
        )
        _call(
            runner, ["kind", "delete", "cluster", "--name", names["kind_cluster"]],
            env=env, label="kind-delete", timeout=CLUSTER_CLEANUP_TIMEOUT,
        )
        if names["kind_cluster"] in _get_kind_clusters(runner, env):
            raise LaneError("owned_cluster_still_exists_after_delete")
    marker.unlink()
    if kubeconfig.is_symlink():
        raise LaneError("kind_kubeconfig_became_symlink")
    kubeconfig.unlink(missing_ok=True)


def run_one(row, *, runner_temp, render_root, docker_config, private_home, source, helper,
            smoke_image=None, smoke_ready=False, kubectl_asset=None, kubectl_version=None,
            runner=subprocess.run, verifier=None):
    if row["status"] == "NOT RUN":
        if smoke_image and row["http_smoke"]["status"] == "PENDING":
            _set_smoke_status(row, "NOT RUN", "no_same_minor_api_image", None)
        print(
            f"[kind-api] target={row['target_version']} actual_api_version=NOT-RUN "
            f"status=NOT-RUN reason={row['reason'].replace('_', '-')}",
            flush=True,
        )
        if row["http_smoke"]["status"] == "NOT RUN":
            print(
                f"[http-smoke] target={row['target_version']} status=NOT-RUN "
                f"reason={row['http_smoke']['reason'].replace('_', '-')}",
                flush=True,
            )
        return

    release = {"minor": row["target_minor"], "version": row["target_version"]}
    matrix_id = row["target_minor"].replace(".", "-")
    run_id = f"{source['GITHUB_RUN_ID']}-{source['GITHUB_RUN_ATTEMPT']}"
    names = helper["identifiers"](run_id, matrix_id)
    kubeconfig = runner_temp / f"{names['kind_cluster']}.kubeconfig"
    marker = runner_temp / f"{names['kind_cluster']}.owner"
    context = f"kind-{names['kind_cluster']}"
    base_env = _child_environment(source, runner_temp, docker_config, private_home)
    identity_env, run_id, matrix_id, context = _identity_environment(
        source, runner_temp, docker_config, private_home, kubeconfig, names, row["target_minor"],
    )
    if smoke_ready:
        identity_env["KIND_EXPERIMENTAL_PROVIDER"] = "podman"
    owned = False
    failed = False
    row["status"] = "FAIL"
    row["reason"] = "api_lane_failed"
    row["cleanup"] = "not-created"
    print(
        f"[kind-api] target={row['target_version']} image_version={row['image_version']} "
        f"status=RUN image={row['image']}",
        flush=True,
    )
    try:
        render_result = _call(
            runner,
            [sys.executable, "tests/render.py", "--minor", release["version"],
             "--output-root", str(render_root)],
            env=base_env, label="render-" + release["minor"], timeout=RENDER_TIMEOUT,
        )
        if render_result.returncode:
            raise LaneError(f"render_exit_{render_result.returncode}")
        if kubeconfig.exists() or kubeconfig.is_symlink() or marker.exists() or marker.is_symlink():
            raise LaneError("run_scoped_cluster_files_already_exist")
        # Probe the same provider that will create, verify, and remove this cluster.
        if names["kind_cluster"] in _get_kind_clusters(runner, identity_env):
            raise LaneError("run_scoped_kind_cluster_already_exists")

        _call(
            runner,
            ["kind", "create", "cluster", "--name", names["kind_cluster"],
             "--image", row["image"], "--config", str(ROOT / "ci/kind.yaml"),
             "--kubeconfig", str(kubeconfig), "--wait", "180s"],
            env=identity_env, label="kind-create", timeout=KIND_CREATE_TIMEOUT,
        )
        _private_kubeconfig(kubeconfig)
        try:
            helper_verifier = verifier or helper["verify_job_kubeconfig_binding"]
            helper_verifier(
                run_id=run_id, matrix_id=matrix_id, kubeconfig=str(kubeconfig),
                owner_marker=str(marker), runner_temp=str(runner_temp),
                context_name=context, command_runner=_bounded_identity_runner(runner), environ=identity_env,
            )
        except Exception as error:
            raise LaneError("created_cluster_identity_unverified") from error
        _write_owner_marker(marker, f"{names['target_id']}\n{names['kind_cluster']}\nowned\n")
        owned = True
        row["cleanup"] = "owned"

        render_dir = render_root / row["target_minor"]
        api_command = [
            "bash", "tests/envtest/run.sh", "--native", "--render-dir", str(render_dir),
            "--server-kubeconfig", str(kubeconfig), "--server-context", context,
            "--expected-server-version", row["image_version"],
        ]
        if kubectl_asset is not None:
            api_command.extend(["--server-kubectl", str(kubectl_asset)])
        api_result = _call(
            runner,
            api_command,
            env=identity_env, label="api-" + release["minor"], timeout=API_TEST_TIMEOUT, check=False,
        )
        output = (api_result.stdout or "") + "\n" + (api_result.stderr or "")
        version_match = API_VERSION_PATTERN.search(output)
        result_match = API_RESULT_PATTERN.search(output)
        if version_match:
            row["actual_api_version"] = version_match.group(1)
        if api_result.returncode:
            raise LaneError(f"api_test_exit_{api_result.returncode}")
        if not version_match or not result_match:
            raise LaneError("api_test_result_missing_actual_version")
        if row["actual_api_version"] != "v" + row["image_version"]:
            raise LaneError("actual_api_version_does_not_match_pinned_image")
        if result_match.group(1) == "partial":
            row["status"] = "PARTIAL"
            row["reason"] = "expected_unvalidated_gvks"
        else:
            row["status"] = "PASS"
            row["reason"] = ""
        if smoke_image and smoke_ready and kubectl_asset is not None:
            _run_http_smoke(
                row, smoke_image, identity_env=identity_env, names=names,
                kubeconfig=kubeconfig, marker=marker, context=context,
                runner_temp=runner_temp, kubectl_asset=kubectl_asset,
                kubectl_version=kubectl_version or load_kubectl_version(), runner=runner,
            )
    except LaneError as error:
        row["status"] = "FAIL"
        row["reason"] = error.reason
        failed = True
    except Exception:
        row["status"] = "FAIL"
        row["reason"] = "unexpected_runner_error"
        failed = True
    finally:
        if row["http_smoke"]["status"] == "PENDING":
            _set_smoke_status(row, "NOT RUN", "api_checks_failed", smoke_image)
        if owned:
            try:
                _cleanup_owned_cluster(
                    runner, verifier or helper["verify_job_kubeconfig_binding"], identity_env,
                    runner_temp, names, run_id, matrix_id, kubeconfig, marker, context,
                )
                row["cleanup"] = "deleted-and-verified"
            except Exception:
                row["status"] = "FAIL"
                row["reason"] = "owned_cluster_cleanup_failed"
                row["cleanup"] = "failed"
                failed = True
        elif row["cleanup"] == "not-created" and kubeconfig.exists():
            row["cleanup"] = "not-attempted-unverified"
            if not failed:
                row["status"] = "FAIL"
                row["reason"] = "created_cluster_identity_unverified"
                failed = True
    print(
        f"[kind-api] target={row['target_version']} actual_api_version="
        f"{row['actual_api_version'] or 'NOT-RUN'} status={row['status']} "
        f"cleanup={row['cleanup']} reason={row['reason'] or 'verified'}",
        flush=True,
    )
    print(
        f"[http-smoke] target={row['target_version']} actual_api_version="
        f"{row['actual_api_version'] or 'NOT-RUN'} status={row['http_smoke']['status']} "
        f"http_status={row['http_smoke']['http_status'] or 'NOT-RUN'} "
        f"reason={row['http_smoke']['reason'] or 'runtime-digest-not-compared'}",
        flush=True,
    )


def run_matrix(releases, pins, *, report_path, render_root, smoke_report_path=None, source=None,
               runner=subprocess.run, verifier=None):
    kubectl_version = load_kubectl_version()
    rows = build_plan(releases, pins, kubectl_version)
    report_path = Path(report_path)
    render_root = Path(render_root)
    smoke_report_path = Path(smoke_report_path or report_path.with_name("kind-http-smoke-report.json"))
    if source is None:
        source = os.environ
    requested_image, request_reason, smoke_requested = classify_smoke_request(
        source.get("HTTP_TEST_IMAGE", ""), source.get("GITHUB_EVENT_NAME", ""),
    )
    for row in rows:
        if row["status"] == "NOT RUN":
            reason = "no_same_minor_api_image" if requested_image else request_reason
            _set_smoke_status(row, "NOT RUN", reason, None)
        elif requested_image:
            _set_smoke_status(row, "PENDING", "", requested_image)
        else:
            _set_smoke_status(row, "NOT RUN", request_reason, None)

    runner_temp_value = source.get("RUNNER_TEMP", "")
    runner_temp = Path(runner_temp_value)
    if (
        not workflow_budget_fits()
        or
        not runner_temp.is_absolute()
        or not runner_temp.is_dir()
        or not report_path.is_absolute()
        or not smoke_report_path.is_absolute()
        or not render_root.is_absolute()
        or not report_path.resolve().is_relative_to(runner_temp.resolve())
        or not smoke_report_path.resolve().is_relative_to(runner_temp.resolve())
        or not render_root.resolve().is_relative_to(runner_temp.resolve())
    ):
        raise ValueError("Workflow timeout budget or run-scoped report/render path is invalid")
    if any(row["status"] == "PENDING" for row in rows):
        if (
            source.get("GITHUB_ACTIONS") != "true"
            or not re.fullmatch(r"\d+", source.get("GITHUB_RUN_ID", ""))
            or not re.fullmatch(r"\d+", source.get("GITHUB_RUN_ATTEMPT", ""))
        ):
            raise ValueError("Live kind API lane requires the current isolated GitHub Actions runner")
        if report_path.is_symlink() or smoke_report_path.is_symlink() or render_root.is_symlink():
            raise ValueError("Report and render roots must not be symlinks")
        if render_root.exists():
            raise ValueError("Render root must be new for this API lane run")
        private_home = Path(tempfile.mkdtemp(prefix="kind-api-session-", dir=runner_temp))
        child_source = dict(source)
        try:
            docker_config = private_home / "docker"
            docker_config.mkdir(mode=0o700)
            for directory in ("home", "helm-config", "helm-cache", "helm-data"):
                (private_home / directory).mkdir(mode=0o700)
            render_root.mkdir(mode=0o700)
            helper = runpy.run_path(str(ROOT / "tests/ci-postgres-recovery.py"))
            _write_report(report_path, rows, kubectl_version)
            _write_smoke_report(smoke_report_path, rows, requested_image, request_reason)

            smoke_ready = False
            kubectl_asset = None
            if requested_image:
                preflight_env = _child_environment(source, runner_temp, docker_config, private_home)
                preflight_env["HTTP_TEST_IMAGE"] = requested_image
                preflight_env["KIND_EXPERIMENTAL_PROVIDER"] = "podman"
                try:
                    _call(
                        runner, ["bash", "tests/e2e-kind.sh", "--preflight-only"],
                        env=preflight_env, label="http-smoke-preflight", timeout=60,
                    )
                except LaneError:
                    smoke_failure_reason = "rootless_provider_preflight_failed"
                else:
                    asset_root = private_home / "envtest-assets"
                    try:
                        _call(
                            runner, [sys.executable, "tests/envtest/download_assets.py", str(asset_root)],
                            env=preflight_env, label="http-smoke-kubectl-asset", timeout=ASSET_DOWNLOAD_TIMEOUT,
                        )
                        kubectl_asset = asset_root / "envtest/kubectl"
                        if not kubectl_asset.is_file() or kubectl_asset.is_symlink() or not os.access(kubectl_asset, os.X_OK):
                            raise LaneError("verified_kubectl_asset_unavailable")
                        smoke_ready = True
                    except LaneError:
                        smoke_failure_reason = "verified_kubectl_asset_unavailable"
                if not smoke_ready:
                    for row in rows:
                        if row["http_smoke"]["status"] == "PENDING":
                            _set_smoke_status(row, "NOT RUN", smoke_failure_reason, requested_image)

            for row in rows:
                run_one(
                    row, runner_temp=runner_temp, render_root=render_root,
                    docker_config=docker_config, private_home=private_home,
                    source=child_source, helper=helper,
                    smoke_image=requested_image, smoke_ready=smoke_ready,
                    kubectl_asset=kubectl_asset, kubectl_version=kubectl_version,
                    runner=runner, verifier=verifier,
                )
                _write_report(report_path, rows, kubectl_version)
                _write_smoke_report(smoke_report_path, rows, requested_image, request_reason)
        finally:
            shutil.rmtree(private_home, ignore_errors=True)
    else:
        for row in rows:
            print(
                f"[kind-api] target={row['target_version']} actual_api_version=NOT-RUN "
                f"status=NOT-RUN reason={row['reason'].replace('_', '-')}",
                flush=True,
            )
            print(
                f"[http-smoke] target={row['target_version']} status=NOT-RUN "
                f"reason={row['http_smoke']['reason'].replace('_', '-')}",
                flush=True,
            )
    report = _write_report(report_path, rows, kubectl_version)
    smoke_report = _write_smoke_report(smoke_report_path, rows, requested_image, request_reason)
    _summary(report, smoke_report, source.get("GITHUB_STEP_SUMMARY"))
    if report["overall_status"] == "failed":
        return 1
    if smoke_requested and smoke_report["overall_status"] in {"failed", "not-run"}:
        return 1
    return 0


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, help="run-scoped JSON evidence output")
    parser.add_argument("--render-root", required=True, help="run-scoped render corpus output")
    parser.add_argument("--http-smoke-report", required=True, help="separate run-scoped HTTP smoke evidence output")
    args = parser.parse_args(argv)
    try:
        releases = VALIDATE_RELEASES(os.environ["RELEASES"])
        pins = load_image_pins()
        return run_matrix(
            releases, pins, report_path=args.report, render_root=args.render_root,
            smoke_report_path=args.http_smoke_report,
        )
    except (KeyError, json.JSONDecodeError, OSError, ValueError, LaneError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
