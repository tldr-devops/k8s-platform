"""Security-relevant render and propagation checks; no cluster execution."""
import copy
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM") or shutil.which("helm")
sys.path.insert(0,str(ROOT/"scripts"))
from chart_paths import resolve_chart

def merge(base, update):
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base

def profile(*extra):
    value = {}
    for file in ("values/common.yaml", "profiles/minimal/values.yaml",
                 "profiles/minimal/single-node.yaml", "examples/minimal-consumer.values.yaml", *extra):
        merge(value, yaml.safe_load((ROOT / file).read_text()))
    return value

@unittest.skipUnless(HELM, "Helm is required")
class FoundationRender(unittest.TestCase):
    def render(self, chart, value, minor="1.36.0", fails=False):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as values:
            yaml.safe_dump(value, values); values.flush()
            result = subprocess.run([HELM, "template", "foundation", str(resolve_chart(chart)),
                                     "-f", values.name, "--kube-version", minor],
                                    text=True, capture_output=True)
        if fails:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return [d for d in yaml.safe_load_all(result.stdout) if d]

    def networking(self, source=None):
        source = source or profile()
        return {"global": source["global"], **source["networking"]}

    def test_two_gateways_dns_and_native_oidc_routes_on_supported_minors(self):
        for minor in ("1.34.0", "1.35.0", "1.36.0"):
            with self.subTest(minor=minor):
                docs = self.render("networking", self.networking(), minor)
                gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
                self.assertEqual(set(gateways), {"private", "public"})
                for gateway in gateways.values():
                    self.assertEqual(gateway["spec"]["listeners"][0]["allowedRoutes"]["namespaces"]["from"], "Selector")
                cfg = next(d for d in docs if d["kind"] == "CiliumGatewayClassConfig" and d["metadata"]["name"] == "platform-private")
                self.assertEqual(cfg["spec"]["service"]["loadBalancerClass"], "tailscale")
                self.assertFalse(cfg["spec"]["service"]["allocateLoadBalancerNodePorts"])
                routes = [d for d in docs if d["kind"] == "HTTPRoute"]
                self.assertEqual({d["metadata"]["name"] for d in routes}, {"authentik", "argocd"})
                self.assertTrue(all(d["spec"]["parentRefs"][0]["name"] == "private" for d in routes))
                dns = next(d for d in docs if d["kind"] == "ConfigMap")["data"]["platform.override"]
                self.assertIn("cilium-gateway-private.networking.svc.cluster.local", dns)
                self.assertNotIn("cilium-gateway-public", dns)

    def test_private_gateway_cannot_be_nodeport(self):
        value = self.networking()
        value["global"]["platform"]["network"]["gateways"]["private"]["serviceType"] = "NodePort"
        self.assertIn("Private Gateway", self.render("networking", value, fails=True))

    def test_oidc_is_not_just_a_route_label(self):
        value = self.networking()
        value["global"]["platform"]["network"]["routes"]["new-app"] = {
            "namespace": "apps", "hostname": "new.apps.example.invalid",
            "auth": "oidc", "service": {"name": "app", "port": 80}}
        self.assertIn("oidcConfigured", self.render("networking", value, fails=True))
        value["global"]["platform"]["network"]["routes"]["new-app"]["auth"] = "none"
        self.assertIn("anonymousAllowed", self.render("networking", value, fails=True))

    def test_sso_cannot_silently_fall_back_to_http(self):
        value = self.networking()
        value["global"]["platform"]["tls"]["enabled"] = False
        for gateway in value["global"]["platform"]["network"]["gateways"].values():
            gateway["httpEnabled"] = True
        self.assertIn("OIDC routes require TLS", self.render("networking", value, fails=True))

    def test_cloudflare_overlay_does_not_create_public_lb(self):
        source = profile("profiles/minimal/public-cloudflare.yaml")
        value = self.networking(source)
        value["features"]["envoyGateway"]["enabled"] = False # controller separately reconciled
        docs = self.render("networking", value)
        proxy = next(d for d in docs if d["kind"] == "EnvoyProxy")
        self.assertEqual(proxy["spec"]["provider"]["kubernetes"]["envoyService"]["type"], "ClusterIP")
        self.assertTrue(any(d["kind"] == "CiliumGatewayClassConfig" for d in docs))

    def test_consumer_application_values_are_synthetic_and_digest_free(self):
        path = ROOT / "tests/fixtures/consumer-application-values.yaml"
        values = yaml.safe_load(path.read_text())
        self.assertEqual(values["image"], {"repository": "registry.example.invalid/platform/demo-web", "tag": "example-only"})
        self.assertNotRegex(path.read_text(), r"sha256:[0-9a-f]{64}")


    def test_authentik_database_tls_never_mounts_ca_private_key(self):
        source = profile()
        docs = self.render("access", {"global": source["global"], **source["access"]})
        deployments = [d for d in docs if d["kind"] == "Deployment"]
        self.assertEqual(len(deployments), 2)
        for deployment in deployments:
            pod = deployment["spec"]["template"]["spec"]
            volume = next(v for v in pod["volumes"] if v["name"] == "postgres-ca")
            self.assertEqual(volume["secret"]["items"], [{"key": "ca.crt", "path": "ca.crt"}])
            container = pod["containers"][0]
            env = {x["name"]: x.get("value") for x in container["env"]}
            self.assertEqual(env["AUTHENTIK_POSTGRESQL__SSLMODE"], "verify-full")
            self.assertEqual(env["AUTHENTIK_POSTGRESQL__SSLROOTCERT"], "/postgres-ca/ca.crt")
