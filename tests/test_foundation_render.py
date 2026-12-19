"""Security-relevant render and propagation checks; no cluster execution."""
import copy
import importlib.util
import json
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

RENDER_SCRIPT_SPEC = importlib.util.spec_from_file_location("render_corpus", ROOT / "tests" / "render.py")
RENDER_SCRIPT = importlib.util.module_from_spec(RENDER_SCRIPT_SPEC)
RENDER_SCRIPT_SPEC.loader.exec_module(RENDER_SCRIPT)

def merge(base, update):
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base

def bundle_values(*extra):
    value = {"global": copy.deepcopy(yaml.safe_load(
        (ROOT / "charts/generators/gitops-repo/v0/values.yaml").read_text())["global"])}
    for file in ("tests/fixtures/bundles/minimal.yaml",
                 "tests/fixtures/bundles/minimal-single-node.yaml", "tests/fixtures/minimal-consumer.values.yaml", *extra):
        merge(value, yaml.safe_load((ROOT / file).read_text()))
    return value

@unittest.skipUnless(HELM, "Helm is required")
class FoundationRender(unittest.TestCase):
    def render(self, chart, value, minor="1.36.0", fails=False, api_versions=()):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as values:
            yaml.safe_dump(value, values); values.flush()
            result = subprocess.run([HELM, "template", "foundation", str(resolve_chart(chart)),
                                     "-f", values.name, "--kube-version", minor,
                                     *[arg for api_version in api_versions for arg in ("--api-versions", api_version)]],
                                    text=True, capture_output=True)
        if fails:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return [d for d in yaml.safe_load_all(result.stdout) if d]

    def networking(self, source=None):
        source = source or bundle_values()
        return {"global": source["global"], **source["networking"]}

    def test_render_corpus_prunes_stale_yaml_without_touching_other_outputs(self):
        self.assertEqual(
            RENDER_SCRIPT.bundle_release_name("bundle-minimal-public-cloudflare", "networking"),
            "bundle-networking",
        )
        with tempfile.TemporaryDirectory() as temporary:
            output_root = Path(temporary)
            target = output_root / "1.36"
            target.mkdir()
            stale = target / "empty-application.yaml"
            retained = target / "diagnostic.txt"
            stale.write_text("stale render output\n")
            retained.write_text("unmanaged output\n")

            RENDER_SCRIPT.clear_minor_output("1.36", output_root)

            self.assertFalse(stale.exists())
            self.assertTrue(retained.exists())
            with self.assertRaises(ValueError):
                RENDER_SCRIPT.clear_minor_output("../outside", output_root)

    def test_cert_manager_subchart_uses_dns_compatible_names(self):
        docs = self.render("security", {"features": {"certManager": {"enabled": True}}})
        names = [doc["metadata"]["name"] for doc in docs if doc.get("metadata", {}).get("name")]
        self.assertTrue(names, "cert-manager subchart should render resources when enabled")
        self.assertTrue(all(name == name.lower() for name in names), names)
        for doc in docs:
            for subject in doc.get("subjects", []):
                if subject.get("kind") == "ServiceAccount":
                    self.assertEqual(subject["name"], subject["name"].lower())
            if doc.get("kind") in {"Deployment", "DaemonSet", "StatefulSet", "Job"}:
                pod_spec = doc["spec"]["template"]["spec"]
                service_account = pod_spec.get("serviceAccountName")
                if service_account:
                    self.assertEqual(service_account, service_account.lower())

    def test_envoy_gateway_subchart_uses_dns_compatible_names(self):
        docs = self.render("networking", {"features": {"envoyGateway": {"enabled": True}}})
        names = [doc["metadata"]["name"] for doc in docs if doc.get("metadata", {}).get("name")]
        self.assertTrue(names, "Envoy Gateway subchart should render resources when enabled")
        self.assertTrue(all(name == name.lower() for name in names), names)
        for doc in docs:
            for subject in doc.get("subjects", []):
                if subject.get("kind") == "ServiceAccount":
                    self.assertEqual(subject["name"], subject["name"].lower())
            if doc.get("kind") in {"Deployment", "DaemonSet", "StatefulSet", "Job"}:
                pod_spec = doc["spec"]["template"]["spec"]
                service_account = pod_spec.get("serviceAccountName")
                if service_account:
                    self.assertEqual(service_account, service_account.lower())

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
        # Offline render only. The canonical common baseline still carries
        # public.enabled=true as data, but the standalone chart default
        # routing.publicEnabled=false must keep routing private-only until
        # a consumer opts in explicitly at the networking chart scope.
        chart_values = yaml.safe_load(
            (resolve_chart("networking") / "values.yaml").read_text())
        self.assertFalse(chart_values["routing"]["publicEnabled"])
        common = yaml.safe_load((ROOT / "charts/generators/gitops-repo/v0/values.yaml").read_text())["global"]
        self.assertTrue(common["platform"]["network"]["gateways"]["public"]["enabled"])
        value = {"global": copy.deepcopy(common), "routing": {"enabled": True}}
        docs = self.render("networking", value)
        gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
        self.assertEqual(set(gateways), {"private"})
        self.assertNotIn("platform-public", {d["metadata"]["name"] for d in docs})
        self.assertNotIn("cilium-gateway-public", str(docs))

        private_overlay = yaml.safe_load(
            (ROOT / "charts/capabilities/networking/v0/examples/private-only.yaml").read_text())
        private_docs = self.render("networking", private_overlay)
        private_gateways = {d["metadata"]["name"] for d in private_docs if d["kind"] == "Gateway"}
        self.assertEqual(private_gateways, {"private"})
        self.assertFalse(private_overlay["global"]["platform"]["network"]["gateways"]["public"]["enabled"])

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
        value["global"]["platform"]["network"]["gateways"]["public"]["sourceRanges"] = ["192.0.2.0/24"]
        docs = self.render("networking", value)
        gateways = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Gateway"}
        self.assertEqual(set(gateways), {"private", "public"})
        self.assertEqual(gateways["public"]["spec"]["gatewayClassName"], "platform-public")
        routes = [d for d in docs if d["kind"] == "HTTPRoute"]
        self.assertEqual({d["metadata"]["name"] for d in routes}, {"external-app"})
        self.assertEqual(routes[0]["spec"]["parentRefs"][0]["name"], "public")
        value["global"]["platform"]["network"]["gateways"]["public"]["sourceRanges"] = []
        self.assertIn("requires explicit sourceRanges", self.render("networking", value, fails=True))

    def test_identity_routes_are_private_by_default_and_public_is_explicit(self):
        common = yaml.safe_load((ROOT / "charts/generators/gitops-repo/v0/values.yaml").read_text())
        global_values = copy.deepcopy(common["global"])
        global_values["platform"]["identity"].update({
            "enabled": True,
            "baseURL": "https://auth.apps.example.invalid",
            "argocd": {**global_values["platform"]["identity"]["argocd"],
                       "url": "https://argo.apps.example.invalid"},
        })
        global_values["platform"]["network"]["gateways"]["private"]["enabled"] = True
        global_values["platform"]["network"]["gateways"]["public"]["enabled"] = False
        value = {"enabled": True, "global": global_values, "routing": {"enabled": True}}
        private_docs = self.render("networking", value)
        private_routes = {d["metadata"]["name"]: d for d in private_docs if d["kind"] == "HTTPRoute"}
        self.assertEqual(set(private_routes), {"authentik", "argocd"})
        for route in private_routes.values():
            self.assertEqual(route["metadata"]["labels"]["platform.example.org/exposure"], "private")
            self.assertEqual(route["spec"]["parentRefs"][0]["name"], "private")

        public = copy.deepcopy(value)
        public["routing"]["publicEnabled"] = True
        public["routing"]["identityRoutes"] = {"authentik": "public"}
        public["global"]["platform"]["network"]["gateways"]["public"].update({
            "enabled": True,
            "sourceRanges": ["192.0.2.0/24"],
        })
        public_docs = self.render("networking", public)
        public_routes = {d["metadata"]["name"]: d for d in public_docs if d["kind"] == "HTTPRoute"}
        self.assertEqual(public_routes["authentik"]["metadata"]["labels"]["platform.example.org/exposure"], "public")
        self.assertEqual(public_routes["authentik"]["spec"]["parentRefs"][0]["name"], "public")
        self.assertEqual(public_routes["argocd"]["metadata"]["labels"]["platform.example.org/exposure"], "private")
        self.assertEqual(public_routes["argocd"]["spec"]["parentRefs"][0]["name"], "private")
        public_class_config = next(d for d in public_docs
                                   if d["kind"] == "CiliumGatewayClassConfig"
                                   and d["metadata"]["name"] == "platform-public")
        self.assertEqual(public_class_config["spec"]["service"]["loadBalancerSourceRanges"],
                         ["192.0.2.0/24"])

        disabled = copy.deepcopy(public)
        disabled["routing"]["publicEnabled"] = False
        self.assertIn("routing.publicEnabled", self.render("networking", disabled, fails=True))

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


    def test_user_namespace_baseline_fails_closed_and_applies_host_users_false(self):
        value = yaml.safe_load(
            (ROOT / "charts/capabilities/security/v0/examples/secure-workloads.yaml").read_text())
        api_versions = (
            "admissionregistration.k8s.io/v1/MutatingAdmissionPolicy",
            "admissionregistration.k8s.io/v1/MutatingAdmissionPolicyBinding",
            "node.k8s.io/v1/RuntimeClass",
        )
        docs = self.render("security", value, "1.36.0", api_versions=api_versions)
        pod_policy = next(d for d in docs
                          if d["kind"] == "ValidatingAdmissionPolicy"
                          and d["metadata"]["name"].endswith("-pods"))
        self.assertEqual(pod_policy["spec"]["failurePolicy"], "Fail")
        self.assertTrue(any("object.spec.hostUsers == false" in validation["expression"]
                            for validation in pod_policy["spec"]["validations"]))
        mutation = next(d for d in docs if d["kind"] == "MutatingAdmissionPolicy")
        self.assertEqual(mutation["spec"]["failurePolicy"], "Fail")
        self.assertEqual(mutation["spec"]["reinvocationPolicy"], "IfNeeded")
        self.assertNotIn("namespaceSelector", mutation["spec"]["matchConstraints"])
        json_patch = mutation["spec"]["mutations"][0]["jsonPatch"]["expression"]
        self.assertIn('op: "add"', json_patch)
        self.assertIn("/spec/hostUsers", json_patch)
        self.assertIn("value: false", json_patch)
        self.assertNotIn("has(object.spec.hostUsers)", json_patch)
        host_policy = next(d for d in docs
                           if d["kind"] == "ValidatingAdmissionPolicy"
                           and d["metadata"]["name"].endswith("-hostusers"))
        self.assertEqual(host_policy["spec"]["failurePolicy"], "Fail")
        self.assertNotIn("namespaceSelector", host_policy["spec"]["matchConstraints"])
        self.assertTrue(any("object.spec.hostUsers == false" in validation["expression"]
                            for validation in host_policy["spec"]["validations"]))
        route_policy = next(d for d in docs
                            if d["kind"] == "ValidatingAdmissionPolicy"
                            and d["metadata"]["name"].endswith("-routes"))
        self.assertEqual(
            route_policy["spec"]["matchConstraints"]["namespaceSelector"]["matchExpressions"][0]["values"],
            ["workload", "infrastructure"],
        )
        host_binding = next(d for d in docs
                            if d["kind"] == "ValidatingAdmissionPolicyBinding"
                            and d["metadata"]["name"].endswith("-hostusers"))
        self.assertEqual(host_binding["spec"]["validationActions"], ["Deny"])

        runtime_class = next(d for d in docs if d["kind"] == "RuntimeClass")
        self.assertEqual(runtime_class["metadata"]["name"], "runsc")
        self.assertEqual(runtime_class["handler"], "runsc")
        self.assertEqual(runtime_class["scheduling"]["nodeSelector"],
                         {"platform.example.org/runtime": "gvisor"})
        sandbox_policy = next(d for d in docs
                              if d["kind"] == "ValidatingAdmissionPolicy"
                              and d["metadata"]["name"].endswith("-sandbox-runtime"))
        self.assertEqual(
            sandbox_policy["spec"]["matchConstraints"]["namespaceSelector"]["matchLabels"],
            {"platform.example.org/sandbox-runtime": "gvisor"},
        )
        self.assertTrue(any('object.spec.runtimeClassName == "runsc"' in validation["expression"]
                            for validation in sandbox_policy["spec"]["validations"]))

        self.assertIn("requires Kubernetes >=1.36.0",
                      self.render("security", value, "1.35.0", fails=True))
        self.assertIn("requires served admissionregistration.k8s.io/v1 MutatingAdmissionPolicy",
                      self.render("security", value, "1.36.0", fails=True))
        missing_class_api = tuple(api for api in api_versions if api != "node.k8s.io/v1/RuntimeClass")
        self.assertIn("requires the served node.k8s.io/v1 RuntimeClass API",
                      self.render("security", value, "1.36.0", fails=True,
                                  api_versions=missing_class_api))
        attempted_exclusion = copy.deepcopy(value)
        attempted_exclusion["hostUsersDefaulting"]["excludedNamespaces"] = ["kube-system"]
        self.assertIn("excludedNamespaces",
                      self.render("security", attempted_exclusion, "1.36.0", fails=True,
                                  api_versions=api_versions))

        # A workload namespace opted into user namespaces cannot be exempted by
        # a per-tenant false override while the global baseline is active.
        tenants = yaml.safe_load(
            (ROOT / "charts/capabilities/tenants/v0/examples/secure-workloads.yaml").read_text())
        tenant_docs = self.render("tenants", tenants, "1.36.0")
        namespace = next(d for d in tenant_docs
                         if d["kind"] == "Namespace" and d["metadata"]["name"] == "example-workloads")
        prefix = tenants["global"]["platform"].get("labels", {}).get("prefix", "platform.example.org")
        self.assertEqual(namespace["metadata"]["labels"][f"{prefix}/user-namespaces"], "required")
        self.assertEqual(namespace["metadata"]["labels"][f"{prefix}/gateway-public"], "false")
        sandbox_namespace = next(d for d in tenant_docs
                                 if d["kind"] == "Namespace" and d["metadata"]["name"] == "example-sandbox")
        self.assertEqual(sandbox_namespace["metadata"]["labels"][f"{prefix}/sandbox-runtime"], "gvisor")
        self.assertIn("requires Kubernetes >=1.36.0",
                      self.render("tenants", tenants, "1.35.0", fails=True))
        tenants["foundation"]["tenants"]["example-workloads"]["userNamespaces"] = False
        self.assertIn("cannot disable user namespaces",
                      self.render("tenants", tenants, "1.36.0", fails=True))
        tenant_label_bypass = yaml.safe_load(
            (ROOT / "charts/capabilities/tenants/v0/examples/secure-workloads.yaml").read_text())
        tenant_label_bypass["foundation"]["tenants"]["example-workloads"]["labels"] = {
            f"{prefix}/sandbox-runtime": "gvisor",
        }
        self.assertIn("must use sandboxed:true instead of setting reserved label",
                      self.render("tenants", tenant_label_bypass, "1.36.0", fails=True))

    def test_applications_add_required_userns_and_gvisor_scheduling(self):
        value = yaml.safe_load(
            (ROOT / "charts/capabilities/applications/v0/examples/gvisor-sandbox.yaml").read_text())
        job_pod = value["jobs"]["sandbox-smoke"]["spec"]["template"]["spec"]
        value["cronJobs"] = {
            "sandbox-cron": {
                "namespace": "example-sandbox",
                "spec": {
                    "schedule": "0 * * * *",
                    "jobTemplate": {"spec": {"template": {"spec": copy.deepcopy(job_pod)}}},
                },
            },
        }
        value["statefulsets"] = {
            "sandbox-statefulset": {
                "namespace": "example-sandbox",
                "spec": {
                    "serviceName": "sandbox-statefulset",
                    "replicas": 1,
                    "selector": {"matchLabels": {"app": "sandbox-statefulset"}},
                    "template": {
                        "metadata": {"labels": {"app": "sandbox-statefulset"}},
                        "spec": copy.deepcopy(job_pod),
                    },
                },
            },
        }
        docs = self.render("applications", value, "1.36.0")
        for doc in docs:
            if doc["kind"] == "Job":
                pod = doc["spec"]["template"]["spec"]
            elif doc["kind"] == "CronJob":
                pod = doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]
            elif doc["kind"] == "StatefulSet":
                pod = doc["spec"]["template"]["spec"]
            else:
                continue
            with self.subTest(kind=doc["kind"]):
                self.assertIs(pod["hostUsers"], False)
                self.assertEqual(pod["runtimeClassName"], "runsc")
                self.assertEqual(pod["nodeSelector"], {
                    "kubernetes.io/os": "linux",
                    "platform.example.org/runtime": "gvisor",
                })

        # Default behavior remains unchanged until user namespaces are opted in.
        legacy = copy.deepcopy(value)
        legacy["global"]["platform"]["security"]["userNamespaces"]["enabled"] = False
        legacy["global"]["platform"]["scheduling"]["runtimeClassName"] = ""
        legacy["global"]["platform"]["scheduling"]["nodeSelector"] = {}
        legacy_pod = next(d for d in self.render("applications", legacy, "1.35.0")
                          if d["kind"] == "Job")["spec"]["template"]["spec"]
        self.assertNotIn("hostUsers", legacy_pod)
        self.assertNotIn("runtimeClassName", legacy_pod)

        self.assertIn("requires Kubernetes >=1.36.0",
                      self.render("applications", value, "1.35.0", fails=True))
        conflict = copy.deepcopy(value)
        conflict["jobs"]["sandbox-smoke"]["spec"]["template"]["spec"]["hostUsers"] = True
        self.assertIn("requires PodSpec.hostUsers=false",
                      self.render("applications", conflict, "1.36.0", fails=True))
        no_nodes = copy.deepcopy(value)
        no_nodes["global"]["platform"]["scheduling"]["nodeSelector"] = {}
        self.assertIn("requires a non-empty nodeSelector",
                      self.render("applications", no_nodes, "1.36.0", fails=True))
        wrong_runtime_nodes = copy.deepcopy(value)
        wrong_runtime_nodes["global"]["platform"]["scheduling"]["nodeSelector"] = {
            "kubernetes.io/os": "linux",
        }
        self.assertIn("requires global.platform.scheduling.nodeSelector[platform.example.org/runtime]=gvisor",
                      self.render("applications", wrong_runtime_nodes, "1.36.0", fails=True))

    def test_cloudflared_user_namespace_opt_in_is_version_gated(self):
        value = {"enabled": True, "userNamespaces": True}
        self.assertIn("requires Kubernetes >=1.36.0",
                      self.render("cloudflared", value, "1.35.0", fails=True))
        runtime = {"enabled": True, "runtimeClassName": "runsc"}
        self.assertIn("requires nodeSelector platform.example.org/runtime=gvisor",
                      self.render("cloudflared", runtime, "1.36.0", fails=True))

    def test_pinned_runsc_provisioning_matches_runtimeclass(self):
        lock_path = ROOT / "provisioning/k0s/gvisor-runsc.lock.json"
        lock = json.loads(lock_path.read_text())
        self.assertEqual(lock["runtime"]["release"], "release-20261207.4")
        self.assertEqual(lock["runtime"]["asset"], "gvisor-x86_64.tar.bz2")
        self.assertEqual(lock["runtime"]["sha256"],
                         "f157f9b3e4d3697e66fa94fec803355471de95640a7588a4657b300a8bd89556")
        self.assertEqual(lock["runtime"]["sha256ManifestSha256"],
                         "22c9f11e571eaca5a87a0ccf7c24c526a4fd0352b9388630ff8f69a01f7d1c41")
        self.assertEqual(lock["hostTarget"]["release"], "24.04 LTS")
        self.assertEqual(lock["k0s"]["version"], "v1.36.6+k0s.0")

        containerd_dropin = (ROOT / "provisioning/k0s/runsc-containerd.toml").read_text()
        self.assertIn("version = 3", containerd_dropin)
        self.assertIn('[plugins."io.containerd.cri.v1.runtime".containerd.runtimes.runsc]',
                      containerd_dropin)
        self.assertIn('runtime_type = "io.containerd.runsc.v1"', containerd_dropin)
        provisioning_doc = (ROOT / "docs/gvisor-runsc-k0s.md").read_text()
        normalized_provisioning_doc = " ".join(provisioning_doc.split())
        self.assertIn(lock["runtime"]["url"], normalized_provisioning_doc)
        self.assertIn(lock["runtime"]["sha256"], normalized_provisioning_doc)
        self.assertIn("do not install gVisor on nodes", normalized_provisioning_doc)

        values = yaml.safe_load(
            (ROOT / "charts/capabilities/security/v0/examples/secure-workloads.yaml").read_text())
        api_versions = (
            "admissionregistration.k8s.io/v1/MutatingAdmissionPolicy",
            "admissionregistration.k8s.io/v1/MutatingAdmissionPolicyBinding",
            "node.k8s.io/v1/RuntimeClass",
        )
        docs = self.render("security", values, "1.36.0", api_versions=api_versions)
        runtime = next(d for d in docs if d["kind"] == "RuntimeClass")
        self.assertEqual(runtime["metadata"]["name"], lock["runtimeClass"]["name"])
        self.assertEqual(runtime["handler"], lock["runtimeClass"]["handler"])
        self.assertEqual(runtime["scheduling"]["nodeSelector"], lock["runtimeClass"]["nodeSelector"])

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
            "charts/generators/gitops-repo/v0/values.yaml",
            "tests/fixtures/bundles/minimal.yaml",
            "tests/fixtures/minimal-consumer.values.yaml",
        ):
            values = yaml.safe_load((ROOT / path).read_text())
            if path == "charts/generators/gitops-repo/v0/values.yaml":
                values = {"global": values["global"]}
            merge(source, values)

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
        self.assertEqual((chart["version"], chart["appVersion"]), ("18.0.2", "18.7"))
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
