import json
import pathlib
import sys
import unittest

import yaml
from jsonschema import Draft7Validator, ValidationError

R = pathlib.Path(__file__).resolve().parents[1]
C = R / "charts"
sys.path.insert(0, str(R / "scripts"))
from chart_paths import build_index, resolve_chart

PATHS = build_index(C)


def read(path):
    return yaml.safe_load(path.read_text())


class Providers(unittest.TestCase):
    def test_direct_sources_explicitly_approved(self):
        allowed = {
            (item["repository"], item["name"])
            for item in json.loads((R / "ci/approved-chart-sources.json").read_text())
        }
        actual = {
            (dep["repository"].rstrip("/"), dep["name"])
            for chart in PATHS.values()
            for dep in read(chart / "Chart.yaml").get("dependencies", [])
            if not dep["repository"].startswith("file://")
        }
        for path in (R / "catalog/upstream").glob("*/v*/package.yaml"):
            upstream = read(path)["spec"]["upstream"]
            actual.add((upstream["repository"].rstrip("/"), upstream["chart"]))
        self.assertEqual(actual, allowed)
        self.assertFalse({"zot", "valkey-operator", "keycloak-operator-helm"} & {name for _, name in actual})

    def test_new_providers_are_opt_in(self):
        for category, alias, version in [
            ("access", "authentik", "2026.8.5"),
            ("secrets", "sealedSecrets", "2.22.0"),
            ("cache", "valkey", "1.0.0"),
            ("secrets", "openbao", "0.30.0"),
        ]:
            chart = resolve_chart(category, PATHS)
            values = read(chart / "values.yaml")
            self.assertFalse(values["features"][alias]["enabled"])
            dep = next(item for item in read(chart / "Chart.yaml")["dependencies"] if item.get("alias") == alias)
            self.assertEqual(dep["condition"], f"features.{alias}.enabled")
            self.assertRegex(dep["version"], r"^\d+\.\d+\.\d+$")
        # Pins are exact SemVer but intentionally not asserted against an old release as Renovate updates them.

    def test_authentik_uses_external_db(self):
        values = read(resolve_chart("access", PATHS) / "values.yaml")["authentik"]
        self.assertFalse(values["postgresql"]["enabled"])
        self.assertFalse(values["serviceAccount"]["create"])
        self.assertEqual(values["authentik"]["secret_key"], "")
        self.assertEqual(values["authentik"]["postgresql"]["password"], "")

    def test_valkey_ha_retain_and_separate_auth(self):
        values = read(resolve_chart("cache", PATHS) / "values.yaml")["valkey"]
        self.assertTrue(values["auth"]["enabled"])
        self.assertTrue(values["replica"]["enabled"])
        self.assertTrue(values["sentinel"]["enabled"])
        self.assertGreaterEqual(values["replica"]["replicas"], 3)
        self.assertGreaterEqual(values["sentinel"]["replicas"], 3)
        self.assertTrue(values["persistence"]["enabled"])
        self.assertEqual(values["persistence"]["size"], "5Gi")
        self.assertEqual(values["persistence"]["storageClass"], "")
        self.assertEqual(
            values["replica"]["persistentVolumeClaimRetentionPolicy"],
            {"whenDeleted": "Retain", "whenScaled": "Retain"},
        )
        self.assertFalse(values["networkPolicy"]["allowExternal"])

    def test_sealed_secret_schema_strict(self):
        schema = Draft7Validator(json.loads((resolve_chart("secrets", PATHS) / "values.schema.json").read_text()))
        config = {"namespace": "test", "encryptedData": {"key": "QUJDREVGR0hJSktMTU5PUA=="}}
        schema.validate({"sealedSecretResources": {"test": config}})
        for bad in [
            {"data": {"key": "plaintext"}},
            {"scope": "cluster-wide"},
            {"annotations": {"sealedsecrets.bitnami.com/cluster-wide": "true"}},
            {"namespace": ""},
            {"encryptedData": {}},
            {"encryptedData": {"key": "not base64"}},
        ]:
            with self.assertRaises(ValidationError):
                schema.validate({"sealedSecretResources": {"test": dict(config, **bad)}})

    def test_harbor_is_opt_in_and_not_a_local_package(self):
        for name in ("registry", "harbor", "zot"):
            with self.assertRaises(ValueError):
                resolve_chart(name, PATHS)
        record = read(R / "catalog/upstream/harbor/v2/package.yaml")
        self.assertEqual(record["metadata"], {"name": "harbor", "version": "1.19.4"})
        spec = record["spec"]
        self.assertEqual(spec["upstream"]["appVersion"], "2.15.4")
        self.assertEqual(spec["kubeVersion"], ">=1.34.0-0 <1.37.0-0")
        self.assertTrue(spec["sourceOnly"])
        self.assertTrue(spec["optIn"])
        self.assertNotIn("chartPath", spec)
        self.assertEqual([read(R / preset) for preset in spec["valuesPresets"]], [{}])

    def test_runtime_aligned_wrapper_streams(self):
        for name, app_version in {
            "delivery": "v3.6.2", "cache": "9.1.3", "backup": "1.18.2", "storage": "v1.21.2",
            "gateway-crds": "1.6.3", "rabbitmq-operator": "2.23.3", "cloudflared": "2026.11.2",
            "kafka": "4.3.2", "postgresql": "18.7",
        }.items():
            with self.subTest(name=name):
                chart = resolve_chart(name, PATHS)
                metadata = read(chart / "Chart.yaml")
                major = app_version.lstrip("v").split(".")[0]
                self.assertEqual(chart.name, f"v{major}")
                self.assertEqual(metadata["appVersion"], app_version)
                self.assertEqual(metadata["version"].split(".")[0], major)

    def test_openbao_optional_ha_backend(self):
        values = read(resolve_chart("secrets", PATHS) / "values.yaml")
        bao = values["openbao"]
        server = bao["server"]
        self.assertFalse(values["features"]["openbao"]["enabled"])
        self.assertFalse(bao["global"]["tlsDisable"])
        self.assertFalse(server["dev"]["enabled"])
        self.assertTrue(server["ha"]["enabled"])
        self.assertTrue(server["ha"]["raft"]["enabled"])
        self.assertGreaterEqual(server["ha"]["replicas"], 3)
        self.assertEqual(
            server["persistentVolumeClaimRetentionPolicy"],
            {"whenDeleted": "Retain", "whenScaled": "Retain"},
        )
        self.assertFalse(server["ingress"]["enabled"])
        self.assertFalse(bao["ui"]["enabled"])
        self.assertIn("tls_key_file", server["ha"]["raft"]["config"])
        self.assertNotIn("tls_disable = 1", server["ha"]["raft"]["config"])
        schema = Draft7Validator(json.loads((resolve_chart("secrets", PATHS) / "values.schema.json").read_text()))
        schema.validate({"features": {"openbao": {"enabled": True}}, "openbao": bao})
        for path in (R / "profiles").glob("*.yaml"):
            self.assertFalse(read(path).get("secrets", {}).get("features", {}).get("openbao", {}).get("enabled", False), str(path))


if __name__ == "__main__":
    unittest.main()
