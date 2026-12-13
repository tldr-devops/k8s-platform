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

def bundle_values(*extra):
    value = {}
    for file in ("scripts/contracts/global.values.yaml", "tests/fixtures/bundles/minimal.yaml",
                 "tests/fixtures/bundles/minimal-single-node.yaml", "tests/fixtures/minimal-consumer.values.yaml", *extra):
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
        source = source or bundle_values()
        return {"global": source["global"], **source["networking"]}

    def test_minimal_bundle_fixture_disables_public_gateway_and_keeps_private(self):
        gateways = bundle_values()["global"]["platform"]["network"]["gateways"]
        self.assertTrue(gateways["private"]["enabled"])
        self.assertFalse(gateways["public"]["enabled"])
        public = bundle_values("tests/fixtures/bundles/minimal-public-cloudflare.yaml")["global"]["platform"]["network"]["gateways"]["public"]
        self.assertTrue(public["enabled"])
        self.assertEqual(public["driver"], "envoyGateway")
        self.assertEqual(public["serviceType"], "ClusterIP")
        overlay = bundle_values("tests/fixtures/bundles/minimal-public-cloudflare.yaml")
        self.assertTrue(overlay["networking"]["routing"]["publicEnabled"])

    def test_standalone_networking_is_private_without_public_opt_in(self):
        # Offline render only. The shared common baseline still carries
        # public.enabled=true as data, but the standalone chart default
        # routing.publicEnabled=false must keep routing private-only until
        # a consumer opts in explicitly at the networking chart scope.
        chart_values = yaml.safe_load(
            (resolve_chart("networking") / "values.yaml").read_text())
        self.assertFalse(chart_values["routing"]["publicEnabled"])
        common = yaml.safe_load((ROOT / "scripts/contracts/global.values.yaml").read_text())["global"]
        self.assertTrue(common["platform"]["network"]["gateways"]["public"]["enabled"])
        value = {"global": copy.deepcopy(common), "routing": {"enabled": True}}
        docs = self.render("networking", value)
        gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
        self.assertEqual(set(gateways), {"private"})
        self.assertNotIn("platform-public", {d["metadata"]["name"] for d in docs})
        self.assertNotIn("cilium-gateway-public", str(docs))

        # A public route must fail closed, not dangle on a missing Gateway.
        value["global"]["platform"]["network"]["routes"] = {
            "external-app": {
                "enabled": True, "hostname": "app.example.invalid",
                "namespace": "apps", "exposure": "public", "auth": "oidc",
                "oidcConfigured": True,
                "service": {"name": "app", "port": 80},
            },
        }
        self.assertIn("routing.publicEnabled", self.render("networking", value, fails=True))

        # Explicit networking-scope opt-in renders the public Gateway.
        value["routing"]["publicEnabled"] = True
        docs = self.render("networking", value)
        gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
        self.assertEqual(set(gateways), {"private", "public"})
        self.assertEqual(gateways["public"]["spec"]["gatewayClassName"], "platform-public")
        routes = [d for d in docs if d["kind"] == "HTTPRoute"]
        self.assertEqual({d["metadata"]["name"] for d in routes}, {"external-app"})
        self.assertEqual(routes[0]["spec"]["parentRefs"][0]["name"], "public")

    def test_minimal_base_has_only_private_gateway_dns_and_native_oidc_routes_on_supported_minors(self):
        for minor in ("1.34.0", "1.35.0", "1.36.0"):
            with self.subTest(minor=minor):
                docs = self.render("networking", self.networking(), minor)
                gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
                self.assertEqual(set(gateways), {"private"})
                self.assertNotIn("platform-public", {d["metadata"]["name"] for d in docs})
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
        source = bundle_values("tests/fixtures/bundles/minimal-public-cloudflare.yaml")
        value = self.networking(source)
        value["features"]["envoyGateway"]["enabled"] = False # controller separately reconciled
        docs = self.render("networking", value)
        gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
        self.assertEqual(set(gateways), {"private", "public"})
        self.assertEqual(gateways["public"]["spec"]["gatewayClassName"], "platform-public-envoy")
        self.assertEqual(gateways["private"]["spec"]["gatewayClassName"], "platform-private")
        proxy = next(d for d in docs if d["kind"] == "EnvoyProxy")
        self.assertEqual(proxy["spec"]["provider"]["kubernetes"]["envoyService"]["type"], "ClusterIP")
        self.assertTrue(any(d["kind"] == "CiliumGatewayClassConfig" for d in docs))

    def test_consumer_application_values_are_synthetic_and_digest_free(self):
        path = ROOT / "tests/fixtures/consumer-application-values.yaml"
        values = yaml.safe_load(path.read_text())
        self.assertEqual(values["image"], {"repository": "registry.example.invalid/platform/demo-web", "tag": "example-only"})
        self.assertNotRegex(path.read_text(), r"sha256:[0-9a-f]{64}")

    def test_tenant_guardrails_retained_but_rbac_and_explicit_access_are_not(self):
        # Offline render only: retention annotations are asserted on the rendered
        # objects; no Helm/Argo lifecycle or runtime retention is claimed here.
        tenant = {
            "groups": ["example-developers"],
            "allowIntraNamespace": True,
            "extraIngress": [{"from": [{"podSelector": {"matchLabels": {"app": "example"}}}]}],
            "extraEgress": [{"to": [{"podSelector": {"matchLabels": {"app": "example"}}}]}],
        }
        value = {
            "global": {"platform": {"annotations": {"common": {"example.org/team": "platform"}}}},
            "foundation": {"tenants": {"example-tenant": tenant}},
        }
        docs = self.render("tenants", value)
        by_key = {(d["kind"], d["metadata"]["name"]): d for d in docs}
        retained = [
            ("Namespace", "example-tenant"),
            ("ResourceQuota", "tenant-quota"),
            ("LimitRange", "tenant-limits"),
            ("NetworkPolicy", "tenant-default-deny"),
            ("NetworkPolicy", "tenant-dns"),
        ]
        for key in retained:
            with self.subTest(retained=key):
                annotations = by_key[key]["metadata"]["annotations"]
                self.assertEqual(annotations["helm.sh/resource-policy"], "keep")
                self.assertEqual(annotations["argocd.argoproj.io/sync-options"], "Prune=confirm,Delete=confirm")
                self.assertEqual(annotations["example.org/team"], "platform")
        not_retained = [
            ("Role", "developer"),
            ("RoleBinding", "developers"),
            ("NetworkPolicy", "tenant-explicit-access"),
        ]
        for key in not_retained:
            with self.subTest(not_retained=key):
                # Present in this render, so absence of retention is meaningful:
                # stale grants/allowances must prune normally on removal.
                self.assertIn(key, by_key)
                annotations = by_key[key]["metadata"].get("annotations", {})
                self.assertNotIn("helm.sh/resource-policy", annotations)
                self.assertNotIn("argocd.argoproj.io/sync-options", annotations)

        # Opt-out: networkPolicy=false renders no tenant NetworkPolicies, while
        # quota/limits and the Namespace remain retained guardrails.
        value["foundation"]["tenants"]["example-tenant"]["networkPolicy"] = False
        docs = self.render("tenants", value)
        keys = {(d["kind"], d["metadata"]["name"]) for d in docs}
        self.assertEqual({name for kind, name in keys if kind == "NetworkPolicy"}, set())
        for key in retained[:3]:
            self.assertIn(key, keys)


    def test_authentik_identity_only_and_minimal_tls_preset_never_mounts_ca_private_key(self):
        # Offline render only: the access chart is identity-only (blueprint,
        # runtime ServiceAccount, foundation policies); upstream Authentik
        # Deployments come from the platform-apps catalog.authentik recipe,
        # whose rendered Deployment mounts are a live-chart check, not this
        # offline render. The former cross-chart fixture's PostgreSQL TLS values
        # are preserved verbatim in the minimal-authentik preset and asserted
        # here as values (CA-only volume projection, secretKeyRef password).
        source = bundle_values()
        docs = self.render("access", {"global": source["global"], **source["access"]})
        self.assertFalse(any(d["kind"] in ("Deployment", "StatefulSet", "Secret") for d in docs))
        self.assertEqual({d["kind"] for d in docs},
                         {"ConfigMap", "ServiceAccount", "CiliumNetworkPolicy"})
        sa = next(d for d in docs if d["kind"] == "ServiceAccount")
        self.assertEqual(sa["metadata"]["name"], "authentik-runtime")
        self.assertFalse(sa["automountServiceAccountToken"])
        cm = next(d for d in docs if d["kind"] == "ConfigMap")
        self.assertEqual(cm["metadata"]["name"], "platform-authentik-applications")

        preset = yaml.safe_load(
            (ROOT / "charts/compositions/platform-apps/0/1/presets/minimal-authentik.yaml").read_text())
        recipe_values = preset["catalog"]["authentik"]["values"]
        self.assertTrue(preset["catalog"]["authentik"]["enabled"])
        self.assertEqual(recipe_values["authentik"]["existingSecret"]["secretName"], "authentik-config")
        for component in ("server", "worker"):
            values = recipe_values[component]
            volume = next(v for v in values["volumes"] if v["name"] == "postgres-ca")
            self.assertEqual(volume["secret"]["items"], [{"key": "ca.crt", "path": "ca.crt"}])
            self.assertEqual(volume["secret"]["secretName"], "authentik-db-ca")
            mount = next(m for m in values["volumeMounts"] if m["name"] == "postgres-ca")
            self.assertEqual((mount["mountPath"], mount["readOnly"]), ("/postgres-ca", True))
            env = {x["name"]: x for x in values["env"]}
            self.assertEqual(env["AUTHENTIK_POSTGRESQL__SSLMODE"]["value"], "verify-full")
            self.assertEqual(env["AUTHENTIK_POSTGRESQL__SSLROOTCERT"]["value"], "/postgres-ca/ca.crt")
            password = env["AUTHENTIK_POSTGRESQL__PASSWORD"]
            self.assertNotIn("value", password)
            self.assertEqual(password["valueFrom"]["secretKeyRef"],
                             {"name": "authentik-db-app", "key": "password"})

    def test_minimal_authentik_postgresql_is_a_separate_pinned_instance_source(self):
        source = {}
        for path in (
            "scripts/contracts/global.values.yaml",
            "tests/fixtures/bundles/minimal.yaml",
            "tests/fixtures/minimal-consumer.values.yaml",
        ):
            merge(source, yaml.safe_load((ROOT / path).read_text()))

        self.assertNotIn("databases", source)
        postgresql_values = copy.deepcopy(source["postgresql"])
        self.assertTrue(postgresql_values.pop("enabled"))
        instance = postgresql_values["services"]["postgresql"]["authentik-db"]
        self.assertEqual(
            {key: instance[key] for key in ("namespace", "database", "owner")},
            {"namespace": "access", "database": "authentik", "owner": "authentik"},
        )
        self.assertEqual(instance["backup"], {
            "enabled": True,
            "existingObjectStore": "authentik-backups",
        })
        self.assertEqual(source["global"]["platform"]["backup"]["retention"], "30d")

        chart = yaml.safe_load((ROOT / "charts/instances/postgresql/v18/Chart.yaml").read_text())
        defaults = yaml.safe_load((ROOT / "charts/instances/postgresql/v18/values.yaml").read_text())
        self.assertEqual((chart["version"], chart["appVersion"]), ("18.0.0", "18.7"))
        self.assertEqual(defaults["defaults"]["postgresql"]["image"],
                         "ghcr.io/cloudnative-pg/postgresql:18.7-system-trixie")
        self.assertEqual(defaults["defaults"]["postgresql"]["storage"], "20Gi")

        def render_instance(bundle):
            values = copy.deepcopy(bundle["postgresql"])
            self.assertTrue(values.pop("enabled"))
            return self.render("postgresql", {"global": bundle["global"], **values})

        def assert_backup_and_storage(docs, instances, sync_replicas):
            cluster = next(d for d in docs if d["kind"] == "Cluster")
            self.assertEqual((cluster["metadata"]["name"], cluster["metadata"]["namespace"]),
                             ("authentik-db", "access"))
            spec = cluster["spec"]
            self.assertEqual(spec["instances"], instances)
            self.assertEqual(spec["imageName"], "ghcr.io/cloudnative-pg/postgresql:18.7-system-trixie")
            self.assertEqual(spec["storage"], {"size": "20Gi", "storageClass": "local-path"})
            self.assertEqual(spec["bootstrap"]["initdb"], {"database": "authentik", "owner": "authentik"})
            self.assertEqual(spec["plugins"], [{
                "name": "barman-cloud.cloudnative-pg.io",
                "isWALArchiver": True,
                "parameters": {"barmanObjectName": "authentik-backups"},
            }])
            scheduled = next(d for d in docs if d["kind"] == "ScheduledBackup")
            self.assertEqual(scheduled["spec"], {
                "cluster": {"name": "authentik-db"},
                "schedule": "0 0 2 * * *",
                "backupOwnerReference": "none",
                "immediate": True,
                "method": "plugin",
                "pluginConfiguration": {"name": "barman-cloud.cloudnative-pg.io"},
            })
            self.assertFalse(any(d["kind"] == "ObjectStore" for d in docs))
            if sync_replicas:
                self.assertEqual(spec["postgresql"]["synchronous"], {
                    "method": "any", "number": sync_replicas, "dataDurability": "required",
                })
            else:
                self.assertNotIn("postgresql", spec)

        ha_docs = render_instance(source)
        assert_backup_and_storage(ha_docs, instances=3, sync_replicas=1)
        ha_cluster = next(d for d in ha_docs if d["kind"] == "Cluster")
        self.assertEqual(ha_cluster["spec"]["affinity"]["podAntiAffinityType"], "required")
        self.assertTrue(ha_cluster["spec"]["enablePDB"])

        single = copy.deepcopy(source)
        merge(single, yaml.safe_load((ROOT / "tests/fixtures/bundles/minimal-single-node.yaml").read_text()))
        single_docs = render_instance(single)
        assert_backup_and_storage(single_docs, instances=1, sync_replicas=0)
        single_cluster = next(d for d in single_docs if d["kind"] == "Cluster")
        self.assertEqual(single_cluster["spec"]["affinity"]["podAntiAffinityType"], "preferred")
        self.assertFalse(single_cluster["spec"]["enablePDB"])

    def test_minimal_authentik_database_controller_overlay_keeps_catalog_pins(self):
        preset = yaml.safe_load(
            (ROOT / "charts/compositions/platform-apps/0/1/presets/minimal-authentik-database-controllers.yaml").read_text()
        )
        catalog = yaml.safe_load(
            (ROOT / "charts/compositions/platform-apps/0/1/values.yaml").read_text()
        )["catalog"]
        self.assertTrue(preset["enabled"])
        self.assertEqual(
            {name for name, recipe in preset["catalog"].items() if recipe["enabled"]},
            {"cloudnativePg", "barmanCloud"},
        )
        expected = {
            "cloudnativePg": ("cloudnative-pg", "0.29.2", {
                "fullnameOverride": "cnpg",
                "config": {"clusterWide": True},
                "monitoring": {"podMonitorEnabled": False},
            }),
            "barmanCloud": ("plugin-barman-cloud", "0.9.0", {"fullnameOverride": "barman-cloud"}),
        }
        for name, (chart_name, version, values) in expected.items():
            recipe = catalog[name]
            self.assertFalse(recipe["enabled"])
            self.assertEqual((recipe["source"]["chart"], recipe["source"]["version"]),
                             (chart_name, version))
            self.assertEqual(recipe["values"], values)
