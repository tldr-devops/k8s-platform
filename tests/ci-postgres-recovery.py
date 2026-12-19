"""Internal recovery helper invoked only by the owned Kubernetes CI job.

This module intentionally has no command-line entry point. The workflow passes
the job-created kubeconfig and run identity directly; no ambient context or
caller-selectable namespace, cluster, or database target is supported.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chart_paths import resolve_chart


CLUSTER_PREFIX = "platform-ci"
CONTEXT_ALIAS = "kind-platform-ci"
FIXTURE_NAMESPACE = "platform-ci-data"
FIXTURE_CLUSTER = "ci-postgres"
CNPG_NAMESPACE = "cnpg-system"
OWNER_LABEL = "platform.example.org/ci-run-id"
STORAGE_CLASS = "standard"
STORAGE_PROVISIONER = "rancher.io/local-path"
SENTINEL_TABLE = "platform_ci_recovery_sentinel"
SENTINEL_VALUE = "logical-restore-verified"


class RecoverySafetyError(RuntimeError):
    """The job target or fixture cannot be proven safe for recovery testing."""


def identifiers(run_id, matrix_id):
    """Return bounded, DNS-safe names derived only from this run and matrix job."""
    if not isinstance(run_id, str) or not re.fullmatch(r"[0-9]+-[0-9]+", run_id):
        raise RecoverySafetyError("Recovery run identity is not a GitHub run/attempt pair")
    if not isinstance(matrix_id, str) or not re.fullmatch(r"[0-9]+-[0-9]+", matrix_id):
        raise RecoverySafetyError("Recovery matrix identity is not a Kubernetes minor pair")
    target_id = f"{run_id}-{matrix_id}"
    return {
        "run_id": run_id,
        "matrix_id": matrix_id,
        "target_id": target_id,
        "kind_cluster": f"{CLUSTER_PREFIX}-{target_id}",
        "namespace": f"{FIXTURE_NAMESPACE}-{target_id}",
        "cluster": f"{FIXTURE_CLUSTER}-{target_id}",
        "release": f"pgrec-{target_id}",
        "source_database": f"pgrec_source_{target_id.replace('-', '_')}",
        "restore_database": f"pgrec_restored_{target_id.replace('-', '_')}",
    }


def _job_target(run_id, matrix_id, kubeconfig, owner_marker, runner_temp, environ,
                *, context_name=None, require_owner_marker=True):
    expected_run_id = f"{environ.get('GITHUB_RUN_ID', '')}-{environ.get('GITHUB_RUN_ATTEMPT', '')}"
    if environ.get("GITHUB_ACTIONS") != "true" or run_id != expected_run_id:
        raise RecoverySafetyError("Recovery must run for the current GitHub Actions job identity")
    matrix_version = environ.get("CI_MATRIX_VERSION", "")
    expected_matrix_id = matrix_version.replace(".", "-")
    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+", matrix_version)
        or matrix_id != expected_matrix_id
        or environ.get("CI_MATRIX_ID") != matrix_id
    ):
        raise RecoverySafetyError("Recovery matrix identity does not match the current CI job")

    names = identifiers(run_id, matrix_id)
    kind_cluster_name = names["kind_cluster"]
    expected_context = f"kind-{kind_cluster_name}"
    if environ.get("CI_RUN_ID") != run_id or environ.get("CI_TARGET_ID") != names["target_id"]:
        raise RecoverySafetyError("CI run identity does not match the workflow event")
    if environ.get("CI_CLUSTER_NAME") != kind_cluster_name:
        raise RecoverySafetyError("CI cluster name does not match the current run and matrix job")
    if environ.get("CI_CONTEXT") != CONTEXT_ALIAS:
        raise RecoverySafetyError("CI context alias differs from the fixed job configuration")
    if environ.get("CI_KIND_CONTEXT") != expected_context:
        raise RecoverySafetyError("Kind-generated context does not match the run-scoped cluster")

    temporary = Path(runner_temp)
    if not temporary.is_absolute() or not temporary.is_dir():
        raise RecoverySafetyError("GitHub runner temporary directory is unavailable")
    expected_config = temporary / f"{kind_cluster_name}.kubeconfig"
    config = Path(kubeconfig)
    try:
        config_matches = config.resolve(strict=True) == expected_config.resolve()
    except OSError:
        config_matches = False
    if config.is_symlink() or not config.is_file() or not config_matches:
        raise RecoverySafetyError("Recovery requires this job's dedicated kind kubeconfig")

    expected_marker = temporary / f"{kind_cluster_name}.owner"
    marker = None
    if require_owner_marker:
        marker = Path(owner_marker)
        try:
            marker_matches = marker.resolve(strict=True) == expected_marker.resolve()
        except OSError:
            marker_matches = False
        if marker.is_symlink() or not marker_matches:
            raise RecoverySafetyError("Recovery requires this job's cluster-ownership marker")
        try:
            marker_contents = marker.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise RecoverySafetyError("The CI cluster ownership marker cannot be read") from exc
        if marker_contents != [names["target_id"], kind_cluster_name, "owned"]:
            raise RecoverySafetyError("The CI cluster ownership marker does not identify this run")
    elif owner_marker is not None and Path(owner_marker) != expected_marker:
        raise RecoverySafetyError("CI cluster marker path differs from the current run target")

    if Path(environ.get("KUBECONFIG", "")) != config:
        raise RecoverySafetyError("The job environment does not point at the dedicated kubeconfig")

    chosen_context = CONTEXT_ALIAS if context_name is None else context_name
    if chosen_context not in (CONTEXT_ALIAS, expected_context):
        raise RecoverySafetyError("Kubeconfig context is not one of this run's kind contexts")
    if context_name is not None and environ.get("CI_CONTEXT") != CONTEXT_ALIAS:
        raise RecoverySafetyError("Kubeconfig context alias is not authorized by this CI job")

    for key in ("namespace", "cluster", "release"):
        if len(names[key]) > 48 or not re.fullmatch(r"[a-z][a-z0-9-]*[a-z0-9]", names[key]):
            raise RecoverySafetyError(f"Derived {key} name is outside its Kubernetes limit")
    for key in ("source_database", "restore_database"):
        if len(names[key]) > 63 or not re.fullmatch(r"[a-z][a-z0-9_]*", names[key]):
            raise RecoverySafetyError(f"Derived {key} name is outside PostgreSQL identifier limits")

    process_env = {
        "PATH": environ.get("PATH", os.defpath),
        "HOME": environ.get("HOME", str(temporary)),
        "KUBECONFIG": str(config),
    }
    if environ.get("KIND_EXPERIMENTAL_PROVIDER"):
        process_env["KIND_EXPERIMENTAL_PROVIDER"] = environ["KIND_EXPERIMENTAL_PROVIDER"]
    return {
        **names,
        "kubeconfig": config,
        "runner_temp": temporary,
        "owner_marker": marker or expected_marker,
        "context": chosen_context,
        "context_alias": CONTEXT_ALIAS,
        "kind_context": expected_context,
        "cluster_name": kind_cluster_name,
        "process_env": process_env,
    }


def _execute(target, command_runner, argv, *, purpose, timeout=45, binary=False, input_data=None):
    result = command_runner(
        argv,
        cwd=ROOT,
        env=target["process_env"],
        capture_output=True,
        text=not binary,
        timeout=timeout,
        check=False,
        input=input_data,
    )
    if result.returncode:
        raise RecoverySafetyError(f"{purpose} failed with exit {result.returncode}")
    return result


def _kubectl(target, command_runner, *args, purpose, timeout=45, binary=False, input_data=None):
    argv = [
        "kubectl", "--kubeconfig", str(target["kubeconfig"]),
        "--context", target["context"], *args,
    ]
    return _execute(
        target, command_runner, argv, purpose=purpose, timeout=timeout,
        binary=binary, input_data=input_data,
    )


def _get_json(target, command_runner, *args, namespace=None, purpose):
    command = ["get", *args, "-o", "json"]
    if namespace:
        command = ["-n", namespace, *command]
    result = _kubectl(target, command_runner, *command, purpose=purpose)
    try:
        document = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RecoverySafetyError(f"{purpose} returned invalid JSON") from exc
    if not isinstance(document, dict):
        raise RecoverySafetyError(f"{purpose} returned an unexpected object")
    return document


def _kubeconfig_identity(document, context_name, cluster_id):
    """Project a kubeconfig to the non-logged cluster and client identity."""
    if not isinstance(document, dict) or document.get("current-context") != context_name:
        raise RecoverySafetyError("Kubeconfig current context does not match the expected job context")
    contexts = document.get("contexts", [])
    if not isinstance(contexts, list) or len(contexts) != 1 or contexts[0].get("name") != context_name:
        raise RecoverySafetyError("Kubeconfig contains an unexpected context inventory")
    context = contexts[0].get("context", {})
    cluster_name = context.get("cluster")
    user_name = context.get("user")
    expected_identity_name = f"kind-{cluster_id}"
    if cluster_name != expected_identity_name or user_name != expected_identity_name:
        raise RecoverySafetyError("Kubeconfig context does not reference the expected kind identities")

    clusters = document.get("clusters", [])
    users = document.get("users", [])
    cluster_matches = [item.get("cluster") for item in clusters if item.get("name") == cluster_name]
    user_matches = [item.get("user") for item in users if item.get("name") == user_name]
    if len(clusters) != 1 or len(users) != 1 or len(cluster_matches) != 1 or len(user_matches) != 1:
        raise RecoverySafetyError("Kubeconfig cluster or user inventory is ambiguous")
    cluster = cluster_matches[0]
    user = user_matches[0]
    if (
        not cluster.get("server")
        or not (cluster.get("certificate-authority-data") or cluster.get("certificate-authority"))
        or not (user.get("client-certificate-data") or user.get("client-certificate"))
        or not (user.get("client-key-data") or user.get("client-key"))
    ):
        raise RecoverySafetyError("Kubeconfig lacks the expected kind API or client identity")
    # These objects include credentials. Compare in memory only; never log or return them.
    return {"cluster_name": cluster_name, "cluster": cluster, "user_name": user_name, "user": user}


def _verify_kubeconfig_binding(target, command_runner):
    result = _execute(
        target, command_runner, ["kind", "get", "clusters"],
        purpose="Kind cluster ownership check",
    )
    if target["cluster_name"] not in result.stdout.splitlines():
        raise RecoverySafetyError("The job-owned kind cluster is not present")

    independent = _execute(
        target, command_runner,
        ["kind", "get", "kubeconfig", "--name", target["cluster_name"]],
        purpose="Independent kind kubeconfig identity",
    )
    try:
        kind_config = yaml.safe_load(independent.stdout)
        job_config = yaml.safe_load(target["kubeconfig"].read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RecoverySafetyError("Could not read the dedicated or independent kind kubeconfig") from exc
    kind_identity = _kubeconfig_identity(kind_config, target["kind_context"], target["cluster_name"])
    job_identity = _kubeconfig_identity(job_config, target["context"], target["cluster_name"])
    if kind_identity != job_identity:
        raise RecoverySafetyError("Dedicated kubeconfig identity does not match the job-created kind cluster")

    current = _execute(
        target, command_runner,
        ["kubectl", "--kubeconfig", str(target["kubeconfig"]), "config", "current-context"],
        purpose="Dedicated kubeconfig current-context check",
    )
    if current.stdout.strip() != target["context"]:
        raise RecoverySafetyError("The dedicated kubeconfig current context is not the job context")
    contexts = _execute(
        target, command_runner,
        ["kubectl", "--kubeconfig", str(target["kubeconfig"]), "config", "get-contexts", "-o", "name"],
        purpose="Dedicated kubeconfig context inventory",
    )
    if contexts.stdout.splitlines() != [target["context"]]:
        raise RecoverySafetyError("The dedicated kubeconfig contains an unexpected context")


def _verify_job_cluster(target, command_runner):
    _verify_kubeconfig_binding(target, command_runner)

    storage = _get_json(
        target, command_runner, "storageclass", STORAGE_CLASS,
        purpose="Disposable StorageClass verification",
    )
    annotations = storage.get("metadata", {}).get("annotations", {})
    if (
        storage.get("metadata", {}).get("name") != STORAGE_CLASS
        or annotations.get("storageclass.kubernetes.io/is-default-class") != "true"
        or storage.get("provisioner") != STORAGE_PROVISIONER
    ):
        raise RecoverySafetyError("The pinned kind standard StorageClass is not the expected default")

    crd = _get_json(
        target, command_runner, "crd", "clusters.postgresql.cnpg.io",
        purpose="CloudNativePG CRD verification",
    )
    if crd.get("metadata", {}).get("name") != "clusters.postgresql.cnpg.io":
        raise RecoverySafetyError("CloudNativePG CRD identity did not match")
    deployment = _get_json(
        target, command_runner, "deployment", "cnpg", namespace=CNPG_NAMESPACE,
        purpose="CloudNativePG operator verification",
    )
    if (
        deployment.get("metadata", {}).get("name") != "cnpg"
        or deployment.get("metadata", {}).get("namespace") != CNPG_NAMESPACE
        or int(deployment.get("status", {}).get("availableReplicas", 0)) < 1
    ):
        raise RecoverySafetyError("CloudNativePG operator is not available")

    namespace = _kubectl(
        target, command_runner, "get", "namespace", target["namespace"],
        "-o", "json", "--ignore-not-found=true",
        purpose="Run namespace collision check",
    )
    if namespace.stdout.strip():
        raise RecoverySafetyError("Run-scoped recovery namespace already exists; refusing reuse")


def verify_job_kubeconfig_binding(*, run_id, matrix_id, kubeconfig, owner_marker,
                                  runner_temp, context_name=None,
                                  command_runner=subprocess.run, environ=None):
    """Read-only identity check used after Kind creation and again during cleanup."""
    environ = os.environ if environ is None else environ
    target = _job_target(
        run_id, matrix_id, kubeconfig, owner_marker, runner_temp, environ,
        context_name=context_name, require_owner_marker=False,
    )
    _verify_kubeconfig_binding(target, command_runner)
    return {"cluster": target["cluster_name"], "context": target["context"], "verified": True}


def _fixture_values(target):
    fixture_path = ROOT / "tests/fixtures/postgresql.yaml"
    fixture = yaml.safe_load(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(fixture, dict) or fixture.get("global", {}).get("environment") != "test":
        raise RecoverySafetyError("The fixed PostgreSQL test fixture has changed unexpectedly")
    services = fixture.get("services", {}).get("postgresql", {})
    if set(services) != {FIXTURE_CLUSTER}:
        raise RecoverySafetyError("The recovery fixture must derive from the fixed CI PostgreSQL instance")
    instance = services.pop(FIXTURE_CLUSTER)
    if (
        instance.get("namespace") != FIXTURE_NAMESPACE
        or instance.get("instances") != 2
        or instance.get("storage") != "1Gi"
        or instance.get("backup", {}).get("enabled") is not False
        or fixture.get("global", {}).get("storageClass") != STORAGE_CLASS
    ):
        raise RecoverySafetyError("The fixed PostgreSQL fixture no longer matches its reviewed CI profile")

    instance["namespace"] = target["namespace"]
    services[target["cluster"]] = instance
    fixture["global"]["clusterName"] = f"ci-{target['target_id']}"
    labels = fixture["global"].setdefault("platform", {}).setdefault("labels", {})
    labels.setdefault("prefix", "platform.example.org")
    labels.setdefault("common", {})[OWNER_LABEL] = target["target_id"]
    return fixture


def _write_fixture_values(target):
    path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".yaml",
            prefix=f"pg-recovery-{target['target_id']}-", dir=target["runner_temp"], delete=False,
        ) as stream:
            path = Path(stream.name)
            yaml.safe_dump(_fixture_values(target), stream, sort_keys=False)
        os.chmod(path, 0o600)
        return path
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def _sql(target, command_runner, pod, database, statement, *, purpose):
    return _kubectl(
        target, command_runner, "-n", target["namespace"], "exec", pod,
        "-c", "postgres", "--", "psql", "-U", "postgres", "-d", database,
        "-v", "ON_ERROR_STOP=1", "-tAc", statement,
        purpose=purpose,
    )


def _verify_namespace_owner(target, command_runner):
    namespace = _get_json(
        target, command_runner, "namespace", target["namespace"],
        purpose="Run namespace ownership verification",
    )
    if (
        namespace.get("metadata", {}).get("name") != target["namespace"]
        or namespace.get("metadata", {}).get("labels", {}).get(OWNER_LABEL) != target["target_id"]
    ):
        raise RecoverySafetyError("Recovery namespace is not owned by this CI run")
    return namespace


def _verify_namespace_and_primary(target, command_runner):
    _verify_namespace_owner(target, command_runner)

    cluster = _get_json(
        target, command_runner, "cluster.postgresql.cnpg.io", target["cluster"],
        namespace=target["namespace"], purpose="Run PostgreSQL Cluster ownership verification",
    )
    metadata = cluster.get("metadata", {})
    primary = cluster.get("status", {}).get("currentPrimary")
    if (
        metadata.get("name") != target["cluster"]
        or metadata.get("namespace") != target["namespace"]
        or metadata.get("labels", {}).get(OWNER_LABEL) != target["target_id"]
        or cluster.get("spec", {}).get("instances") != 2
        or not isinstance(primary, str)
        or not primary
    ):
        raise RecoverySafetyError("PostgreSQL Cluster is not owned by this CI run or not ready")

    pod = _get_json(
        target, command_runner, "pod", primary, namespace=target["namespace"],
        purpose="Primary pod ownership verification",
    )
    pod_metadata = pod.get("metadata", {})
    if (
        pod_metadata.get("name") != primary
        or pod_metadata.get("namespace") != target["namespace"]
        or pod_metadata.get("labels", {}).get("cnpg.io/cluster") != target["cluster"]
    ):
        raise RecoverySafetyError("Selected primary pod does not belong to the run-owned Cluster")
    return primary


def run_recovery(*, run_id, matrix_id, kubeconfig, owner_marker, runner_temp,
                 command_runner=subprocess.run, environ=None):
    """Run synthetic logical dump/restore only inside the matching CI-owned cluster."""
    environ = os.environ if environ is None else environ
    target = _job_target(
        run_id, matrix_id, kubeconfig, owner_marker, runner_temp, environ,
        context_name=CONTEXT_ALIAS, require_owner_marker=True,
    )
    _verify_job_cluster(target, command_runner)

    _kubectl(
        target, command_runner, "create", "namespace", target["namespace"],
        purpose="Create run-scoped recovery namespace",
    )
    _kubectl(
        target, command_runner, "label", "namespace", target["namespace"],
        f"{OWNER_LABEL}={target['target_id']}",
        purpose="Label run-scoped recovery namespace",
    )
    _verify_namespace_owner(target, command_runner)

    values_path = _write_fixture_values(target)
    try:
        chart_path = resolve_chart("postgresql")
        _execute(
            target, command_runner,
            [
                "helm", "install", target["release"], str(chart_path),
                "--kubeconfig", str(target["kubeconfig"]), "--kube-context", target["context"],
                "--namespace", target["namespace"], "--values", str(values_path),
                "--wait", "--timeout", "8m",
            ],
            purpose="Install the fixed PostgreSQL recovery fixture",
            timeout=600,
        )
    finally:
        values_path.unlink(missing_ok=True)

    _kubectl(
        target, command_runner, "-n", target["namespace"], "wait",
        "--for=condition=Ready", f"cluster/{target['cluster']}", "--timeout=600s",
        purpose="Wait for run-owned PostgreSQL Cluster",
        timeout=620,
    )
    pvcs = _get_json(
        target, command_runner, "pvc", namespace=target["namespace"],
        purpose="Recovery PVC readiness verification",
    ).get("items", [])
    if len(pvcs) != 2 or any(item.get("status", {}).get("phase") != "Bound" for item in pvcs):
        raise RecoverySafetyError("Run-owned PostgreSQL PVCs are not all bound")

    # Ownership and primary-pod linkage are rechecked after fixture creation and
    # immediately before the first SQL operation. All DB identifiers are unique.
    primary = _verify_namespace_and_primary(target, command_runner)
    names = target
    existing = _sql(
        target, command_runner, primary, "postgres",
        "SELECT count(*) FROM pg_database WHERE datname IN "
        f"('{names['source_database']}', '{names['restore_database']}');",
        purpose="Check recovery database names before writes",
    )
    if existing.stdout.strip() != "0":
        raise RecoverySafetyError("Run-scoped recovery database name already exists; refusing writes")

    _sql(
        target, command_runner, primary, "postgres",
        f"CREATE DATABASE {names['source_database']};",
        purpose="Create synthetic source database",
    )
    _sql(
        target, command_runner, primary, names["source_database"],
        f"CREATE TABLE {SENTINEL_TABLE}(id text PRIMARY KEY, value text NOT NULL); "
        f"INSERT INTO {SENTINEL_TABLE} VALUES ('{target['target_id']}', '{SENTINEL_VALUE}');",
        purpose="Write synthetic recovery sentinel",
    )

    dump = _execute(
        target, command_runner,
        [
            "kubectl", "--kubeconfig", str(target["kubeconfig"]), "--context", target["context"],
            "-n", target["namespace"], "exec", primary, "-c", "postgres", "--",
            "pg_dump", "-U", "postgres", "-Fc", names["source_database"],
        ],
        purpose="Create in-memory logical dump", timeout=180, binary=True,
    )
    _sql(
        target, command_runner, primary, "postgres",
        f"CREATE DATABASE {names['restore_database']};",
        purpose="Create isolated restore database",
    )
    _kubectl(
        target, command_runner, "-n", target["namespace"], "exec", "-i", primary,
        "-c", "postgres", "--", "pg_restore", "-U", "postgres", "-d",
        names["restore_database"], "--exit-on-error",
        purpose="Restore logical dump into isolated database", timeout=240,
        binary=True, input_data=dump.stdout,
    )
    verified = _sql(
        target, command_runner, primary, names["restore_database"],
        f"SELECT value FROM {SENTINEL_TABLE} WHERE id = '{target['target_id']}';",
        purpose="Verify restored synthetic sentinel",
    )
    if verified.stdout.strip() != SENTINEL_VALUE:
        raise RecoverySafetyError("Restored synthetic sentinel did not match")
    return {
        "namespace": target["namespace"],
        "cluster": target["cluster"],
        "source_database": target["source_database"],
        "restore_database": target["restore_database"],
        "verified": True,
    }
