import copy
import json
import os
import pathlib
import runpy
import tempfile
import types
import unittest

import yaml


ROOT = pathlib.Path(__file__).resolve().parents[1]
RECOVERY = runpy.run_path(str(ROOT / "tests/ci-postgres-recovery.py"))
run_recovery = RECOVERY["run_recovery"]
verify_binding = RECOVERY["verify_job_kubeconfig_binding"]
identifiers = RECOVERY["identifiers"]
RecoverySafetyError = RECOVERY["RecoverySafetyError"]
OWNER_LABEL = RECOVERY["OWNER_LABEL"]
CONTEXT_ALIAS = RECOVERY["CONTEXT_ALIAS"]


def kind_config(run_id, matrix_id, server="https://127.0.0.1:6443"):
    names = identifiers(run_id, matrix_id)
    identity_name = f"kind-{names['kind_cluster']}"
    return {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": identity_name,
        "clusters": [{
            "name": identity_name,
            "cluster": {
                "server": server,
                "certificate-authority-data": "mock-ca-identity",
            },
        }],
        "contexts": [{
            "name": identity_name,
            "context": {"cluster": identity_name, "user": identity_name},
        }],
        "users": [{
            "name": identity_name,
            "user": {
                "client-certificate-data": "mock-client-certificate",
                "client-key-data": "mock-client-key",
            },
        }],
    }


class FakeCommandRunner:
    def __init__(self, run_id, matrix_id, *, clusters=None, current_context=CONTEXT_ALIAS,
                 namespace_exists=False, namespace_owner=None, cluster_owner=None,
                 reject_namespace_label=False, existing_database_count="0", kind_server=None):
        self.run_id = run_id
        self.matrix_id = matrix_id
        self.names = identifiers(run_id, matrix_id)
        self.cluster_name = self.names["cluster"]
        self.namespace = self.names["namespace"]
        self.kind_cluster = self.names["kind_cluster"]
        self.calls = []
        self.clusters = [self.kind_cluster] if clusters is None else clusters
        self.current_context = current_context
        self.namespace_exists = namespace_exists
        self.namespace_owner = namespace_owner
        self.cluster_owner = self.names["target_id"] if cluster_owner is None else cluster_owner
        self.reject_namespace_label = reject_namespace_label
        self.existing_database_count = existing_database_count
        self.kind_config = kind_config(run_id, matrix_id, server=kind_server or "https://127.0.0.1:6443")
        self.sql_statements = []
        self.restore_input = None
        self.chart_values = None

    @staticmethod
    def _result(stdout="", returncode=0, stderr=""):
        return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    @staticmethod
    def _strip_flags(argv):
        result = []
        index = 1
        while index < len(argv):
            if argv[index] in ("--kubeconfig", "--context"):
                index += 2
            else:
                result.append(argv[index])
                index += 1
        return result

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append((argv, kwargs))
        if argv[0] == "kind":
            if argv[1:] == ["get", "clusters"]:
                return self._result("\n".join(self.clusters) + ("\n" if self.clusters else ""))
            if argv[1:] == ["get", "kubeconfig", "--name", self.kind_cluster]:
                return self._result(yaml.safe_dump(self.kind_config, sort_keys=False))
            return self._result("", returncode=2, stderr="Unexpected kind request")
        if argv[0] == "helm":
            if "--values" in argv:
                self.chart_values = yaml.safe_load(pathlib.Path(argv[argv.index("--values") + 1]).read_text())
            return self._result()
        if argv[0] != "kubectl":
            return self._result(b"" if not kwargs.get("text", True) else "")

        command = self._strip_flags(argv)
        if command[:2] == ["config", "current-context"]:
            return self._result(self.current_context + "\n")
        if command[:3] == ["config", "get-contexts", "-o"]:
            return self._result(self.current_context + "\n")
        if command[:2] == ["get", "storageclass"]:
            return self._result(json.dumps({
                "metadata": {
                    "name": "standard",
                    "annotations": {"storageclass.kubernetes.io/is-default-class": "true"},
                },
                "provisioner": "rancher.io/local-path",
            }))
        if command[:2] == ["get", "crd"]:
            return self._result(json.dumps({"metadata": {"name": "clusters.postgresql.cnpg.io"}}))

        if command[:1] == ["-n"]:
            command = command[2:]
        if command[:2] == ["get", "deployment"]:
            return self._result(json.dumps({
                "metadata": {"name": "cnpg", "namespace": "cnpg-system"},
                "status": {"availableReplicas": 1},
            }))
        if command[:2] == ["get", "namespace"]:
            if not self.namespace_exists and "--ignore-not-found=true" in command:
                return self._result("")
            return self._result(json.dumps({
                "metadata": {
                    "name": self.namespace,
                    "labels": {OWNER_LABEL: self.namespace_owner or self.names["target_id"]},
                },
            }))
        if command[:2] == ["create", "namespace"]:
            self.namespace_exists = True
            self.namespace_owner = None
            return self._result()
        if command[:2] == ["label", "namespace"]:
            owner = command[3].split("=", 1)[1]
            self.namespace_owner = "other-run" if self.reject_namespace_label else owner
            return self._result()
        if command[:2] == ["get", "pvc"]:
            return self._result(json.dumps({"items": [
                {"status": {"phase": "Bound"}},
                {"status": {"phase": "Bound"}},
            ]}))
        if command[:2] == ["get", "cluster.postgresql.cnpg.io"]:
            return self._result(json.dumps({
                "metadata": {
                    "name": self.cluster_name,
                    "namespace": self.namespace,
                    "uid": "cluster-uid",
                    "labels": {OWNER_LABEL: self.cluster_owner},
                },
                "spec": {"instances": 2},
                "status": {"currentPrimary": f"{self.cluster_name}-1"},
            }))
        if command[:2] == ["get", "pod"]:
            return self._result(json.dumps({
                "metadata": {
                    "name": f"{self.cluster_name}-1",
                    "namespace": self.namespace,
                    "labels": {"cnpg.io/cluster": self.cluster_name},
                },
            }))
        if command[:1] == ["wait"]:
            return self._result()
        if command[:1] == ["exec"]:
            if "psql" in command:
                statement = command[-1]
                self.sql_statements.append(statement)
                if "SELECT count(*) FROM pg_database" in statement:
                    return self._result(f"{self.existing_database_count}\n")
                if "SELECT value FROM" in statement:
                    return self._result("logical-restore-verified\n")
                return self._result()
            if "pg_dump" in command:
                return self._result(b"offline-dump-bytes")
            if "pg_restore" in command:
                self.restore_input = kwargs.get("input")
                return self._result(b"")
        return self._result()


