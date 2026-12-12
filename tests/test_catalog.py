import copy, json, unittest, pathlib, re, sys, shutil, tempfile
import yaml
from jsonschema import Draft7Validator
ROOT = pathlib.Path(__file__).resolve().parents[1]
CHARTS = ROOT / "charts"
MINIMAL_PROFILES = ROOT / "profiles" / "minimal"
sys.path.insert(0,str(ROOT/"scripts"))
import chart_paths
from chart_paths import EXPECTED_NAMES, baseline_chart_index, build_index, resolve_chart, resolve_dependency
def read(p): return yaml.safe_load(p.read_text())
def merge_profile(base, update):
    result = copy.deepcopy(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_profile(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result
CHART_PATHS = build_index(CHARTS)
class Catalog(unittest.TestCase):
    def test_chart_metadata_and_schema(self):
        self.assertEqual(set(CHART_PATHS),EXPECTED_NAMES)
        self.assertEqual(len(CHART_PATHS),26)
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
        self.assertEqual(local_edges,13)
        self.assertEqual(helpers_consumers,{
            "cloudflared","kafka","postgresql","rabbitmq",
            "telemetry-agent","networking","tenants",
        })
        def visit(n,stack):
            self.assertNotIn(n,stack,"dependency cycle")
            for child in graph[n]: visit(child,stack+[n])
        for n in graph: visit(n,[])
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
    def test_connectivity_schema_allows_cloudflared_helpers_only(self):
        path=resolve_chart("connectivity",CHART_PATHS)
        schema=json.loads((path/"values.schema.json").read_text())
        validator=Draft7Validator(schema)
        values=read(path/"values.yaml")
        values["cloudflared"]["helpers"]={}
        self.assertTrue(
            validator.is_valid(values),
            "connectivity schema should allow cloudflared.helpers for its helpers dependency",
        )

        values["cloudflared"]["unrelatedUnknownProperty"]={}
        self.assertFalse(
            validator.is_valid(values),
            "connectivity schema should reject unrelated cloudflared properties",
        )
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
            resolve_dependency("messaging","file://../../../../instances/kafka/v4","kafka",CHART_PATHS,CHARTS)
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
                resolve_dependency("messaging","file://../../../instances/kafka/v4","kafka",paths,copy)
    def test_applications_has_no_subchart_dependency(self):
        self.assertEqual(read(CHART_PATHS["applications"]/"Chart.yaml").get("dependencies",[]),[])
        self.assertFalse((CHART_PATHS["applications"]/"Chart.lock").exists())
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
