"""Focused offline render checks for opt-in applications Deployments/Services."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/capabilities/applications/v0"
HELM = os.environ.get("HELM") or shutil.which("helm")


@unittest.skipUnless(HELM, "Helm is required")
class ApplicationsDeploymentRender(unittest.TestCase):
    def render(self, values, kube_version="1.36.0", release="sample"):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as f:
            yaml.safe_dump(values, f)
            f.flush()
            return subprocess.run(
                [HELM, "template", release, str(CHART), "--namespace", "apps", "--kube-version", kube_version, "-f", f.name],
                text=True, capture_output=True,
            )

    def test_existing_job_contract_remains_unchanged_and_deployments_are_opt_in(self):
        old_values = yaml.safe_load((ROOT / "examples/03-background-worker/values.yaml").read_text())
        legacy_result = self.render(old_values)
        old_values["deployments"] = {}
        result = self.render(old_values)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, legacy_result.stdout)
        docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
        self.assertEqual([doc["kind"] for doc in docs], ["Job"])

    def test_deployment_and_explicit_internal_service_render_stable_selector(self):
        result = self.render({"deployments": {"web": {
            "labels": {"team": "demo"},
            "spec": {
                "replicas": 2,
                "selector": {"matchLabels": {"tier": "frontend"}},
                "template": {"metadata": {"labels": {"tier": "frontend"}},
                             "spec": {"containers": [{"name": "web", "image": "example.invalid/web:1"}]}},
            },
            "service": {"enabled": True, "ports": [{"name": "http", "port": 80, "targetPort": 8080}]},
        }}})
        self.assertEqual(result.returncode, 0, result.stderr)
        docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
        deployment = next(doc for doc in docs if doc["kind"] == "Deployment")
        service = next(doc for doc in docs if doc["kind"] == "Service")
        stable = {"app.kubernetes.io/name": "web", "app.kubernetes.io/instance": "sample"}
        self.assertEqual(deployment["kind"], "Deployment")
        self.assertEqual(deployment["metadata"]["labels"]["team"], "demo")
        self.assertEqual(deployment["spec"]["selector"]["matchLabels"], {"tier": "frontend", **stable})
        self.assertEqual(deployment["spec"]["template"]["metadata"]["labels"], {"tier": "frontend", **stable})
        self.assertEqual(service["kind"], "Service")
        self.assertEqual(service["spec"]["type"], "ClusterIP")
        self.assertEqual(service["spec"]["selector"], stable)

    def test_release_scoped_names_and_service_selectors_isolate_releases(self):
        values = {"deployments": {"web": {"spec": {
            "selector": {"matchLabels": {}},
            "template": {"metadata": {"labels": {}}, "spec": {"containers": [{"name": "web", "image": "example.invalid/web:1"}]}},
        }, "service": {"enabled": True, "ports": [{"port": 80, "targetPort": 8080}]}}}}
        outputs = []
        for release in ("sample-a", "sample-b"):
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as f:
                yaml.safe_dump(values, f)
                f.flush()
                result = subprocess.run([HELM, "template", release, str(CHART), "-f", f.name], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append([doc for doc in yaml.safe_load_all(result.stdout) if doc])
        for docs, release in zip(outputs, ("sample-a", "sample-b")):
            deployment = next(doc for doc in docs if doc["kind"] == "Deployment")
            service = next(doc for doc in docs if doc["kind"] == "Service")
            self.assertEqual(deployment["metadata"]["name"], service["metadata"]["name"])
            self.assertLessEqual(len(deployment["metadata"]["name"]), 63)
            self.assertTrue(deployment["metadata"]["name"].startswith(f"app-{release}-web-"))
            self.assertEqual(service["spec"]["selector"]["app.kubernetes.io/instance"], release)
        self.assertNotEqual(outputs[0][0]["metadata"]["name"], outputs[1][0]["metadata"]["name"])

    def test_release_and_key_pairs_cannot_collide_by_concatenation(self):
        outputs = []
        for release, key in (("a-b", "c"), ("a", "b-c")):
            result = self.render({"deployments": {key: {"spec": {
                "selector": {"matchLabels": {}},
                "template": {"metadata": {"labels": {}}, "spec": {"containers": [{"name": "app", "image": "example.invalid/app:1"}]}},
            }}}}, release=release)
            self.assertEqual(result.returncode, 0, result.stderr)
            deployment = next(doc for doc in yaml.safe_load_all(result.stdout) if doc and doc["kind"] == "Deployment")
            outputs.append(deployment["metadata"]["name"])
        self.assertNotEqual(outputs[0], outputs[1])
        self.assertTrue(all(len(name) <= 63 for name in outputs))

    def test_numeric_release_produces_valid_dns_label_name(self):
        result = self.render({"deployments": {"web": {"spec": {
            "selector": {"matchLabels": {}},
            "template": {"metadata": {"labels": {}}, "spec": {"containers": [{"name": "web", "image": "example.invalid/web:1"}]}},
        }}}}, release="123")
        self.assertEqual(result.returncode, 0, result.stderr)
        deployment = next(doc for doc in yaml.safe_load_all(result.stdout) if doc and doc["kind"] == "Deployment")
        resource_name = deployment["metadata"]["name"]
        self.assertTrue(resource_name.startswith("app-123-web-"))
        self.assertRegex(resource_name, r"^[a-z][a-z0-9-]*[a-z0-9]$")
        self.assertLessEqual(len(resource_name), 63)

    def test_service_disabled_and_conflicting_selector(self):
        base = {"deployments": {"web": {"spec": {"selector": {"matchLabels": {}},
                "template": {"metadata": {"labels": {}}, "spec": {"containers": [{"name": "web", "image": "example.invalid/web:1"}]}}},
                "service": {"enabled": False, "ports": [{"port": 80, "targetPort": 8080}]}}}}
        result = self.render(base)
        self.assertEqual(result.returncode, 0, result.stderr)
        docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
        self.assertEqual([doc["kind"] for doc in docs], ["Deployment"])
        base["deployments"]["web"]["spec"]["selector"]["matchLabels"]["app.kubernetes.io/name"] = "other"
        result = self.render(base)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("selector conflicts", result.stderr)

    def test_deployment_activates_user_namespace_and_runsc_gates(self):
        values = {"deployments": {"web": {"spec": {"selector": {"matchLabels": {}},
            "template": {"metadata": {"labels": {}}, "spec": {"containers": [{"name": "web", "image": "example.invalid/web:1"}]}}}}}}
        values["global"] = {"platform": {"security": {"userNamespaces": {"enabled": True}}}}
        result = self.render(values, kube_version="1.35.0")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires Kubernetes >=1.36.0", result.stderr)
        values["global"] = {"platform": {"scheduling": {"runtimeClassName": "runsc", "nodeSelector": {}}}}
        result = self.render(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires a non-empty nodeSelector", result.stderr)
        values["global"]["platform"]["scheduling"]["nodeSelector"] = {"platform.example.org/runtime": "wrong"}
        result = self.render(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires global.platform.scheduling.nodeSelector", result.stderr)

    def test_schema_rejects_unknown_deployment_fields_and_invalid_service_port(self):
        values = {"deployments": {"web": {"unexpected": True, "spec": {"replicas": 1}}}}
        result = self.render(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("additional properties 'unexpected' not allowed", result.stderr)
        values = {"deployments": {"web": {"spec": {"replicas": 1}, "service": {"enabled": True, "ports": [{"port": 70000, "targetPort": 80}]}}}}
        result = self.render(values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("maximum", result.stderr)

    def test_native_config_refs_existing_pvc_readiness_and_multiple_deployments(self):
        values = {"deployments": {}}
        for name, claim in (("web", "existing-web-data"), ("worker", "existing-worker-data")):
            values["deployments"][name] = {"spec": {
                "selector": {"matchLabels": {}},
                "template": {"metadata": {"labels": {}}, "spec": {
                    "containers": [{"name": name, "image": f"example.invalid/{name}:1",
                        "env": [{"name": "MODE", "value": "safe"},
                                {"name": "SETTING", "valueFrom": {"configMapKeyRef": {"name": "app-settings", "key": "setting"}}},
                                {"name": "PASSWORD", "valueFrom": {"secretKeyRef": {"name": "app-credentials", "key": "password"}}}],
                        "readinessProbe": {"httpGet": {"path": "/ready", "port": 8080}}}],
                    "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": claim}}],
                }},
            }}
        result = self.render(values)
        self.assertEqual(result.returncode, 0, result.stderr)
        deployments = [doc for doc in yaml.safe_load_all(result.stdout) if doc and doc["kind"] == "Deployment"]
        self.assertEqual(len(deployments), 2, result.stdout)
        self.assertEqual({doc["spec"]["selector"]["matchLabels"]["app.kubernetes.io/name"] for doc in deployments}, {"web", "worker"})
        for name, claim in (("web", "existing-web-data"), ("worker", "existing-worker-data")):
            deployment = next(doc for doc in deployments if doc["spec"]["selector"]["matchLabels"]["app.kubernetes.io/name"] == name)
            pod = deployment["spec"]["template"]["spec"]
            container = pod["containers"][0]
            self.assertEqual(container["env"][0], {"name": "MODE", "value": "safe"})
            self.assertEqual(container["env"][1]["valueFrom"]["configMapKeyRef"]["name"], "app-settings")
            self.assertEqual(container["env"][2]["valueFrom"]["secretKeyRef"]["name"], "app-credentials")
            self.assertEqual(container["readinessProbe"]["httpGet"]["path"], "/ready")
            self.assertEqual(pod["volumes"][0]["persistentVolumeClaim"]["claimName"], claim)

    def test_explicit_image_and_config_upgrade_preserves_resource_identity_and_external_ownership(self):
        def values(image, setting):
            return {"deployments": {"web": {
                "spec": {
                    "selector": {"matchLabels": {}},
                    "template": {"metadata": {"labels": {}}, "spec": {
                        "containers": [{"name": "web", "image": image,
                            "env": [{"name": "MODE", "value": setting},
                                    {"name": "PASSWORD", "valueFrom": {"secretKeyRef": {"name": "existing-credentials", "key": "password"}}}]}],
                        "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": "existing-data"}}],
                    }},
                },
                "service": {"enabled": True, "ports": [{"port": 80, "targetPort": 8080}]},
            }}}

        rendered = []
        for image, setting in (("example.invalid/web:1", "old"), ("example.invalid/web:2", "new")):
            result = self.render(values(image, setting))
            self.assertEqual(result.returncode, 0, result.stderr)
            rendered.append([doc for doc in yaml.safe_load_all(result.stdout) if doc])

        def resources(docs):
            return {(doc["kind"], doc["metadata"]["name"]): doc for doc in docs}

        before, after = map(resources, rendered)
        self.assertEqual({kind for kind, _ in before}, {"Deployment", "Service"})
        self.assertEqual(set(after), set(before))
        deployment_key = next(key for key in before if key[0] == "Deployment")
        service_key = next(key for key in before if key[0] == "Service")
        stable = {"app.kubernetes.io/name": "web", "app.kubernetes.io/instance": "sample"}
        for resourceset in (before, after):
            deployment = resourceset[deployment_key]
            service = resourceset[service_key]
            self.assertEqual(deployment["spec"]["selector"]["matchLabels"], stable)
            self.assertEqual(service["spec"]["selector"], stable)
            pod = deployment["spec"]["template"]["spec"]
            self.assertEqual(pod["volumes"][0]["persistentVolumeClaim"]["claimName"], "existing-data")
            self.assertEqual(pod["containers"][0]["env"][1]["valueFrom"]["secretKeyRef"]["name"], "existing-credentials")
            self.assertFalse(any(doc["kind"] in ("PersistentVolumeClaim", "Secret") for doc in resourceset.values()))
        self.assertEqual(before[deployment_key]["spec"]["template"]["spec"]["containers"][0]["image"], "example.invalid/web:1")
        self.assertEqual(after[deployment_key]["spec"]["template"]["spec"]["containers"][0]["image"], "example.invalid/web:2")
        self.assertEqual(before[deployment_key]["spec"]["template"]["spec"]["containers"][0]["env"][0]["value"], "old")
        self.assertEqual(after[deployment_key]["spec"]["template"]["spec"]["containers"][0]["env"][0]["value"], "new")


if __name__ == "__main__":
    unittest.main()
