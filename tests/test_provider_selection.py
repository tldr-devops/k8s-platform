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
            (item["repository"].rstrip("/"), item["name"])
            for item in json.loads((R / "ci/approved-chart-sources.json").read_text())
        }
        actual = {
            (dep["repository"].rstrip("/"), dep["name"])
            for chart in PATHS.values()
            for dep in read(chart / "Chart.yaml").get("dependencies", [])
            if not dep["repository"].startswith("file://")
        }
        platform_values = read(C / "compositions/platform-apps/0/1/values.yaml")
        for recipe in platform_values["catalog"].values():
            source = recipe.get("source", {})
            if source.get("type") == "helm" and source.get("url") and source.get("version"):
                actual.add((source["url"].rstrip("/"), source["chart"]))
        # Platform-apps recipes account for direct sources no longer represented
        # as local subchart dependencies; no approved source is orphaned.
        self.assertEqual(actual, allowed)
        self.assertFalse({"zot", "valkey-operator", "keycloak-operator-helm"} & {name for _, name in actual})

    def test_nats_and_strimzi_remain_disabled_exact_catalog_pins(self):
        values = read(C / "compositions/platform-apps/0/1/values.yaml")
        for name, chart, repository, version in (
            ("nats", "nats", "https://nats-io.github.io/k8s/helm/charts/", "2.15.2"),
            ("strimziKafkaOperator", "strimzi-kafka-operator", "https://strimzi.io/charts", "1.3.1"),
        ):
            with self.subTest(recipe=name):
                recipe = values["catalog"][name]
                source = recipe["source"]
                self.assertFalse(recipe["enabled"])
                self.assertEqual((source["chart"], source["url"], source["version"]), (chart, repository, version))

    def test_broker_ci_installs_the_approved_strimzi_recipe_directly(self):
        workflow = yaml.load(
            (R / ".github/workflows/ci.yaml").read_text(),
            Loader=yaml.BaseLoader,
        )
        brokers = workflow["jobs"]["brokers"]
        matrix = brokers["strategy"]["matrix"]["include"]
        self.assertEqual(
            {(item["service"], item["operator_source"]) for item in matrix},
            {("rabbitmq", "rabbitmq-operator"), ("kafka", "strimzi-kafka-operator")},
        )
        steps = brokers["steps"]
        install = next(step for step in steps if step.get("name") == "Install controllers before CRs")
        script = install["run"]
        values = read(C / "compositions/platform-apps/0/1/values.yaml")
        recipe = values["catalog"]["strimziKafkaOperator"]
        source = recipe["source"]
        self.assertFalse(recipe["enabled"])
        self.assertEqual((source["chart"], source["url"], source["version"]), (
            "strimzi-kafka-operator", "https://strimzi.io/charts", "1.3.1",
        ))
        self.assertIn('"catalog"]["strimziKafkaOperator"]', script)
        self.assertIn('ci/approved-chart-sources.json', script)
        self.assertIn('helm pull --repo "$STRIMZI_REPOSITORY"', script)
        self.assertIn('--version "$STRIMZI_VERSION"', script)
        self.assertIn('sha256sum --check', script)
        install_command = 'helm upgrade --install strimzi-kafka-operator "$strimzi_package"'
        self.assertLess(script.index("helm pull"), script.index("sha256sum --check"))
        self.assertLess(script.index("sha256sum --check"), script.index(install_command))
        self.assertNotIn("messaging_chart", script)
        self.assertNotIn("charts/capabilities/messaging", script)
        digest = install["env"]["STRIMZI_ARCHIVE_SHA256"]
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        instance = next(step for step in steps if step.get("name") == "Install service and verify persisted data after restart")
        self.assertIn('chart_path=$(python3 scripts/chart_paths.py "$SERVICE")', instance["run"])
        self.assertIn('python "tests/ci-$SERVICE.py"', instance["run"])

    def test_postgresql_runtime_bootstraps_verified_catalog_cnpg_operator(self):
        workflow = yaml.load(
            (R / ".github/workflows/ci.yaml").read_text(),
            Loader=yaml.BaseLoader,
        )
        steps = workflow["jobs"]["kubernetes"]["steps"]
        install = next(step for step in steps if step.get("name") == "Install pinned CloudNativePG operator only")
        script = install["run"]
        values = read(C / "compositions/platform-apps/0/1/values.yaml")
        recipe = values["catalog"]["cloudnativePg"]
        source = recipe["source"]
        self.assertFalse(recipe["enabled"])
        self.assertEqual((source["chart"], source["url"], source["version"]), (
            "cloudnative-pg", "https://cloudnative-pg.github.io/charts", "0.29.2",
        ))
        self.assertIn('"catalog"]["cloudnativePg"]', script)
        self.assertIn("ci/approved-chart-sources.json", script)
        self.assertIn('helm pull --repo "$CNPG_REPOSITORY"', script)
        self.assertIn('--version "$CNPG_VERSION"', script)
        self.assertIn('sha256sum --check', script)
        install_command = 'helm upgrade --install cnpg "$cnpg_package"'
        self.assertLess(script.index("helm pull"), script.index("sha256sum --check"))
        self.assertLess(script.index("sha256sum --check"), script.index(install_command))
        self.assertIn('--kube-context "$CI_CONTEXT"', script)
        self.assertIn('--kubeconfig "$KUBECONFIG"', script)
        target_setup = next(step for step in steps if step.get("name") == "Allocate the job-owned kubeconfig and cluster marker")
        self.assertIn('CI_CONTEXT=kind-platform-ci', target_setup["run"])
        self.assertNotIn('chart_paths.py databases', script)
        digest = install["env"]["CLOUDNATIVE_PG_ARCHIVE_SHA256"]
        self.assertEqual(digest, "9df3f074ecaa8af10277ad155899470618ea9a565d7c7c48187bdc7887655964")

    def test_new_providers_are_opt_in(self):
        chart = resolve_chart("secrets", PATHS)
        values = read(chart / "values.yaml")
        self.assertNotIn("features", values)
        self.assertNotIn("sealedSecrets", values)
        self.assertNotIn("dependencies", read(chart / "Chart.yaml"))
        self.assertFalse((chart / "Chart.lock").exists())
        self.assertEqual(read(chart / "Chart.yaml")["version"], "0.1.4")

        schema = Draft7Validator(json.loads((chart / "values.schema.json").read_text()))
        for removed_values in (
            {"features": {"sealedSecrets": {"enabled": True}}},
            {"sealedSecrets": {"fullnameOverride": "sealed-secrets"}},
            {"externalSecrets": {"installCRDs": True}},
            {"openbao": {"server": {}}},
            {"features": {"externalSecrets": {"enabled": True}}},
            {"features": {"openbao": {"enabled": True}}},
        ):
            with self.subTest(removed_values=removed_values):
                with self.assertRaises(ValidationError):
                    schema.validate(removed_values)

        recipes = read(C / "compositions/platform-apps/0/1/values.yaml")["catalog"]
        for alias, chart_name, repository, version in (
            ("sealedSecrets", "sealed-secrets", "https://bitnami.github.io/sealed-secrets", "2.22.0"),
            ("externalSecrets", "external-secrets", "https://charts.external-secrets.io", "2.15.0"),
            ("openbao", "openbao", "https://openbao.github.io/openbao-helm", "0.30.0"),
        ):
            with self.subTest(recipe=alias):
                recipe = recipes[alias]
                self.assertFalse(recipe["enabled"])
                source = recipe["source"]
                self.assertEqual((source["chart"], source["url"], source["version"]),
                                 (chart_name, repository, version))
        self.assertEqual(recipes["sealedSecrets"]["values"], {
            "fullnameOverride": "sealed-secrets", "createController": True,
        })
        self.assertEqual(recipes["externalSecrets"]["values"], {"installCRDs": True})
        # Pins remain in the existing passive catalog; this migration adds no source or version.

    def test_sealed_secrets_ci_bootstraps_the_verified_catalog_chart_directly(self):
        script = (R / "tests/ci-sealed-secrets.sh").read_text()
        self.assertIn('helm pull --repo "$sealed_chart_repository"', script)
        self.assertIn("sealed_chart_version=2.22.0", script)
        self.assertIn(
            "sealed_chart_sha256=1ed23bb224652aa6c8477979d4bddccd207205b27b12b120f62f360890c80606",
            script,
        )
        self.assertIn("catalog']['sealedSecrets']", script)
        self.assertIn("ci/approved-chart-sources.json", script)
        self.assertNotIn("features.sealedSecrets.enabled", script)
        pull = script.index('helm pull --repo "$sealed_chart_repository"')
        verify = script.index('sha256sum --check --status', pull)
        install = script.index('helm upgrade --install sealed-controller', verify)
        self.assertLess(pull, verify)
        self.assertLess(verify, install)
        self.assertIn('helm upgrade --install sealed-fixture "$chart_path"', script)

    def test_sealed_secrets_bundle_fixture_uses_platform_apps(self):
        minimal = read(R / "tests/fixtures/bundles/minimal.yaml")
        self.assertTrue(minimal["secrets"]["enabled"])
        self.assertNotIn("features", minimal["secrets"])
        minimal_overlay = read(R / "tests/fixtures/platform-apps/minimal-sealed-secrets.yaml")
        self.assertTrue(minimal_overlay["enabled"])
        self.assertEqual(set(minimal_overlay["catalog"]), {"sealedSecrets"})
        self.assertTrue(minimal_overlay["catalog"]["sealedSecrets"]["enabled"])

        management = read(R / "tests/fixtures/bundles/management.yaml")
        self.assertNotIn("features", management["secrets"])
        self.assertTrue(management["platform-apps"]["catalog"]["sealedSecrets"]["enabled"])

    def test_authentik_and_oauth2_proxy_are_disabled_exact_catalog_pins(self):
        values = read(C / "compositions/platform-apps/0/1/values.yaml")
        for name, chart, repository, version, release in (
            ("authentik", "authentik", "https://charts.goauthentik.io", "2026.8.5", "authentik"),
            ("oauth2Proxy", "oauth2-proxy", "https://oauth2-proxy.github.io/manifests", "10.7.4", "oauth2-proxy"),
        ):
            with self.subTest(recipe=name):
                recipe = values["catalog"][name]
                source = recipe["source"]
                self.assertFalse(recipe["enabled"])
                self.assertEqual((source["chart"], source["url"], source["version"]), (chart, repository, version))
                self.assertEqual((recipe["namespace"], recipe["release"]), ("access", release))
        oauth2 = values["catalog"]["oauth2Proxy"]["values"]
        self.assertEqual(oauth2["config"]["existingSecret"], "oauth2-proxy-credentials")
        self.assertEqual(oauth2["extraArgs"], {})
        # The access chart is identity-only: no bundled upstream dependencies.
        access_chart = read(resolve_chart("access", PATHS) / "Chart.yaml")
        self.assertNotIn("dependencies", access_chart)
        access_values = read(resolve_chart("access", PATHS) / "values.yaml")
        self.assertFalse(access_values["identity"]["enabled"])
        for removed in ("features", "oauth2Proxy", "authentik"):
            self.assertNotIn(removed, access_values)

    def test_delivery_controllers_are_existing_disabled_catalog_pins(self):
        delivery_root = resolve_chart("delivery", PATHS)
        delivery_chart = read(delivery_root / "Chart.yaml")
        delivery_values = read(delivery_root / "values.yaml")
        self.assertEqual(delivery_chart["version"], "3.0.4")
        self.assertNotIn("appVersion", delivery_chart)
        self.assertNotIn("dependencies", delivery_chart)
        self.assertFalse((delivery_root / "Chart.lock").exists())
        for removed in ("features", "argoRollouts", "argoWorkflows", "flux"):
            self.assertNotIn(removed, delivery_values)
        self.assertFalse(delivery_values["identity"]["enabled"])

        platform = read(C / "compositions/platform-apps/0/1/values.yaml")
        for name, chart, repository, version, namespace, release in (
            ("argoCd", "argo-cd", "https://argoproj.github.io/argo-helm", "10.18.2", "argocd", "argocd"),
            ("argoRollouts", "argo-rollouts", "https://argoproj.github.io/argo-helm", "2.43.12", "argo-rollouts", "argo-rollouts"),
            ("argoWorkflows", "argo-workflows", "https://argoproj.github.io/argo-helm", "2.0.18", "argo-workflows", "argo-workflows"),
            ("flux", "flux2", "https://fluxcd-community.github.io/helm-charts", "2.20.0", "flux-system", "flux"),
        ):
            with self.subTest(recipe=name):
                recipe = platform["catalog"][name]
                source = recipe["source"]
                self.assertFalse(recipe["enabled"])
                self.assertEqual((source["chart"], source["url"], source["version"]), (chart, repository, version))
                self.assertEqual((recipe["namespace"], recipe["release"]), (namespace, release))

        argocd = platform["catalog"]["argoCd"]
        self.assertEqual(argocd["release"], delivery_values["identity"]["argocdRelease"])
        self.assertEqual(argocd["namespace"], delivery_values["identity"]["namespaceOverride"])
        self.assertFalse(argocd["values"]["configs"]["cm"]["create"])
        self.assertFalse(argocd["values"]["configs"]["rbac"]["create"])

        minimal = read(R / "tests/fixtures/platform-apps/minimal-argocd.yaml")
        self.assertEqual(minimal["enabled"], True)
        self.assertEqual(set(minimal["catalog"]), {"argoCd"})
        self.assertTrue(minimal["catalog"]["argoCd"]["enabled"])
        self.assertEqual(minimal["catalog"]["argoCd"]["values"]["configs"]["params"]["server.insecure"], True)
        self.assertEqual(
            {name: minimal["catalog"]["argoCd"]["values"][name]["replicas"]
             for name in ("server", "repoServer", "controller", "applicationSet")},
            {"server": 2, "repoServer": 2, "controller": 1, "applicationSet": 2},
        )
        single_node = read(R / "tests/fixtures/platform-apps/minimal-argocd-single-node.yaml")
        self.assertEqual(
            {name: single_node["catalog"]["argoCd"]["values"][name]["replicas"]
             for name in ("server", "repoServer", "controller", "applicationSet")},
            {"server": 1, "repoServer": 1, "controller": 1, "applicationSet": 1},
        )

        minimal_bundle = read(R / "tests/fixtures/bundles/minimal.yaml")["delivery"]
        self.assertTrue(minimal_bundle["identity"]["enabled"])
        self.assertNotIn("features", minimal_bundle)
        self.assertNotIn("argoCd", minimal_bundle)
        identity_overlay = read(R / "tests/fixtures/bundles/minimal-delivery-identity.yaml")
        self.assertIn(
            "resource.customizations.health.argoproj.io_Application",
            identity_overlay["delivery"]["argoCd"]["configs"]["cm"],
        )

    def test_authentik_uses_external_db(self):
        values = read(C / "compositions/platform-apps/0/1/values.yaml")["catalog"]["authentik"]["values"]
        self.assertFalse(values["postgresql"]["enabled"])
        self.assertFalse(values["serviceAccount"]["create"])
        self.assertEqual(values["authentik"]["secret_key"], "")
        self.assertEqual(values["authentik"]["postgresql"]["password"], "")
        self.assertEqual(values["authentik"]["existingSecret"]["secretName"], "")
        self.assertEqual(values["blueprints"]["configMaps"], ["platform-authentik-applications"])
        self.assertEqual(values["global"]["fullnameOverride"], "authentik")
        self.assertEqual(values["namespaceOverride"], "access")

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

    def test_harbor_is_not_a_supported_local_chart(self):
        for name in ("registry", "harbor", "zot"):
            with self.assertRaises(ValueError):
                resolve_chart(name, PATHS)
        harbor = read(C / "compositions/platform-apps/0/1/values.yaml")["catalog"]["harbor"]
        self.assertFalse(harbor["enabled"])
        self.assertEqual(harbor["source"], {
            "type": "helm",
            "repositoryType": "http",
            "url": "https://helm.goharbor.io",
            "chart": "harbor",
            "version": "1.19.4",
        })
        self.assertEqual(harbor["values"], {})

    def test_runtime_aligned_wrapper_streams(self):
        for name, app_version in {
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
        values = read(C / "compositions/platform-apps/0/1/values.yaml")["catalog"]
        recipe = values["openbao"]
        self.assertFalse(recipe["enabled"])
        self.assertEqual((recipe["namespace"], recipe["release"]), ("openbao", "openbao"))
        bao = recipe["values"]
        server = bao["server"]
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
        self.assertEqual(server["volumes"], [{"name": "openbao-tls", "secret": {"secretName": "openbao-tls"}}])
        self.assertEqual(server["volumeMounts"], [{
            "name": "openbao-tls", "mountPath": "/openbao/tls", "readOnly": True,
        }])
        self.assertIn("tls_key_file", server["ha"]["raft"]["config"])
        self.assertNotIn("tls_disable = 1", server["ha"]["raft"]["config"])
        bundles = R / "tests/fixtures/bundles"
        for name in ("management", "workload", "standalone"):
            with self.subTest(bundle=name):
                bundle = read(bundles / f"{name}.yaml")
                self.assertTrue(bundle["platform-apps"]["catalog"]["externalSecrets"]["enabled"])
                features = bundle.get("secrets", {}).get("features", {})
                self.assertNotIn("externalSecrets", features)
                self.assertNotIn("openbao", features)


if __name__ == "__main__":
    unittest.main()
