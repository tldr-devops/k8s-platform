import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
HELM_KUBE_VERSION = "1.35.0"
sys.path.insert(0, str(ROOT / "scripts"))
from chart_paths import build_index


def helm_template(command, **kwargs):
    """Run documentation renders against the repository's supported Kube matrix."""
    return subprocess.run(helm_template_command(command), **kwargs)


def helm_template_command(command):
    command = list(command)
    if "--kube-version" not in command:
        command.extend(("--kube-version", HELM_KUBE_VERSION))
    return command


class DocumentationContracts(unittest.TestCase):
    def test_ci_prepares_locked_chart_dependencies_before_helm_documentation_tests(self):
        workflow = yaml.load(
            (ROOT / ".github/workflows/ci.yaml").read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        steps = workflow["jobs"]["scope"]["steps"]
        helm_install = next(i for i, step in enumerate(steps)
                            if step.get("run") == "bash scripts/ci-install-tools.sh helm")
        docs_tests = next(i for i, step in enumerate(steps)
                          if step.get("name") == "Validate local documentation links and catalog inventory")
        prepare = steps[docs_tests - 1]
        self.assertEqual(prepare.get("name"), "Build locked dependencies for documentation render charts")
        self.assertLess(helm_install, docs_tests - 1)
        self.assertIn("scripts/ci-chart-tests.py --build-only --targets-json", prepare["run"])
        self.assertIn('"applications"', prepare["run"])
        self.assertIn('"telemetry-agent-standalone"', prepare["run"])
        self.assertIn("test_documentation.py", steps[docs_tests]["run"])

    def test_helm_template_helper_pins_default_and_preserves_intentional_version(self):
        default = ["helm", "template", "example", "chart"]
        self.assertEqual(
            helm_template_command(default),
            [*default, "--kube-version", HELM_KUBE_VERSION],
        )
        intentional = [*default, "--kube-version", "1.36.0"]
        self.assertEqual(helm_template_command(intentional), intentional)

    def test_portable_public_base_keeps_environment_bindings_in_overlays(self):
        example = ROOT / "examples/02-portable-application"
        base = yaml.safe_load((example / "base-values.yaml").read_text())
        env_a = yaml.safe_load((example / "environment-a.yaml").read_text())["deployments"]["web"]
        env_b = yaml.safe_load((example / "environment-b.yaml").read_text())["deployments"]["web"]

        base_workload = base["deployments"]["web"]
        base_spec = base_workload["spec"]["template"]["spec"]
        base_env = {item["name"]: item for item in base_spec["containers"][0]["env"]}
        # A standard Secret reference is portable input; environment-specific
        # endpoint, namespace, and resource names belong in the overlays.
        self.assertNotIn("namespace", base_workload)
        self.assertNotIn("DATABASE_HOST", base_env)
        self.assertNotIn("DATABASE_PORT", base_env)
        self.assertNotIn("DATABASE_NAME", base_env)
        self.assertEqual(base_env["DATABASE_PASSWORD"]["valueFrom"]["secretKeyRef"], {
            "name": "database-credentials", "key": "password",
        })
        self.assertEqual(base_spec["volumes"][0]["persistentVolumeClaim"]["claimName"], "app-data")

        for overlay, expected in (
            (env_a, ("environment-a", "postgresql-rw.database.svc.cluster.local", "database-credentials-a", "app-data-a")),
            (env_b, ("environment-b", "postgres.example.invalid", "database-credentials-b", "app-data-b")),
        ):
            env = {item["name"]: item for item in overlay["spec"]["template"]["spec"]["containers"][0]["env"]}
            self.assertEqual(overlay["namespace"], expected[0])
            self.assertEqual(env["DATABASE_HOST"]["value"], expected[1])
            self.assertEqual(env["DATABASE_PORT"]["value"], "5432")
            self.assertEqual(env["DATABASE_NAME"]["value"], "app")
            self.assertEqual(env["DATABASE_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"], expected[2])
            self.assertEqual(overlay["spec"]["template"]["spec"]["volumes"][0]["persistentVolumeClaim"]["claimName"], expected[3])

    def test_existing_and_managed_broker_bindings_are_separate(self):
        index = build_index()
        fixtures = {
            "kafka": ("kafka", "ci-kafka", "platform-ci-data", "KAFKA_BOOTSTRAP_SERVERS", "ci-kafka-kafka-bootstrap.platform-ci-data.svc:9093"),
            "rabbitmq": ("rabbitmq", "ci-rabbit", "platform-ci-data", "AMQP_URL", "amqps://ci-rabbit.platform-ci-data.svc:5671"),
        }
        app_values = {"deployments": {"worker": {
            "namespace": "workloads",
            "spec": {
                "replicas": 1,
                "selector": {"matchLabels": {"app": "worker"}},
                "template": {"metadata": {"labels": {"app": "worker"}}, "spec": {
                    "containers": [{"name": "worker", "image": "example.invalid/worker:replace-me", "env": [
                        {"name": "KAFKA_BOOTSTRAP_SERVERS", "value": fixtures["kafka"][4]},
                        {"name": "KAFKA_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "kafka-client-credentials", "key": "password"}}},
                        {"name": "AMQP_URL", "value": fixtures["rabbitmq"][4]},
                        {"name": "AMQP_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "rabbitmq-client-credentials", "key": "password"}}},
                    ]}],
                }},
            },
        }}}
        with tempfile.TemporaryDirectory() as output:
            values_file = pathlib.Path(output) / "app.yaml"
            values_file.write_text(yaml.safe_dump(app_values), encoding="utf-8")
            app_result = helm_template(
                ["helm", "template", "worker", str(index["applications"]), "-f", str(values_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
            managed = {}
            for broker, (chart, instance, namespace, *_rest) in fixtures.items():
                result = helm_template(
                    ["helm", "template", f"{broker}-instances", str(index[broker]),
                     "--namespace", "platform-ci", "-f", str(ROOT / f"tests/fixtures/{broker}.yaml")],
                    cwd=ROOT, text=True, capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                managed[broker] = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
                self.assertTrue(any(doc.get("metadata", {}).get("name") == instance
                                    and doc.get("metadata", {}).get("namespace") == namespace
                                    for doc in managed[broker]))
        self.assertEqual(app_result.returncode, 0, app_result.stderr)
        app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
        deployment = next(doc for doc in app_docs if doc["kind"] == "Deployment")
        env = {item["name"]: item for item in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
        for broker, (_chart, _instance, _namespace, endpoint_key, endpoint) in fixtures.items():
            with self.subTest(broker=broker):
                self.assertEqual(env[endpoint_key]["value"], endpoint)
                secret_key = "KAFKA_PASSWORD" if broker == "kafka" else "AMQP_PASSWORD"
                self.assertEqual(env[secret_key]["valueFrom"]["secretKeyRef"]["name"],
                                 "kafka-client-credentials" if broker == "kafka" else "rabbitmq-client-credentials")
                self.assertNotIn("value", env[secret_key])
                self.assertFalse(any(doc.get("kind") in {"Kafka", "KafkaNodePool", "KafkaUser", "RabbitmqCluster"}
                                     for doc in app_docs))

    def test_application_lifecycle_is_separate_from_external_and_managed_buckets(self):
        index = build_index()
        external_binding = "archive-existing"
        app_values = {
            "deployments": {"worker": {"namespace": "workloads", "spec": {
                "replicas": 1,
                "selector": {"matchLabels": {"app": "worker"}},
                "template": {"metadata": {"labels": {"app": "worker"}}, "spec": {
                    "containers": [{"name": "worker", "image": "example.invalid/worker:replace-me",
                                     "env": [{"name": "OBJECT_BUCKET", "value": external_binding}]}],
                }},
            }}}}
        object_storage_values = {
            "enabled": True,
            "buckets": {"reports": {"namespace": "storage", "storageClassName": "synthetic-object-class"}},
        }
        with tempfile.TemporaryDirectory() as output:
            app_file = pathlib.Path(output) / "app.yaml"
            app_file.write_text(yaml.safe_dump(app_values), encoding="utf-8")
            app_result = helm_template(
                ["helm", "template", "worker", str(index["applications"]), "--values", str(app_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
            bucket_file = pathlib.Path(output) / "buckets.yaml"
            bucket_file.write_text(yaml.safe_dump(object_storage_values), encoding="utf-8")
            bucket_result = helm_template(
                ["helm", "template", "object-storage", str(index["object-storage"]), "--values", str(bucket_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
        self.assertEqual(app_result.returncode, 0, app_result.stderr)
        self.assertEqual(bucket_result.returncode, 0, bucket_result.stderr)
        app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
        deployment = next(doc for doc in app_docs if doc["kind"] == "Deployment")
        env = {item["name"]: item for item in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
        self.assertEqual(env["OBJECT_BUCKET"]["value"], external_binding)
        self.assertFalse(any(doc["kind"] == "ObjectBucketClaim" for doc in app_docs))

        bucket_docs = [doc for doc in yaml.safe_load_all(bucket_result.stdout) if doc]
        claim = next(doc for doc in bucket_docs if doc["kind"] == "ObjectBucketClaim")
        self.assertEqual(claim["metadata"]["name"], "reports")
        self.assertEqual(claim["metadata"]["namespace"], "storage")
        self.assertEqual(claim["spec"]["storageClassName"], "synthetic-object-class")
        self.assertEqual(claim["spec"]["generateBucketName"], "reports")
        self.assertEqual(claim["metadata"]["annotations"]["helm.sh/resource-policy"], "keep")
        self.assertEqual(claim["metadata"]["annotations"]["argocd.argoproj.io/sync-options"], "Prune=confirm,Delete=confirm")
        self.assertFalse(any(doc["kind"] == "Deployment" for doc in bucket_docs))

    def test_application_pvc_reference_is_independent_of_storage_class_defaults(self):
        index = build_index()
        claim = "shared-data"
        app_values = {
            "deployments": {"worker": {"spec": {
                "replicas": 1,
                "selector": {"matchLabels": {"app": "worker"}},
                "template": {"metadata": {"labels": {"app": "worker"}}, "spec": {
                    "containers": [{"name": "worker", "image": "example.invalid/worker:replace-me"}],
                    "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": claim}}],
                }},
            }}}}
        storage_values = {
            "enabled": True,
            "storageClasses": {"fast-rwo": {"spec": {
                "provisioner": "example.invalid/csi",
                "reclaimPolicy": "Retain",
                "volumeBindingMode": "WaitForFirstConsumer",
            }}},
        }
        with tempfile.TemporaryDirectory() as output:
            app_file = pathlib.Path(output) / "app.yaml"
            app_file.write_text(yaml.safe_dump(app_values), encoding="utf-8")
            app_result = helm_template(
                ["helm", "template", "worker", str(index["applications"]), "--values", str(app_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
            storage_file = pathlib.Path(output) / "storage.yaml"
            storage_file.write_text(yaml.safe_dump(storage_values), encoding="utf-8")
            storage_result = helm_template(
                ["helm", "template", "storage", str(index["storage"]), "--values", str(storage_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
        self.assertEqual(app_result.returncode, 0, app_result.stderr)
        self.assertEqual(storage_result.returncode, 0, storage_result.stderr)
        app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
        deployment = next(doc for doc in app_docs if doc["kind"] == "Deployment")
        pod_volumes = deployment["spec"]["template"]["spec"]["volumes"]
        self.assertEqual(pod_volumes[0]["persistentVolumeClaim"]["claimName"], claim)
        storage_docs = [doc for doc in yaml.safe_load_all(storage_result.stdout) if doc]
        storage_class = next(doc for doc in storage_docs if doc["kind"] == "StorageClass")
        self.assertEqual(storage_class["metadata"]["name"], "fast-rwo")
        self.assertEqual(storage_class["provisioner"], "example.invalid/csi")
        self.assertEqual(storage_class["reclaimPolicy"], "Retain")
        self.assertEqual(len(storage_docs), 1)
        self.assertFalse(any(doc["kind"] == "PersistentVolumeClaim" for doc in app_docs + storage_docs))

    def test_application_autoscaling_uses_rendered_deployment_identity(self):
        applications = build_index()["applications"]
        autoscaling = build_index()["autoscaling"]
        app_values = {
            "deployments": {
                "worker": {
                    "spec": {
                        "replicas": 2,
                        "selector": {"matchLabels": {"app": "worker"}},
                        "template": {
                            "metadata": {"labels": {"app": "worker"}},
                            "spec": {"containers": [{"name": "worker", "image": "example.invalid/worker:replace-me"}]},
                        },
                    }
                }
            }
        }
        with tempfile.TemporaryDirectory() as output:
            app_file = pathlib.Path(output) / "app.yaml"
            app_file.write_text(yaml.safe_dump(app_values))
            rendered_app = helm_template(
                ["helm", "template", "release", str(applications), "--namespace", "workloads", "-f", str(app_file)],
                check=True, capture_output=True, text=True,
            ).stdout
            deployment = next(doc for doc in yaml.safe_load_all(rendered_app) if doc and doc.get("kind") == "Deployment")
            target_name = deployment["metadata"]["name"]
            scaling_values = {
                "enabled": True,
                "scaledObjects": {"worker": {"namespace": "workloads", "spec": {
                    "scaleTargetRef": {"name": target_name}, "minReplicaCount": 2, "maxReplicaCount": 8,
                    "triggers": [{"type": "prometheus", "metadata": {"serverAddress": "http://prometheus.monitoring.svc:9090",
                        "metricName": "worker_queue_depth", "threshold": "10", "query": "sum(worker_queue_depth)"}}],
                }}},
            }
            scaling_file = pathlib.Path(output) / "scaling.yaml"
            scaling_file.write_text(yaml.safe_dump(scaling_values))
            rendered_scaling = helm_template(
                ["helm", "template", "autoscale", str(autoscaling), "--namespace", "workloads", "-f", str(scaling_file)],
                check=True, capture_output=True, text=True,
            ).stdout
        scaled_object = next(doc for doc in yaml.safe_load_all(rendered_scaling) if doc and doc.get("kind") == "ScaledObject")
        self.assertEqual(scaled_object["spec"]["scaleTargetRef"]["name"], target_name)
        self.assertEqual(scaled_object["metadata"]["namespace"], deployment["metadata"]["namespace"])

    def test_scenario_requirement_references_resolve(self):
        scenarios = (ROOT / "specs/03-user-scenarios.md").read_text()
        definitions = {}
        for path, prefix in (
            (ROOT / "specs/01-functional-requirements.md", "FR"),
            (ROOT / "specs/02-production-platform-requirements.md", "PR"),
        ):
            text = path.read_text()
            definitions[prefix] = {
                f"{prefix}-{number}"
                for number in re.findall(rf"(?m)^\|\s*{prefix}-(\d+)(?:\s|—)", text)
            }
            self.assertTrue(definitions[prefix], f"no {prefix} definitions found")

        rows = [line for line in scenarios.splitlines() if re.match(r"^\|\s*US-\d+\s*·", line)]
        self.assertTrue(rows, "no user scenario rows found")
        seen = set()
        for row in rows:
            cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
            scenario_id = re.match(r"(US-\d+)", cells[0]).group(1)
            with self.subTest(scenario=scenario_id):
                self.assertNotIn(scenario_id, seen, "duplicate user scenario ID")
                seen.add(scenario_id)
                requirements = re.findall(r"\b(FR|PR)-(\d+)\b", cells[-1])
                self.assertTrue(requirements, "scenario must reference at least one FR/PR requirement")
                for prefix, number in requirements:
                    self.assertIn(f"{prefix}-{number}", definitions[prefix], "stale requirement reference")
                self.assertRegex(cells[-1], r"· (?:Current|Partial|Planned)$")

    def test_published_chart_examples_and_presets_are_yaml(self):
        example_files = set()
        for chart_root in build_index().values():
            for directory in (chart_root / "examples", chart_root / "presets"):
                if directory.is_dir():
                    example_files.update(directory.rglob("*.yaml"))
                    example_files.update(directory.rglob("*.yml"))
        self.assertTrue(example_files, "expected checked-in public chart examples")
        for path in sorted(example_files):
            with self.subTest(path=path.relative_to(ROOT)):
                docs = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
                self.assertTrue(docs, "example must contain at least one YAML document")
                self.assertTrue(all(isinstance(doc, (dict, list)) for doc in docs), "example YAML documents must be mappings or lists")

    def test_public_chart_values_examples_validate_and_render(self):
        """Only complete, chart-owned values files are passed directly to Helm."""
        candidates = []
        for chart_root in build_index().values():
            chart_name = chart_root.name
            schema = chart_root / "values.schema.json"
            if chart_name not in {"telemetry-agent", "telemetry-agent-standalone"}:
                continue  # Other public assets are overlays, manifests or require chart-specific composition inputs.
            for directory in (chart_root / "examples", chart_root / "presets"):
                if not directory.is_dir():
                    continue
                for path in sorted((*directory.rglob("*.yaml"), *directory.rglob("*.yml"))):
                    try:
                        values = yaml.safe_load(path.read_text(encoding="utf-8"))
                    except yaml.YAMLError:
                        continue  # Non-values topology/manifests are covered by YAML shape checks.
                    if not isinstance(values, dict) or set(values) & {"apiVersion", "kind", "metadata"}:
                        continue
                    if not schema.is_file():
                        continue
                    candidates.append((chart_root, path, values))

        # Explicit public example paths only; all sibling YAML may be overlays or non-values assets.
        candidates = []
        for chart_name, relpath in (
            ("telemetry-agent", "examples/collector.yaml"),
            ("telemetry-agent-standalone", "examples/clickstack-values.yaml"),
            ("telemetry-agent-standalone", "examples/victoria-values.yaml"),
            ("telemetry-agent-standalone", "examples/grafana-values.yaml"),
        ):
            chart_root = build_index()[chart_name]
            path = chart_root / relpath
            candidates.append((chart_root, path, yaml.safe_load(path.read_text(encoding="utf-8"))))
        applications_chart = build_index()["applications"]
        first_http_values = ROOT / "examples/01-first-application/values.yaml"
        candidates.append((applications_chart, first_http_values, yaml.safe_load(first_http_values.read_text(encoding="utf-8"))))
        external_otlp_values = ROOT / "examples/04-external-otlp/values.yaml"
        candidates.append((applications_chart, external_otlp_values, yaml.safe_load(external_otlp_values.read_text(encoding="utf-8"))))
        with tempfile.TemporaryDirectory() as output:
            for chart_root, path, values in candidates:
                with self.subTest(path=path.relative_to(ROOT)):
                    values_file = pathlib.Path(output) / "values.yaml"
                    values_file.write_text(yaml.safe_dump(values, sort_keys=False), encoding="utf-8")
                    result = helm_template(
                        ["helm", "template", "qa-example", str(chart_root), "--namespace", "qa-example", "-f", str(values_file)],
                        cwd=ROOT, text=True, capture_output=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    rendered = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
                    self.assertTrue(all(isinstance(doc, dict) and {"apiVersion", "kind"} <= doc.keys() for doc in rendered))

    def test_external_otlp_example_is_optional_and_backend_neutral(self):
        chart = build_index()["applications"]
        values_path = ROOT / "examples/04-external-otlp/values.yaml"
        result = helm_template(
            ["helm", "template", "otlp-example", str(chart), "--namespace", "examples", "--values", str(values_path)],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        deployment = next(doc for doc in yaml.safe_load_all(result.stdout) if doc and doc["kind"] == "Deployment")
        env = {item["name"]: item for item in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
        self.assertEqual(env["OTEL_EXPORTER_OTLP_ENDPOINT"]["value"], "https://otlp.example.invalid")
        self.assertEqual(env["OTEL_EXPORTER_OTLP_PROTOCOL"]["value"], "http/protobuf")
        self.assertEqual(env["OTEL_EXPORTER_OTLP_HEADERS"]["valueFrom"]["secretKeyRef"]["name"], "otlp-auth")
        self.assertNotIn("telemetry-agent", str(deployment))
        self.assertNotIn("clickstack", str(deployment).lower())

    def test_scheduled_job_example_renders_schedule_and_job_pod_settings(self):
        chart = build_index()["applications"]
        values_path = ROOT / "examples/05-scheduled-job/values.yaml"
        result = helm_template(
            ["helm", "template", "scheduled-report", str(chart), "--namespace", "examples", "--values", str(values_path)],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
        self.assertEqual(len(docs), 1)
        cron_job = docs[0]
        self.assertEqual((cron_job["apiVersion"], cron_job["kind"]), ("batch/v1", "CronJob"))
        self.assertEqual(cron_job["metadata"]["name"], "daily-report")
        self.assertEqual(cron_job["metadata"]["namespace"], "examples")
        spec = cron_job["spec"]
        self.assertEqual(spec["schedule"], "17 3 * * *")
        self.assertEqual(spec["concurrencyPolicy"], "Forbid")
        job_spec = spec["jobTemplate"]["spec"]
        self.assertEqual(job_spec["backoffLimit"], 2)
        pod_spec = job_spec["template"]["spec"]
        self.assertEqual(pod_spec["restartPolicy"], "Never")
        self.assertEqual(pod_spec["terminationGracePeriodSeconds"], 20)
        self.assertEqual(pod_spec["containers"][0]["image"], "example.invalid/report:replace-me")

    def test_portable_application_renders_shared_base_with_environment_refs(self):
        chart = build_index()["applications"]
        example = ROOT / "examples/02-portable-application"
        rendered_deployments = []
        for environment, secret, claim, host in (
            ("environment-a", "database-credentials-a", "app-data-a", "postgresql-rw.database.svc.cluster.local"),
            ("environment-b", "database-credentials-b", "app-data-b", "postgres.example.invalid"),
        ):
            result = helm_template(
                ["helm", "template", "portable-web", str(chart), "--values",
                 str(example / "base-values.yaml"), "--values",
                 str(example / f"{environment}.yaml")],
                cwd=ROOT, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
            deployment = next(doc for doc in docs if doc["kind"] == "Deployment")
            pod = deployment["spec"]["template"]["spec"]
            self.assertEqual(deployment["metadata"]["namespace"], environment)
            env = {item["name"]: item for item in pod["containers"][0]["env"]}
            self.assertEqual(env["DATABASE_HOST"]["value"], host)
            self.assertEqual(env["DATABASE_PORT"]["value"], "5432")
            self.assertEqual(env["DATABASE_NAME"]["value"], "app")
            self.assertEqual(env["DATABASE_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"], secret)
            self.assertEqual(env["DATABASE_PASSWORD"]["valueFrom"]["secretKeyRef"]["key"], "password")
            self.assertEqual(pod["volumes"][0]["persistentVolumeClaim"]["claimName"], claim)
            rendered_deployments.append(deployment)

        # Apart from namespace and the two environment-provided references, workload is identical.
        for deployment in rendered_deployments:
            deployment["metadata"].pop("namespace")
            pod = deployment["spec"]["template"]["spec"]
            env = {item["name"]: item for item in pod["containers"][0]["env"]}
            env["DATABASE_HOST"]["value"] = "ENV_HOST"
            env["DATABASE_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"] = "ENV_SECRET"
            pod["volumes"][0]["persistentVolumeClaim"]["claimName"] = "ENV_CLAIM"
        self.assertEqual(rendered_deployments[0], rendered_deployments[1])

    def test_portable_values_parity_across_helm_argocd_and_flux(self):
        """The published app values render the same workload through all three paths."""
        chart = build_index()["applications"]
        example = ROOT / "examples/02-portable-application"
        platform_chart = ROOT / "charts/compositions/platform-apps/0/1"
        gitops_example = platform_chart / "examples/mixed-argocd-flux"
        base = yaml.safe_load((example / "base-values.yaml").read_text())
        overlay = yaml.safe_load((example / "environment-a.yaml").read_text())
        def merge(left, right):
            result = dict(left)
            for key, value in right.items():
                result[key] = merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else value
            return result
        app_values = merge(base, overlay)
        app = {
            "name": "portable-web", "namespace": "portable-parity", "release": "portable-web",
            "source": {"type": "git-helm", "url": "https://git.example.invalid/platform",
                       "revision": "0123456789abcdef0123456789abcdef01234567",
                       "path": "charts/capabilities/applications/v0"},
            "values": app_values,
        }
        with tempfile.TemporaryDirectory() as output:
            output = pathlib.Path(output)
            values_file = output / "app-values.yaml"
            values_file.write_text(yaml.safe_dump(app_values, sort_keys=False))
            direct = helm_template(
                ["helm", "template", "portable-web", str(chart), "--namespace", "portable-parity", "-f", str(values_file)],
                cwd=ROOT, text=True, capture_output=True,
            )
            self.assertEqual(direct.returncode, 0, direct.stderr)

            topology = yaml.safe_load((gitops_example / "topology.yaml").read_text())
            topology_file = output / "topology.yaml"
            topology_file.write_text(yaml.safe_dump(topology, sort_keys=False))
            for controller in ("demo-argo", "demo-flux"):
                values = {"enabled": True, "applications": {controller: [app]}}
                values_file = output / f"{controller}.yaml"
                values_file.write_text(yaml.safe_dump(values, sort_keys=False))
                rendered = helm_template(
                    ["helm", "template", "platform-apps", str(platform_chart), "-f", str(topology_file), "-f", str(values_file)],
                    cwd=ROOT, text=True, capture_output=True,
                )
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                docs = [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]
                if controller == "demo-argo":
                    resource = next(doc for doc in docs if doc["kind"] == "Application")
                    extracted = yaml.safe_load(resource["spec"]["source"]["helm"]["values"])
                else:
                    resource = next(doc for doc in docs if doc["kind"] == "HelmRelease")
                    extracted = resource["spec"]["values"]
                self.assertEqual(extracted, app_values)
                extracted_file = output / f"{controller}-app-values.yaml"
                extracted_file.write_text(yaml.safe_dump(extracted, sort_keys=False))
                gitops = helm_template(
                    ["helm", "template", "portable-web", str(chart), "--namespace", "portable-parity", "-f", str(extracted_file)],
                    cwd=ROOT, text=True, capture_output=True,
                )
                self.assertEqual(gitops.returncode, 0, gitops.stderr)
                direct_docs = [doc for doc in yaml.safe_load_all(direct.stdout) if doc]
                gitops_docs = [doc for doc in yaml.safe_load_all(gitops.stdout) if doc]
                self.assertEqual(gitops_docs, direct_docs)

    def test_opt_in_tenant_and_internal_application_compose_offline(self):
        """Render tenant guardrails and application separately; assert namespace/selectors, not runtime isolation."""
        index = build_index()
        with tempfile.TemporaryDirectory() as output:
            tenant_values = pathlib.Path(output) / "tenant-values.yaml"
            tenant_values.write_text(yaml.safe_dump({
                "foundation": {"tenants": {"example-tenant": {"gatewayPublic": False}}},
            }), encoding="utf-8")
            tenant_result = helm_template(
                ["helm", "template", "tenant-example", str(index["tenants"]),
                 "--values", str(tenant_values)],
                cwd=ROOT, text=True, capture_output=True,
            )
            self.assertEqual(tenant_result.returncode, 0, tenant_result.stderr)
            tenant_docs = [doc for doc in yaml.safe_load_all(tenant_result.stdout) if doc]
            namespace = next(doc for doc in tenant_docs if doc["kind"] == "Namespace")
            self.assertEqual(namespace["metadata"]["name"], "example-tenant")
            self.assertEqual(namespace["metadata"]["labels"]["platform.example.org/gateway-public"], "false")

            app_result = helm_template(
                ["helm", "template", "first-http", str(index["applications"]),
                 "--namespace", "example-tenant", "--values",
                 str(ROOT / "examples/01-first-application/values.yaml")],
                cwd=ROOT, text=True, capture_output=True,
            )
            self.assertEqual(app_result.returncode, 0, app_result.stderr)
            app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
            deployment = next(doc for doc in app_docs if doc["kind"] == "Deployment")
            service = next(doc for doc in app_docs if doc["kind"] == "Service")
            self.assertEqual(deployment["metadata"]["namespace"], "example-tenant")
            self.assertEqual(service["metadata"]["namespace"], "example-tenant")
            self.assertEqual(service["spec"]["type"], "ClusterIP")
            selector = service["spec"]["selector"]
            self.assertTrue(selector)
            self.assertEqual(deployment["spec"]["template"]["metadata"]["labels"],
                             {**deployment["spec"]["template"]["metadata"]["labels"], **selector})
            self.assertFalse(any(doc["kind"] in {"Ingress", "Gateway", "HTTPRoute"} for doc in app_docs))

    def test_existing_private_route_targets_rendered_application_service(self):
        """The networking route binds to the app Service and private Gateway only."""
        index = build_index()
        app_result = helm_template(
            ["helm", "template", "first-http", str(index["applications"]),
             "--namespace", "example-tenant", "--values",
             str(ROOT / "examples/01-first-application/values.yaml")],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(app_result.returncode, 0, app_result.stderr)
        app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
        service = next(doc for doc in app_docs if doc["kind"] == "Service")
        service_name = service["metadata"]["name"]
        service_port = service["spec"]["ports"][0]["port"]

        networking_values = {
            "enabled": True,
            "global": {"platform": {
                "network": {"gateways": {"private": {"enabled": True}, "public": {"enabled": False}},
                            "routes": {"first-http": {
                                "hostname": "first-http.example.invalid", "namespace": "example-tenant",
                                "exposure": "private", "auth": "none", "anonymousAllowed": True,
                                "service": {"name": service_name, "port": service_port},
                            }}},
            }},
            "routing": {"enabled": True, "publicEnabled": False},
        }
        with tempfile.TemporaryDirectory() as output:
            values_file = pathlib.Path(output) / "networking.yaml"
            values_file.write_text(yaml.safe_dump(networking_values, sort_keys=False), encoding="utf-8")
            rendered = helm_template(
                ["helm", "template", "networking", str(index["networking"]),
                 "--values", str(values_file)], cwd=ROOT, text=True, capture_output=True,
            )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        route_docs = [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]
        route = next(doc for doc in route_docs if doc["kind"] == "HTTPRoute")
        self.assertEqual(route["spec"]["parentRefs"][0]["name"], "private")
        self.assertEqual(route["spec"]["rules"][0]["backendRefs"], [{"name": service_name, "port": service_port}])
        self.assertFalse(any(doc["kind"] == "Gateway" and doc["metadata"]["name"] == "public" for doc in route_docs))
        self.assertFalse(any(doc["kind"] == "HTTPRoute" and doc["metadata"]["name"] == "first-http-https" for doc in route_docs))

    def test_public_route_requires_explicit_opt_in_and_targets_rendered_application_service(self):
        """Public route uses the actual app Service only after both opt-ins."""
        index = build_index()
        app_result = helm_template(
            ["helm", "template", "first-http", str(index["applications"]),
             "--namespace", "example-tenant", "--values",
             str(ROOT / "examples/01-first-application/values.yaml")],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(app_result.returncode, 0, app_result.stderr)
        app_docs = [doc for doc in yaml.safe_load_all(app_result.stdout) if doc]
        service = next(doc for doc in app_docs if doc["kind"] == "Service")
        service_name = service["metadata"]["name"]
        service_port = service["spec"]["ports"][0]["port"]
        networking_values = {
            "enabled": True,
            "global": {"platform": {
                "network": {"gateways": {"private": {"enabled": True},
                                           "public": {"enabled": True, "sourceRanges": ["192.0.2.0/24"]}},
                            "routes": {"first-http": {
                                "hostname": "first-http.example.invalid", "namespace": "example-tenant",
                                "exposure": "public", "auth": "none", "anonymousAllowed": True,
                                "service": {"name": service_name, "port": service_port},
                            }}},
            }},
            "routing": {"enabled": True, "publicEnabled": False},
        }

        def render(values):
            with tempfile.TemporaryDirectory() as output:
                values_file = pathlib.Path(output) / "networking.yaml"
                values_file.write_text(yaml.safe_dump(values, sort_keys=False), encoding="utf-8")
                return helm_template(
                    ["helm", "template", "networking", str(index["networking"]),
                     "--values", str(values_file)], cwd=ROOT, text=True, capture_output=True,
                )

        # A public Gateway value alone cannot override routing's explicit opt-in.
        denied = render(networking_values)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("routing.publicEnabled is false", denied.stderr)

        networking_values["routing"]["publicEnabled"] = True
        rendered = render(networking_values)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        docs = [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]
        route = next(doc for doc in docs if doc["kind"] == "HTTPRoute")
        self.assertEqual(route["spec"]["parentRefs"][0]["name"], "public")
        self.assertEqual(route["spec"]["rules"][0]["backendRefs"],
                         [{"name": service_name, "port": service_port}])
        self.assertTrue(any(doc["kind"] == "Gateway" and doc["metadata"]["name"] == "public"
                            for doc in docs))

    def test_scenario_evidence_report_is_machine_readable_and_render_only(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/scenario-evidence.py")],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = __import__("json").loads(result.stdout)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["verification_level"], "offline-render")
        self.assertRegex(report["git_sha"], r"^[0-9a-f]{40}$")
        self.assertIn(report["worktree_state"], {"clean", "dirty", "unknown"})
        self.assertIn("HEAD commit only", report["git_sha_scope"])
        self.assertTrue(report["results"])
        for item in report["results"]:
            with self.subTest(check=item["check"]):
                self.assertEqual(item["result"], "passed")
                self.assertEqual(item["verification_level"], "offline-render")
                self.assertRegex(item["scenario_id"], r"^US-\d{3}$")
                self.assertIn("related existing scenario", item["scenario_scope"])
                self.assertIsNone(item["requirement_id"])
                self.assertTrue(item["known_limitations"])


if __name__ == "__main__":
    unittest.main()
