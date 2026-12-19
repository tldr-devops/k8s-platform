import json, unittest, pathlib, re, sys, shutil, tempfile
import yaml
from jsonschema import Draft7Validator
ROOT = pathlib.Path(__file__).resolve().parents[1]
CHARTS = ROOT / "charts"
sys.path.insert(0,str(ROOT/"scripts"))
import chart_paths
from chart_paths import EXPECTED_NAMES, baseline_chart_index, build_index, resolve_chart, resolve_dependency
def read(p): return yaml.safe_load(p.read_text())
CHART_PATHS = build_index(CHARTS)
class ChartIndex(unittest.TestCase):
    def test_documented_catalog_matches_indexed_chart_inventory(self):
        documented = {}
        catalog = (ROOT / "docs/catalog.md").read_text()
        for line in catalog.splitlines():
            match = re.fullmatch(r"\| `([^`]+)` \| (.+) \|", line)
            if not match:
                continue
            role, listed = match.groups()
            self.assertNotIn(role, documented, f"duplicate catalog role: {role}")
            names = [name.strip().removesuffix(" (not installable)") for name in listed.split(",")]
            self.assertTrue(all(names), f"empty chart name in role {role}")
            self.assertEqual(len(names), len(set(names)), f"duplicate chart name in role {role}")
            documented[role] = set(names)

        indexed = {}
        for name, path in CHART_PATHS.items():
            relative = path.relative_to(CHARTS)
            role, package = relative.parts[:2]
            self.assertEqual(package, name)
            indexed.setdefault(role, set()).add(name)
        self.assertEqual(documented, indexed, "docs/catalog.md inventory must match indexed chart names")

    def test_chart_metadata_and_schema(self):
        self.assertEqual(set(CHART_PATHS),EXPECTED_NAMES)
        self.assertEqual(len(CHART_PATHS),24)
        for name,d in sorted(CHART_PATHS.items()):
            with self.subTest(chart=name):
                chart=read(d/"Chart.yaml")
                self.assertEqual(chart["name"],name)
                if name == 'platform-apps':
                    self.assertEqual(d.parent.parent.name, name)
                    self.assertEqual([d.parent.name, d.name], chart['version'].split('.')[:2])
                else:
                    self.assertEqual(chart["name"],d.parent.name)
                    self.assertEqual(d.name, "v" + chart["version"].split(".")[0])
                self.assertEqual(chart["apiVersion"],"v2")
                self.assertRegex(chart["version"],r"^\d+\.\d+\.\d+$")
                s=json.loads((d/"values.schema.json").read_text())
                Draft7Validator.check_schema(s)
                Draft7Validator(s).validate(read(d/"values.yaml"))
    def test_messaging_source_package_is_retired(self):
        self.assertNotIn("messaging", CHART_PATHS)
        self.assertFalse((CHARTS / "capabilities" / "messaging").exists())
    def test_legacy_root_artifact_directories_are_removed_and_public_examples_are_retained(self):
        # `examples/` is the plan-authorized public example catalog, not a
        # legacy artifact directory. Keep rejecting the retired root artifacts.
        for name in ("catalog", "integrations", "profiles", "schemas", "values", "vendor"):
            with self.subTest(directory=name):
                self.assertFalse((ROOT / name).exists())
        examples = ROOT / "examples"
        self.assertTrue(examples.is_dir())
        self.assertTrue((examples / "README.md").is_file())
        self.assertTrue((examples / "01-first-application" / "README.md").is_file())
        self.assertTrue((examples / "01-first-application" / "values.yaml").is_file())
    def test_dependencies(self):
        graph={name:[] for name in CHART_PATHS}
        local_edges=0
        helpers_consumers=set()
        for name,d in sorted(CHART_PATHS.items()):
            vals=read(d/"values.yaml")
            for dep in read(d/"Chart.yaml").get("dependencies",[]):
                with self.subTest(chart=name,dependency=dep):
                    self.assertRegex(dep["version"],r"^v?\d+\.\d+\.\d+$")
                    if dep["repository"].startswith("file://"):
                        local_edges+=1
                        other=resolve_dependency(name,dep["repository"],dep["name"],CHART_PATHS,CHARTS)
                        self.assertEqual(other,resolve_chart(dep["name"],CHART_PATHS))
                        self.assertEqual(read(other/"Chart.yaml")["version"],dep["version"])
                        self.assertEqual(read(other/"Chart.yaml")["name"],dep["name"])
                        if dep["name"]=="helpers": helpers_consumers.add(name)
                        graph[name].append(dep["name"])
                    else:
                        self.assertTrue(dep["repository"].startswith(("https://","oci://")))
                    if "condition" in dep:
                        p=vals
                        for key in dep["condition"].split("."): p=p[key]
                        self.assertIs(p,False)
        self.assertEqual(local_edges,6)
        self.assertEqual(helpers_consumers,{
            "cloudflared","kafka","postgresql","rabbitmq",
            "networking","tenants",
        })
        def visit(n,stack):
            self.assertNotIn(n,stack,"dependency cycle")
            for child in graph[n]: visit(child,stack+[n])
        for n in graph: visit(n,[])
    def test_telemetry_agent_has_no_helpers_dependency(self):
        root = resolve_chart("telemetry-agent", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "0.1.4")
        self.assertNotIn("dependencies", chart)
        self.assertFalse((root / "Chart.lock").exists())
        self.assertNotIn("helpers", schema["properties"])
        self.assertNotIn("helpers", read(root / "values.yaml"))
    def test_standalone_telemetry_pins_two_native_upstream_aliases(self):
        root = resolve_chart("telemetry-agent-standalone", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        lock = read(root / "Chart.lock")
        self.assertEqual(chart["version"], "0.1.1")
        self.assertEqual(chart["appVersion"], "0.166.0")
        self.assertEqual(
            [(dep["name"], dep["alias"], dep["version"], dep["condition"]) for dep in chart["dependencies"]],
            [
                ("opentelemetry-collector", "nodeAgent", "0.184.3", "features.agent.enabled"),
                ("opentelemetry-collector", "gateway", "0.184.3", "features.gateway.enabled"),
            ],
        )
        self.assertEqual(len(lock["dependencies"]), 2)
        self.assertEqual({dep["version"] for dep in lock["dependencies"]}, {"0.184.3"})
        self.assertEqual(
            {dep["repository"] for dep in lock["dependencies"]},
            {"https://open-telemetry.github.io/opentelemetry-helm-charts"},
        )
    def test_databases_retains_cr_templates_without_controller_or_instance_dependencies(self):
        root = resolve_chart("databases", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        values = read(root / "values.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "0.1.2")
        self.assertNotIn("dependencies", chart)
        self.assertFalse((root / "Chart.lock").exists())
        retained = {
            "mysqlInstances", "mysqlBackups", "mysqlRestores",
            "clickhouseInstances", "keeperInstances", "mongoInstances",
            "mongoBackups", "mongoRestores",
        }
        self.assertEqual(set(values) - {"enabled", "global"}, retained)
        self.assertEqual(set(schema["properties"]) - {"enabled", "global"}, retained)
    def test_delivery_retains_identity_without_upstream_controller_dependencies(self):
        root = resolve_chart("delivery", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        values = read(root / "values.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "3.0.3")
        self.assertNotIn("appVersion", chart)
        self.assertNotIn("dependencies", chart)
        self.assertFalse((root / "Chart.lock").exists())
        self.assertEqual(
            set(schema["properties"]) - {"enabled", "global"},
            {"identity", "workflowTemplates", "cronWorkflows", "argoCd", "sso", "networkPolicy"},
        )
        self.assertEqual(
            set(values) - {"enabled", "global"},
            {"identity", "workflowTemplates", "cronWorkflows", "argoCd", "sso", "networkPolicy"},
        )
        self.assertFalse(values["identity"]["enabled"])
        self.assertEqual(
            set(values["argoCd"]["configs"]),
            {"cm", "rbac"},
            "delivery values only carry ConfigMap data owned by this identity chart",
        )
    def test_networking_retains_gateway_templates_and_envoy_without_http_upstream_dependencies(self):
        root = resolve_chart("networking", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        values = read(root / "values.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "0.2.1")
        dependencies = chart.get("dependencies", [])
        self.assertEqual([dep["name"] for dep in dependencies], ["helpers", "gateway-helm"])
        envoy = dependencies[1]
        self.assertEqual(envoy["repository"], "oci://docker.io/envoyproxy")
        self.assertEqual(envoy["version"], "1.10.0")
        self.assertEqual(envoy["alias"], "envoyGateway")
        self.assertEqual(envoy["condition"], "features.envoyGateway.enabled")
        self.assertEqual(values["envoyGateway"]["nameOverride"], "envoy-gateway")
        lock = read(root / "Chart.lock")
        self.assertEqual(
            [{key: dep[key] for key in ("name", "repository", "version")} for dep in lock["dependencies"]],
            [{key: dep[key] for key in ("name", "repository", "version")} for dep in dependencies],
        )
        self.assertEqual(values["features"], {"envoyGateway": {"enabled": False}})
        self.assertNotIn("cilium", values)
        self.assertNotIn("externalDns", values)
        self.assertEqual(set(schema["properties"]["features"]["properties"]), {"envoyGateway"})
        self.assertNotIn("cilium", schema["properties"])
        self.assertNotIn("externalDns", schema["properties"])
        for template in ("foundation-gateways.yaml", "foundation-routes.yaml",
                         "gateways.yaml", "httpRoutes.yaml", "internal-dns.yaml"):
            self.assertTrue((root / "templates" / template).exists(), template)
        self.assertFalse((root / "templates" / "validate-dns.yaml").exists())
        # Exact former subchart values now live only in the disabled
        # platform-apps catalog pins; the OCI Envoy Gateway stays here.
        catalog = read(CHART_PATHS["platform-apps"] / "values.yaml")["catalog"]
        self.assertFalse(catalog["cilium"]["enabled"])
        self.assertEqual(catalog["cilium"]["source"], {
            "type": "helm", "repositoryType": "http",
            "url": "https://helm.cilium.io", "chart": "cilium", "version": "1.20.5",
        })
        self.assertEqual(catalog["cilium"]["values"], {})
        self.assertFalse(catalog["externalDns"]["enabled"])
        self.assertEqual(catalog["externalDns"]["source"], {
            "type": "helm", "repositoryType": "http",
            "url": "https://kubernetes-sigs.github.io/external-dns/",
            "chart": "external-dns", "version": "1.23.0",
        })
        self.assertEqual(catalog["externalDns"]["values"], {
            "policy": "upsert-only",
            "sources": ["gateway-httproute"],
            "labelFilter": "platform.example.org/dns-public=true",
            "domainFilters": [],
        })
    def test_security_cert_manager_uses_canonical_lowercase_dependency_name(self):
        root = resolve_chart("security", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        values = read(root / "values.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "0.3.0")
        dependency = chart["dependencies"][0]
        self.assertEqual(dependency["name"], "cert-manager")
        self.assertNotIn("alias", dependency)
        self.assertIn("cert-manager", values)
        self.assertIn("cert-manager", schema["properties"])
    def test_observability_retains_only_clickstack_backend_with_catalogued_operators(self):
        root = resolve_chart("observability", CHART_PATHS)
        chart = read(root / "Chart.yaml")
        values = read(root / "values.yaml")
        schema = json.loads((root / "values.schema.json").read_text())
        self.assertEqual(chart["version"], "0.1.2")
        dependencies = chart["dependencies"]
        self.assertEqual([dep["name"] for dep in dependencies], ["clickstack"])
        self.assertEqual(dependencies[0], {
            "name": "clickstack",
            "version": "3.8.0",
            "repository": "https://clickhouse.github.io/ClickStack-helm-charts",
            "condition": "features.clickstack.enabled",
        })
        lock = read(root / "Chart.lock")
        self.assertEqual(
            [{key: dep[key] for key in ("name", "repository", "version")} for dep in lock["dependencies"]],
            [{key: dep[key] for key in ("name", "repository", "version")} for dep in dependencies],
        )
        self.assertEqual(values["features"], {"clickstack": {"enabled": False}})
        self.assertNotIn("telemetryAgent", values)
        self.assertNotIn("telemetryAgent", schema["properties"])
        self.assertEqual(
            values["clickstack"]["clickstack"]["secrets"],
            {
                "HYPERDX_API_KEY": None,
                "CLICKHOUSE_PASSWORD": None,
                "CLICKHOUSE_APP_PASSWORD": None,
                "MONGODB_PASSWORD": None,
            },
        )
        self.assertNotIn("clickstackOperators", values)
        self.assertNotIn("opentelemetryOperator", values)
        self.assertNotIn("clickstackOperators", schema["properties"])
        self.assertNotIn("opentelemetryOperator", schema["properties"])
        self.assertNotIn("clickstackOperators", schema["properties"]["features"]["properties"])
        self.assertNotIn("opentelemetryOperator", schema["properties"]["features"]["properties"])
        guard = (root / "templates" / "validate.yaml").read_text()
        self.assertEqual(
            re.findall(r'"([A-Z_]+)"', guard),
            ["HYPERDX_API_KEY", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_APP_PASSWORD", "MONGODB_PASSWORD"],
        )

        recipes = read(CHART_PATHS["platform-apps"] / "values.yaml")["catalog"]
        self.assertFalse(recipes["clickstackOperators"]["enabled"])
        self.assertEqual(recipes["clickstackOperators"]["source"], {
            "type": "helm", "repositoryType": "http",
            "url": "https://clickhouse.github.io/ClickStack-helm-charts",
            "chart": "clickstack-operators", "version": "1.1.1",
        })
        self.assertEqual(recipes["clickstackOperators"]["values"], {})
        self.assertFalse(recipes["opentelemetryOperator"]["enabled"])
        self.assertEqual(recipes["opentelemetryOperator"]["source"], {
            "type": "helm", "repositoryType": "http",
            "url": "https://open-telemetry.github.io/opentelemetry-helm-charts",
            "chart": "opentelemetry-operator", "version": "0.129.2",
        })
        self.assertEqual(recipes["opentelemetryOperator"]["values"], {
            "manager": {"createRbacPermissions": False},
            "admissionWebhooks": {
                "certManager": {"enabled": True},
                "autoGenerateCert": {"enabled": False},
            },
        })

        ci = (ROOT / "tests/ci-observability.py").read_text()
        steps = [
            "install_catalog_chart('clickstackOperators'",
            "clickhouseclusters.clickhouse.com",
            "install_catalog_chart('opentelemetryOperator'",
            "opentelemetrycollectors.opentelemetry.io",
            "helm('clickstack'",
            "helm('platform-telemetry'",
        ]
        positions = [ci.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions), "CI must wait for operators before backend and agent releases")
        self.assertIn("helm('platform-telemetry', 'telemetry-agent'", ci)

    def test_bundle_fixtures_select_opentelemetry_operator_from_platform_apps(self):
        for name in ("management", "workload", "standalone"):
            bundle = read(ROOT / "tests/fixtures/bundles" / f"{name}.yaml")
            self.assertNotIn("opentelemetryOperator", bundle["observability"].get("features", {}))
            self.assertNotIn("telemetryAgent", bundle["observability"])
            self.assertTrue(bundle["platform-apps"]["catalog"]["opentelemetryOperator"]["enabled"])
        fixture = read(ROOT / "tests/fixtures/render-bundle.yaml")
        self.assertNotIn("observability", fixture)
        self.assertTrue(fixture["platform-apps"]["catalog"]["opentelemetryOperator"]["enabled"])
        agent = fixture["telemetry-agent"]
        self.assertTrue(agent["enabled"])
        self.assertEqual(agent["agent"], {
            "enabled": True,
            "logs": False,
            "nodeMetrics": False,
            "checkpoint": {"enabled": False},
        })
        self.assertEqual(agent["cluster"], {"enabled": True})
    def test_subchart_schema_properties_match_direct_helpers_dependencies(self):
        helper_dependents=set()
        schema_helpers=set()
        for name,path in sorted(CHART_PATHS.items()):
            chart=read(path/"Chart.yaml")
            schema=json.loads((path/"values.schema.json").read_text())
            properties=schema.get("properties",{})
            self.assertNotIn("library",properties,name)
            if any(dep.get("name")=="helpers" for dep in chart.get("dependencies",[])):
                helper_dependents.add(name)
            if "helpers" in properties:
                schema_helpers.add(name)
        self.assertEqual(schema_helpers,helper_dependents)
        self.assertNotIn("platform",helper_dependents)
        self.assertNotIn("platform",schema_helpers)
    def test_cloudflared_schema_allows_helpers_only(self):
        path=resolve_chart("cloudflared",CHART_PATHS)
        schema=json.loads((path/"values.schema.json").read_text())
        validator=Draft7Validator(schema)
        values=read(path/"values.yaml")
        values["helpers"]={}
        self.assertTrue(
            validator.is_valid(values),
            "cloudflared schema should allow helpers for its helpers dependency",
        )

        values["unrelatedUnknownProperty"]={}
        self.assertFalse(
            validator.is_valid(values),
            "cloudflared schema should reject unrelated properties",
        )
    def test_connectivity_wrapper_is_retired(self):
        self.assertNotIn("connectivity",CHART_PATHS)
        self.assertFalse((ROOT/"charts/capabilities/connectivity").exists())
    def test_no_runtime(self):
        self.assertFalse((ROOT/"scripts/platformctl.py").exists())
        self.assertNotIn("platform", CHART_PATHS)
    def test_no_default_instances(self):
        for n in ["postgresql","kafka","rabbitmq"]:
            self.assertEqual(read(resolve_chart(n,CHART_PATHS)/"values.yaml")["services"][n],{})
    def test_unknown_chart_name_is_rejected(self):
        for name in (
            "charts/capabilities/security",
            "/charts/capabilities/security",
            r"charts\capabilities\security",
            "not-a-chart",
        ):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError,"Unknown chart name"):
                resolve_chart(name,CHART_PATHS)
    def test_baseline_chart_identity_rejects_mismatched_names(self):
        path="charts/capabilities/access/v0/Chart.yaml"
        with self.assertRaisesRegex(ValueError,"basename does not match"):
            baseline_chart_index([("100644",path)],lambda _: {"name":"security","version":"0.1.0"})
    def test_baseline_recognizes_versioned_chart_and_not_dependency_cache(self):
        root = "charts/capabilities/access/v0"
        index = baseline_chart_index(
            [("100644", root + "/Chart.yaml"), ("100644", root + "/charts/vendor/Chart.yaml")],
            lambda path: {"name": "access", "version": "0.1.0"},
        )
        self.assertEqual(index, {"access": root})
    def test_baseline_omits_only_explicitly_retired_roots(self):
        access = "charts/capabilities/access/v0"
        index = baseline_chart_index(
            [
                ("100644", access + "/Chart.yaml"),
                ("100644", "charts/capabilities/cache/v9/Chart.yaml"),
                ("100644", "charts/capabilities/messaging/v0/Chart.yaml"),
                ("100644", "charts/capabilities/connectivity/v0/Chart.yaml"),
                ("100644", "charts/capabilities/connectivity/v0/charts/tailscale-operator-1.104.7.tgz/Chart.yaml"),
            ],
            lambda path: {"name": "access", "version": "0.1.0"},
        )
        self.assertEqual(index, {"access": access})
        with self.assertRaisesRegex(ValueError, "Unrecognized baseline chart root"):
            baseline_chart_index(
                [("100644", "charts/capabilities/messaging/v1/Chart.yaml")],
                lambda _: {"name": "messaging", "version": "1.0.0"},
            )
        with self.assertRaisesRegex(ValueError, "Unrecognized baseline chart root"):
            baseline_chart_index(
                [("100644", "charts/capabilities/connectivity/v1/Chart.yaml")],
                lambda _: {"name": "connectivity", "version": "1.0.0"},
            )
    def test_baseline_rejects_legacy_flat_roots(self):
        with self.assertRaisesRegex(ValueError,"Unrecognized baseline chart root"):
            baseline_chart_index(
                [("100644","charts/access/Chart.yaml")],
                lambda _: {"name":"access","version":"0.1.0"},
            )
    def test_baseline_rejects_symlinks_in_chart_tree(self):
        with self.assertRaisesRegex(ValueError,"Symlink is not allowed"):
            baseline_chart_index(
                [("120000","charts/capabilities/access/v0/Chart.yaml")],
                lambda _: {"name":"access","version":"0.1.0"},
            )
    def test_current_chart_index_rejects_duplicate_identity(self):
        original_groups=chart_paths.ROLE_GROUPS
        original_domains=chart_paths.EXPECTED_TOP_LEVEL
        try:
            # A second valid package root is needed to exercise duplicate identity directly.
            chart_paths.ROLE_GROUPS={**original_groups,("duplicate",): ("access",)}
            chart_paths.EXPECTED_TOP_LEVEL=original_domains | {"duplicate"}
            with tempfile.TemporaryDirectory() as temporary:
                copy=pathlib.Path(temporary)/"charts"
                shutil.copytree(CHARTS,copy,ignore=shutil.ignore_patterns("charts"))
                duplicate=copy/"duplicate"/"access"/"v0"
                duplicate.mkdir(parents=True)
                shutil.copy2(copy/"capabilities"/"access"/"v0"/"Chart.yaml",duplicate/"Chart.yaml")
                with self.assertRaisesRegex(ValueError,"Duplicate chart name: access"):
                    build_index(copy)
        finally:
            chart_paths.ROLE_GROUPS=original_groups
            chart_paths.EXPECTED_TOP_LEVEL=original_domains
    def test_current_chart_index_rejects_root_name_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            copy=pathlib.Path(temporary)/"charts"
            shutil.copytree(CHARTS,copy,ignore=shutil.ignore_patterns("charts"))
            manifest=copy/"capabilities"/"access"/"v0"/"Chart.yaml"
            text,count=re.subn(r"(?m)^name:.*$","name: security",manifest.read_text(),count=1)
            self.assertEqual(count,1)
            manifest.write_text(text)
            with self.assertRaisesRegex(ValueError,"Chart directory basename does not match"):
                build_index(copy)
    def test_dependency_path_cannot_escape_charts_root(self):
        with self.assertRaisesRegex(ValueError,"escapes charts/"):
            resolve_dependency("kafka","file://../../../../instances/kafka/v4","helpers",CHART_PATHS,CHARTS)
    def test_local_dependency_through_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            copy=pathlib.Path(temporary)/"charts"
            shutil.copytree(CHARTS,copy,ignore=shutil.ignore_patterns("charts"))
            paths=build_index(copy)
            target=copy/"instances"/"kafka"
            real_target=copy/"instances"/"kafka-real"
            target.rename(real_target)
            target.symlink_to(real_target,target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"Symlink"):
                resolve_dependency("kafka","file://../../../libraries/helpers/v0","helpers",paths,copy)
    def test_applications_has_no_subchart_dependency(self):
        self.assertEqual(read(CHART_PATHS["applications"]/"Chart.yaml").get("dependencies",[]),[])
        self.assertFalse((CHART_PATHS["applications"]/"Chart.lock").exists())
    def test_autoscaling_has_no_subchart_dependency(self):
        self.assertEqual(read(CHART_PATHS["autoscaling"]/"Chart.yaml").get("dependencies",[]),[])
        self.assertFalse((CHART_PATHS["autoscaling"]/"Chart.lock").exists())
    def test_storage_has_no_subchart_dependency(self):
        self.assertEqual(read(CHART_PATHS["storage"]/"Chart.yaml").get("dependencies",[]),[])
        self.assertFalse((CHART_PATHS["storage"]/"Chart.lock").exists())
    def test_backup_has_no_subchart_dependency(self):
        self.assertEqual(read(CHART_PATHS["backup"]/"Chart.yaml").get("dependencies",[]),[])
        self.assertFalse((CHART_PATHS["backup"]/"Chart.lock").exists())
    def test_chart_roots_reject_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            copy=pathlib.Path(temporary)/"charts"
            shutil.copytree(CHARTS,copy,ignore=shutil.ignore_patterns("charts"))
            source=copy/"capabilities/security"
            target=copy/"capabilities/security-target"
            source.rename(target)
            source.symlink_to(copy/"capabilities/access",target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"Symlink"):
                build_index(copy)
    def test_helpers_identity_is_current_only(self):
        self.assertIn("helpers",EXPECTED_NAMES)
        self.assertNotIn("library",EXPECTED_NAMES)
        self.assertEqual(resolve_chart("helpers",CHART_PATHS).parent.name,"helpers")
        with self.assertRaisesRegex(ValueError,"Unknown chart name"):
            resolve_chart("library",CHART_PATHS)
    def test_platform_apps_is_the_only_delivery_composition(self):
        self.assertNotIn("platform-gitops",CHART_PATHS)
        self.assertEqual(
            {name for name in CHART_PATHS if name.startswith("platform-")},
            {"platform-apps"},
        )
        self.assertIn("platform-apps",CHART_PATHS)
    def test_current_chart_index_rejects_unrecognized_role_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            copy=pathlib.Path(temporary)/"charts"
            shutil.copytree(CHARTS,copy,ignore=shutil.ignore_patterns("charts"))
            unexpected=copy/"unknown-role"/"unrecognized"
            unexpected.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError,"Unexpected charts/ role roots"):
                build_index(copy)
if __name__=="__main__": unittest.main()