class PostgreSQLRecoverySafety(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.run_id = "123456789-2"
        self.matrix_id = "1-36"
        self.names = identifiers(self.run_id, self.matrix_id)
        self.kubeconfig = self.root / f"{self.names['kind_cluster']}.kubeconfig"
        dedicated_config = copy.deepcopy(kind_config(self.run_id, self.matrix_id))
        dedicated_config["current-context"] = CONTEXT_ALIAS
        dedicated_config["contexts"][0]["name"] = CONTEXT_ALIAS
        self.kubeconfig.write_text(yaml.safe_dump(dedicated_config, sort_keys=False), encoding="utf-8")
        self.kubeconfig.chmod(0o600)
        self.owner_marker = self.root / f"{self.names['kind_cluster']}.owner"
        self.owner_marker.write_text(
            f"{self.names['target_id']}\n{self.names['kind_cluster']}\nowned\n",
            encoding="utf-8",
        )
        self.environment = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_RUN_ID": "123456789",
            "GITHUB_RUN_ATTEMPT": "2",
            "CI_RUN_ID": self.run_id,
            "CI_MATRIX_VERSION": "1.36",
            "CI_MATRIX_ID": self.matrix_id,
            "CI_TARGET_ID": self.names["target_id"],
            "CI_CLUSTER_NAME": self.names["kind_cluster"],
            "CI_CONTEXT": CONTEXT_ALIAS,
            "CI_KIND_CONTEXT": f"kind-{self.names['kind_cluster']}",
            "CI_CLUSTER_OWNER_MARKER": str(self.owner_marker),
            "KUBECONFIG": str(self.kubeconfig),
            "RUNNER_TEMP": str(self.root),
            "HOME": str(self.root),
            "PATH": os.defpath,
        }

    def run_with(self, runner, **overrides):
        arguments = {
            "run_id": self.run_id,
            "matrix_id": self.matrix_id,
            "kubeconfig": str(self.kubeconfig),
            "owner_marker": str(self.owner_marker),
            "runner_temp": str(self.root),
            "command_runner": runner,
            "environ": self.environment,
        }
        arguments.update(overrides)
        return run_recovery(**arguments)

    @staticmethod
    def commands(runner):
        return [argv for argv, _ in runner.calls]

    def test_synthetic_restore_uses_unique_names_and_explicit_job_target(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id)
        result = self.run_with(runner)
        names = identifiers(self.run_id, self.matrix_id)

        self.assertTrue(result["verified"])
        self.assertEqual(result["namespace"], names["namespace"])
        self.assertEqual(result["cluster"], names["cluster"])
        self.assertEqual(result["source_database"], names["source_database"])
        self.assertEqual(result["restore_database"], names["restore_database"])
        self.assertNotEqual(names["source_database"], identifiers("123456789-3", self.matrix_id)["source_database"])
        self.assertNotEqual(names["source_database"], identifiers(self.run_id, "1-35")["source_database"])
        self.assertEqual(runner.restore_input, b"offline-dump-bytes")

        for argv, kwargs in runner.calls:
            if argv[0] == "kubectl":
                self.assertIn("--kubeconfig", argv)
                self.assertEqual(argv[argv.index("--kubeconfig") + 1], str(self.kubeconfig))
                if "config" not in argv:
                    self.assertIn("--context", argv)
                    self.assertEqual(argv[argv.index("--context") + 1], CONTEXT_ALIAS)
                self.assertEqual(kwargs["env"]["KUBECONFIG"], str(self.kubeconfig))
            if argv[0] == "helm":
                self.assertIn("--kubeconfig", argv)
                self.assertEqual(argv[argv.index("--kubeconfig") + 1], str(self.kubeconfig))

        self.assertEqual(set(runner.chart_values["services"]["postgresql"]), {names["cluster"]})
        self.assertEqual(
            runner.chart_values["services"]["postgresql"][names["cluster"]]["namespace"],
            names["namespace"],
        )
        self.assertEqual(runner.chart_values["global"]["clusterName"], f"ci-{names['target_id']}")
        self.assertEqual(
            runner.chart_values["global"]["platform"]["labels"]["common"][OWNER_LABEL],
            names["target_id"],
        )
        self.assertIs(
            runner.chart_values["services"]["postgresql"][names["cluster"]]["backup"]["enabled"],
            False,
        )

        commands = self.commands(runner)
        ownership_reads = [
            i for i, argv in enumerate(commands)
            if argv[0] == "kubectl" and "get" in argv and "cluster.postgresql.cnpg.io" in argv
        ]
        pod_reads = [i for i, argv in enumerate(commands) if argv[0] == "kubectl" and "get" in argv and "pod" in argv]
        sql_calls = [i for i, argv in enumerate(commands) if argv[0] == "kubectl" and "exec" in argv]
        self.assertTrue(ownership_reads and pod_reads and sql_calls)
        self.assertLess(max(ownership_reads + pod_reads), min(sql_calls))
        self.assertIn("SELECT count(*) FROM pg_database", runner.sql_statements[0])
        self.assertIn(names["source_database"], runner.sql_statements[0])
        self.assertIn(names["restore_database"], runner.sql_statements[0])

    def test_missing_owned_cluster_stops_before_kubernetes_calls(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, clusters=[])
        with self.assertRaisesRegex(RecoverySafetyError, "kind cluster is not present"):
            self.run_with(runner)
        self.assertEqual(self.commands(runner), [["kind", "get", "clusters"]])

    def test_mismatched_dedicated_kubeconfig_identity_stops_before_any_kubernetes_write(self):
        dedicated_config = yaml.safe_load(self.kubeconfig.read_text(encoding="utf-8"))
        dedicated_config["clusters"][0]["cluster"]["server"] = "https://wrong-target.invalid:6443"
        self.kubeconfig.write_text(yaml.safe_dump(dedicated_config, sort_keys=False), encoding="utf-8")
        runner = FakeCommandRunner(self.run_id, self.matrix_id)
        with self.assertRaisesRegex(RecoverySafetyError, "does not match the job-created kind cluster"):
            self.run_with(runner)
        self.assertEqual(
            self.commands(runner),
            [
                ["kind", "get", "clusters"],
                ["kind", "get", "kubeconfig", "--name", self.names["kind_cluster"]],
            ],
        )
        self.assertFalse(any(argv[0] in ("kubectl", "helm") for argv in self.commands(runner)))
        self.assertEqual(runner.sql_statements, [])

    def test_ambient_or_non_run_kubeconfig_is_rejected_before_commands(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id)
        ambient = self.root / "ambient-kubeconfig"
        ambient.write_text("ambient\n", encoding="utf-8")
        with self.assertRaisesRegex(RecoverySafetyError, "dedicated kind kubeconfig"):
            self.run_with(runner, kubeconfig=str(ambient))
        self.assertEqual(runner.calls, [])

    def test_existing_run_namespace_stops_before_any_write_or_sql(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, namespace_exists=True, namespace_owner="other-run")
        with self.assertRaisesRegex(RecoverySafetyError, "namespace already exists"):
            self.run_with(runner)
        commands = self.commands(runner)
        self.assertFalse(any(argv[0] == "helm" or "create" in argv or "label" in argv or "exec" in argv for argv in commands))

    def test_wrong_namespace_owner_stops_before_fixture_install_and_sql(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, reject_namespace_label=True)
        with self.assertRaisesRegex(RecoverySafetyError, "namespace is not owned"):
            self.run_with(runner)
        commands = self.commands(runner)
        self.assertFalse(any(argv[0] == "helm" or "exec" in argv for argv in commands))

    def test_wrong_cluster_owner_stops_before_sql(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, cluster_owner="another-run")
        with self.assertRaisesRegex(RecoverySafetyError, "not owned by this CI run"):
            self.run_with(runner)
        commands = self.commands(runner)
        self.assertTrue(any(argv[0] == "helm" for argv in commands))
        self.assertFalse(any("exec" in argv for argv in commands))

    def test_existing_database_names_refuse_sql_writes(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, existing_database_count="1")
        with self.assertRaisesRegex(RecoverySafetyError, "database name already exists"):
            self.run_with(runner)
        self.assertEqual(len(runner.sql_statements), 1)
        self.assertIn("SELECT count(*) FROM pg_database", runner.sql_statements[0])
        self.assertFalse(any("pg_dump" in argv or "pg_restore" in argv for argv in self.commands(runner)))

    def test_wrong_current_context_stops_before_target_mutation(self):
        runner = FakeCommandRunner(self.run_id, self.matrix_id, current_context="kind-other")
        with self.assertRaisesRegex(RecoverySafetyError, "current context is not the job context"):
            self.run_with(runner)
        commands = self.commands(runner)
        self.assertFalse(any("create" in argv or "label" in argv or argv[0] == "helm" for argv in commands))

    def test_owner_marker_mismatch_prevents_any_external_command(self):
        self.owner_marker.write_text(f"{self.run_id}\nplatform-ci\ncreating\n", encoding="utf-8")
        runner = FakeCommandRunner(self.run_id, self.matrix_id)
        with self.assertRaisesRegex(RecoverySafetyError, "ownership marker does not identify this run"):
            self.run_with(runner)
        self.assertEqual(runner.calls, [])

    def test_workflow_uses_run_scoped_cluster_and_identity_gated_cleanup(self):
        workflow = yaml.load(
            (ROOT / ".github/workflows/ci.yaml").read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        steps = workflow["jobs"]["kubernetes"]["steps"]
        allocation = next(step for step in steps if step.get("name") == "Allocate the job-owned kubeconfig and cluster marker")
        create = next(step for step in steps if step.get("name") == "Create disposable cluster")
        operator = next(step for step in steps if step.get("name") == "Install pinned CloudNativePG operator only")
        instance = next(step for step in steps if step.get("name") == "Install PostgreSQL instance independently")
        recovery = next(step for step in steps if step.get("name") == "Verify synthetic PostgreSQL logical recovery in the job-owned cluster")
        cleanup = steps[-1]

        self.assertLess(steps.index(allocation), steps.index(create))
        self.assertLess(steps.index(create), steps.index(operator))
        self.assertLess(steps.index(operator), steps.index(instance))
        self.assertLess(steps.index(instance), steps.index(recovery))
        self.assertIn("GITHUB_RUN_ID", allocation["run"])
        self.assertIn("GITHUB_RUN_ATTEMPT", allocation["run"])
        self.assertIn("KIND_MATRIX_VERSION", allocation.get("env", {}))
        self.assertIn('cluster_name="platform-ci-${target_id}"', allocation["run"])
        self.assertEqual(recovery["if"], "needs.scope.outputs.full == 'true' || fromJSON(needs.scope.outputs.runtime).databases")
        self.assertIn('kind create cluster --name "$CI_CLUSTER_NAME" --kubeconfig "$KUBECONFIG"', create["run"])
        self.assertIn('verify_job_kubeconfig_binding', create["run"])
        self.assertLess(create["run"].index("kind create cluster"), create["run"].index("verify_job_kubeconfig_binding"))
        self.assertLess(create["run"].rindex("verify_job_kubeconfig_binding"), create["run"].index("owned\\n"))
        self.assertNotIn("creating\\n", create["run"])
        self.assertIn('--kubeconfig "$KUBECONFIG"', operator["run"])
        self.assertIn('runpy.run_path("tests/ci-postgres-recovery.py")', recovery["run"])
        self.assertIn('matrix_id=os.environ["CI_MATRIX_ID"]', recovery["run"])
        self.assertNotIn("scripts/ci-postgres-recovery.py", recovery["run"])
        self.assertIn('marker_state" != "owned"', cleanup["run"])
        self.assertIn("verify_job_kubeconfig_binding", cleanup["run"])
        self.assertLess(cleanup["run"].index("verify_job_kubeconfig_binding"), cleanup["run"].index("kind delete cluster"))
        self.assertFalse((ROOT / "scripts/ci-postgres-recovery.py").exists())


if __name__ == "__main__":
    unittest.main()
