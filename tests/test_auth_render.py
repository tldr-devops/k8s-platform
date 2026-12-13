"""Security contracts for the identity-only access and delivery charts.

These tests do not claim a live OIDC login or render upstream controllers.
"""
import copy
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml
import jsonschema

ROOT = pathlib.Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM") or shutil.which("helm")
sys.path.insert(0,str(ROOT/"scripts"))
from chart_paths import resolve_chart


class BlueprintLoader(yaml.SafeLoader):
    pass


def symbolic(loader, tag, node):
    value = (loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode)
             else loader.construct_sequence(node))
    return {"tag": tag, "value": value}


BlueprintLoader.add_multi_constructor("!", symbolic)


class AuthenticationRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HELM:
            raise unittest.SkipTest("Helm required; set HELM or install Helm")
        cls.identity = copy.deepcopy(yaml.safe_load(
            (resolve_chart("access") / "values.yaml").read_text())["global"]["platform"]["identity"])
        cls.identity.update(enabled=True, baseURL="https://auth.example.test")
        cls.identity["argocd"]["url"] = "https://argo.example.test"

    def values(self, chart):
        values = {"global": {"platform": {"identity": copy.deepcopy(self.identity)}}}
        if chart == "access":
            # Identity-only access chart: gate is identity.enabled, and the
            # former upstream authentik values now live in the platform-apps
            # catalog.authentik recipe (existingSecret set there).
            values.pop("features", None)
            values["identity"] = {"enabled": True, "namespaceOverride": "access", "authentikRelease": "authentik"}
        else:
            # Delivery owns only identity ConfigMaps and policies. The Argo CD
            # controller is installed independently by the platform-apps recipe.
            values["identity"] = {
                "enabled": True,
                "namespaceOverride": "argocd",
                "argocdRelease": "argocd",
            }
        return values

    def render(self, chart, values, success=True):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as f:
            yaml.safe_dump(values, f)
            f.flush()
            result = subprocess.run([
                HELM, "template", "test", str(resolve_chart(chart)),
                "--kube-version", "1.36.6", "-f", f.name,
            ], text=True, capture_output=True)
        if not success:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return [d for d in yaml.safe_load_all(result.stdout) if d]

    def test_oidc_config_has_one_owner_and_no_anonymous_default(self):
        docs = self.render("delivery", self.values("delivery"))
        cm = [d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "argocd-cm"]
        self.assertEqual(len(cm), 1)
        self.assertEqual(cm[0]["data"]["admin.enabled"], "false")
        self.assertEqual(cm[0]["data"]["users.anonymous.enabled"], "false")
        oidc = yaml.safe_load(cm[0]["data"]["oidc.config"])
        self.assertEqual(oidc["issuer"], "https://auth.example.test/application/o/argocd/")
        self.assertEqual(oidc["clientSecret"], "$argocd-oidc:clientSecret")
        self.assertNotIn("insecureSkipVerify", oidc)
        rbac = [d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "argocd-rbac-cm"]
        self.assertEqual(len(rbac), 1)
        self.assertEqual(rbac[0]["data"]["policy.default"], "role:none")
        self.assertIn("applications, get, platform/*, allow", rbac[0]["data"]["policy.csv"])
        self.assertNotIn("role:readonly", rbac[0]["data"]["policy.csv"])

    def test_minimal_delivery_identity_overlay_preserves_health_customization(self):
        overlay = yaml.safe_load((ROOT / "tests/fixtures/bundles/minimal-delivery-identity.yaml").read_text())
        values = self.values("delivery")
        values["argoCd"] = overlay["delivery"]["argoCd"]
        docs = self.render("delivery", values)
        cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "argocd-cm")
        key = "resource.customizations.health.argoproj.io_Application"
        self.assertEqual(cm["data"][key], overlay["delivery"]["argoCd"]["configs"]["cm"][key])

    def test_blueprint_requires_group_mfa_and_exact_callback(self):
        docs = self.render("access", self.values("access"))
        cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "platform-authentik-applications")
        bp = yaml.load(cm["data"]["argocd.yaml"], Loader=BlueprintLoader)
        schema = json.loads((ROOT / "tests/fixtures/authentik-blueprint.schema.json").read_text())
        # JSON schema has concrete API types. Resolve symbolic blueprint references
        # to typed dummy IDs, without calling the IdP or putting secrets in fixtures.
        ids = {e["id"]: (1 if e["model"] == "authentik_providers_oauth2.oauth2provider"
                          else "00000000-0000-4000-8000-000000000000")
               for e in bp["entries"] if "id" in e}

        def resolve(value):
            if isinstance(value, list):
                return [resolve(v) for v in value]
            if isinstance(value, dict):
                if "tag" in value:
                    if value["tag"] == "KeyOf":
                        return ids[value["value"]]
                    if value["tag"] == "Find":
                        return "00000000-0000-4000-8000-000000000000"
                    if value["tag"] == "Env":
                        return "typed-test-placeholder"
                    self.fail("Unexpected Blueprint tag: " + value["tag"])
                return {k: resolve(v) for k, v in value.items()}
            return value

        jsonschema.Draft7Validator(schema).validate(resolve(bp))
        provider = next(e for e in bp["entries"] if e["model"] == "authentik_providers_oauth2.oauth2provider")
        self.assertEqual(provider["attrs"]["client_secret"], {"tag": "Env", "value": "PLATFORM_ARGOCD_CLIENT_SECRET"})
        self.assertEqual(provider["attrs"]["grant_types"], ["authorization_code"])
        self.assertEqual(provider["attrs"]["redirect_uris"], [{"matching_mode": "strict", "url": "https://argo.example.test/auth/callback", "redirect_uri_type": "authorization"}])
        mfa = next(e for e in bp["entries"] if e.get("id") == "mfa")
        self.assertEqual(mfa["attrs"]["not_configured_action"], "deny")
        self.assertEqual(mfa["attrs"]["device_classes"], ["totp", "webauthn"])
        login_mfa = next(e for e in bp["entries"] if e["identifiers"].get("name") == "default-authentication-mfa-validation")
        self.assertEqual(login_mfa["attrs"]["not_configured_action"], "configure")
        self.assertEqual(len([e for e in bp["entries"] if e["model"] == "authentik_policies.policybinding"]), 2)
        self.assertFalse(any(d["kind"] == "Secret" and d["metadata"]["name"] == "authentik-config" for d in docs))
        # Identity-only chart: no upstream Authentik workloads are bundled.
        self.assertFalse(any(d["kind"] in ("Deployment", "StatefulSet", "Job") for d in docs))
        sa = next(d for d in docs if d["kind"] == "ServiceAccount")
        self.assertFalse(sa["automountServiceAccountToken"])

    def test_http_sso_rejected(self):
        for chart in ("access", "delivery"):
            with self.subTest(chart=chart):
                values = self.values(chart)
                values["global"]["platform"]["identity"]["baseURL"] = "http://auth.example.test"
                self.assertIn("HTTPS", self.render(chart, values, success=False))

    def test_configmap_double_ownership_rejected(self):
        values = self.values("delivery")
        values["argoCd"] = {"configs": {"cm": {"create": True}}}
        self.assertIn("owns argocd-cm", self.render("delivery", values, success=False))

    def test_identity_namespace_mismatch_rejected(self):
        values = self.values("access")
        values["identity"]["namespaceOverride"] = "wrong-namespace"
        self.assertIn("must match", self.render("access", values, success=False))

    def test_default_identity_renders_nothing(self):
        for chart in ("access", "delivery"):
            with self.subTest(chart=chart):
                self.assertEqual(self.render(chart, {}), [])

    def test_disabled_identity_has_no_broken_blueprint_volume(self):
        values = self.values("access")
        values["global"]["platform"]["identity"]["enabled"] = False
        docs = self.render("access", values)
        cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "platform-authentik-applications")
        self.assertEqual(cm["data"], {})

    def test_argocd_network_selectors_match_platform_apps_release_labels(self):
        values = self.values("delivery")
        values["networkPolicy"] = {"enabled": True, "gitHosts": ["git.example.test"]}
        docs = self.render("delivery", values)
        policy = next(d for d in docs if d["kind"] == "CiliumNetworkPolicy")
        catalog = yaml.safe_load((ROOT / "charts/compositions/platform-apps/0/1/values.yaml").read_text())
        recipe = catalog["catalog"]["argoCd"]
        self.assertEqual(recipe["release"], values["identity"]["argocdRelease"])
        self.assertEqual(recipe["namespace"], values["identity"]["namespaceOverride"])
        components = (
            "server", "application-controller", "applicationset-controller",
            "notifications-controller", "repo-server", "redis", "redis-secret-init",
        )
        pods = {
            component: {
                "io.kubernetes.pod.namespace": recipe["namespace"],
                "app.kubernetes.io/part-of": "argocd",
                "app.kubernetes.io/instance": recipe["release"],
                "app.kubernetes.io/component": component,
            }
            for component in components
        }
        self.assertFalse(any(d["kind"] in ("Deployment", "StatefulSet", "Job") for d in docs))

        def matches(selector, labels):
            key = lambda k: k.removeprefix("k8s:")
            if any(labels.get(key(k)) != v for k, v in selector.get("matchLabels", {}).items()):
                return False
            return all(labels.get(key(e["key"])) in e["values"]
                       for e in selector.get("matchExpressions", []))

        def grants(source, target, port, direction):
            own, peer = (source, target) if direction == "egress" else (target, source)
            peer_key = "toEndpoints" if direction == "egress" else "fromEndpoints"
            return any(
                matches(spec["endpointSelector"], pods[own]) and
                any(any(matches(sel, pods[peer]) for sel in rule.get(peer_key, [])) and
                    any(str(p["port"]) == str(port)
                        for group in rule.get("toPorts", []) for p in group.get("ports", []))
                    for rule in spec.get(direction, []))
                for spec in policy["specs"])

        for source, target, port in [
            ("server", "repo-server", 8081),
            ("application-controller", "repo-server", 8081),
            ("applicationset-controller", "repo-server", 8081),
            ("notifications-controller", "repo-server", 8081),
            ("repo-server", "redis", 6379),
            ("server", "redis", 6379),
        ]:
            with self.subTest(source=source, target=target):
                self.assertTrue(grants(source, target, port, "egress"))
                self.assertTrue(grants(source, target, port, "ingress"))
        self.assertFalse(grants("redis", "repo-server", 8081, "egress"))
        for component in ("redis", "repo-server"):
            self.assertFalse(any(matches(s["endpointSelector"], pods[component]) and
                                 any("kube-apiserver" in e.get("toEntities", []) for e in s.get("egress", []))
                                 for s in policy["specs"]))
        self.assertNotIn("world", yaml.safe_dump(policy))

    def test_auth_network_limits_database_and_operator_peers(self):
        values = self.values("access")
        values["networkPolicy"] = {"enabled": True, "database": {"enabled": True, "backupHosts": ["s3.example.test"]}}
        docs = self.render("access", values)
        policies = [d for d in docs if d["kind"] == "CiliumNetworkPolicy"]
        self.assertEqual(len(policies), 3)
        database = next(p["spec"] for p in policies if p["metadata"]["name"].endswith("identity-database"))
        self.assertEqual(database["endpointSelector"]["matchLabels"]["k8s:cnpg.io/cluster"], "authentik-db")
        operator = next(e for e in database["ingress"] if any(p["port"] == "8000" for g in e["toPorts"] for p in g["ports"]))
        self.assertEqual(operator["fromEndpoints"][0]["matchLabels"]["k8s:io.kubernetes.pod.namespace"], "cnpg-system")
        auth = next(p["spec"] for p in policies if p["metadata"]["name"].endswith("authentik-foundation"))
        self.assertEqual(auth["ingress"], [])
        self.assertFalse(any("toEntities" in e for e in auth["egress"]))
        self.assertNotIn("world", yaml.safe_dump(policies))
        # Selector must match the platform-apps catalog.authentik release
        # (release `authentik`, upstream server component `server`), not the
        # identity chart's own release name.
        self.assertEqual(
            auth["endpointSelector"]["matchLabels"]["k8s:app.kubernetes.io/instance"], "authentik")
        ingress = next(p["spec"] for p in policies if p["metadata"]["name"].endswith("authentik-ingress"))
        self.assertEqual(
            ingress["endpointSelector"]["matchLabels"]["k8s:app.kubernetes.io/component"], "server")
        self.assertEqual(
            ingress["endpointSelector"]["matchLabels"]["k8s:app.kubernetes.io/instance"], "authentik")


if __name__ == "__main__":
    unittest.main()
