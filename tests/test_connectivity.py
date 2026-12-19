"""Repeatable Helm render checks for the isolated public tunnel adapter.

These tests render locally; they do not assert live network-policy enforcement.
Run with HELM=/path/to/helm python3 -m unittest discover -s tests -p test_connectivity.py.
"""
from copy import deepcopy
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM") or shutil.which("helm")
sys.path.insert(0,str(ROOT/"scripts"))
from chart_paths import resolve_chart
BASE = {
    "enabled": True,
    "global": {"platform": {"network": {"gateways": {"public": {
        "driver": "envoyGateway", "serviceType": "ClusterIP",
        "serviceName": "public-gateway", "namespace": "networking",
    }}}}},
    "tunnel": {
        "id": "11111111-2222-4333-8444-555555555555",
        "existingSecret": "tunnel-credentials",
    },
    "origin": {"serverName": "edge.example.invalid"},
    "hostnames": ["app.example.invalid"],
}


@unittest.skipUnless(HELM, "Helm is required; no live-cluster test is implied")
class ConnectivityRenderTests(unittest.TestCase):
    def render(self, values, minor=36, success=True):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as f:
            yaml.safe_dump(values, f)
            f.flush()
            result = subprocess.run(
                [HELM, "template", "connectivity", str(resolve_chart("cloudflared")),
                 "-n", "connectivity", "-f", f.name, "--kube-version", f"1.{minor}.0"],
                text=True, capture_output=True, check=False,
            )
        if not success:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return [doc for doc in yaml.safe_load_all(result.stdout) if doc]

    def test_security_and_origin_on_three_kubernetes_minors(self):
        for minor in (34, 35, 36):
            with self.subTest(minor=minor):
                docs = self.render(BASE, minor)
                pod = next(d for d in docs if d["kind"] == "Deployment")["spec"]["template"]["spec"]
                container = pod["containers"][0]
                self.assertIs(pod["automountServiceAccountToken"], False)
                self.assertIs(pod["securityContext"]["runAsNonRoot"], True)
                self.assertIs(container["securityContext"]["readOnlyRootFilesystem"], True)
                self.assertIs(container["securityContext"]["allowPrivilegeEscalation"], False)
                self.assertEqual(container["securityContext"]["capabilities"]["drop"], ["ALL"])
                self.assertNotIn("hostNetwork", pod)
                self.assertFalse(any(d["kind"] == "Secret" for d in docs))
                cm = next(d for d in docs if d["kind"] == "ConfigMap")
                conf = yaml.safe_load(cm["data"]["config.yaml"])
                self.assertEqual(conf["ingress"][-1], {"service": "http_status:404"})
                self.assertIs(conf["ingress"][0]["originRequest"]["noTLSVerify"], False)
                cnp = next(d for d in docs if d["kind"] == "CiliumNetworkPolicy")
                origin = cnp["spec"]["egress"][-1]
                self.assertEqual(origin["toPorts"][0]["ports"], [{"port": "10443", "protocol": "TCP"}])
                self.assertEqual(origin["toServices"][0]["k8sService"]["serviceName"], "public-gateway")

    def test_remote_mode_uses_mounted_token(self):
        values = deepcopy(BASE)
        values.update(mode="remote", hostnames=[])
        values["tunnel"].pop("id")
        docs = self.render(values)
        self.assertFalse(any(d["kind"] == "ConfigMap" for d in docs))
        pod = next(d for d in docs if d["kind"] == "Deployment")["spec"]["template"]["spec"]
        self.assertIn("--token-file", pod["containers"][0]["args"])
        credentials = next(v for v in pod["volumes"] if v["name"] == "credentials")
        self.assertEqual(credentials["secret"]["items"], [{"key": "token", "path": "token"}])

    def test_one_replica_has_no_disruption_budget(self):
        values = deepcopy(BASE)
        values["replicas"] = 1
        self.assertFalse(any(d["kind"] == "PodDisruptionBudget" for d in self.render(values)))

    def test_shared_public_routes_only(self):
        values = deepcopy(BASE)
        values["hostnames"] = []
        values["global"] = {"platform": {"network": {
            "clusterDomain": "cluster.example.invalid",
            "gateways": {"public": {"driver": "envoyGateway", "serviceType": "ClusterIP", "serviceName": "public-ingress", "namespace": "edge"}},
            "routes": {
                "app": {"enabled": True, "namespace": "apps", "service": {"name": "app", "port": 80}, "exposure": "public", "auth": "oidc", "hostname": "public.example.invalid"},
                "admin": {"enabled": True, "namespace": "admin", "service": {"name": "admin", "port": 80}, "exposure": "private", "auth": "oidc", "hostname": "admin.example.invalid"},
            },
        }}}
        docs = self.render(values)
        config = yaml.safe_load(next(d for d in docs if d["kind"] == "ConfigMap")["data"]["config.yaml"])
        self.assertEqual([r.get("hostname") for r in config["ingress"]], ["public.example.invalid", None])
        self.assertEqual(config["ingress"][0]["service"], "https://public-ingress.edge.svc.cluster.example.invalid:443")
        for route in values["global"]["platform"]["network"]["routes"].values():
            route.pop("enabled", None)
        implicit = self.render(values)
        implicit_config = yaml.safe_load(next(d for d in implicit if d["kind"] == "ConfigMap")["data"]["config.yaml"])
        self.assertEqual(implicit_config["ingress"], config["ingress"])


    def test_unsafe_configurations_are_rejected(self):
        changes = [
            ("missing Secret", lambda v: v["tunnel"].update(existingSecret="")),
            ("unapproved HTTP", lambda v: v["origin"].update(scheme="http")),
            ("missing TLS name", lambda v: v["origin"].update(serverName="")),
            ("private origin", lambda v: v["origin"].update(serviceName="cilium-gateway-private")),
            ("empty hosts", lambda v: v.update(hostnames=[])),
            ("public LoadBalancer", lambda v: v["global"]["platform"]["network"]["gateways"]["public"].update(serviceType="LoadBalancer")),
            ("wildcard hosts", lambda v: v.update(hostnames=["*.example.invalid"])),
        ]
        for name, mutate in changes:
            with self.subTest(name=name):
                values = deepcopy(BASE)
                mutate(values)
                self.render(values, success=False)

    def test_private_route_cannot_be_copied_into_public_tunnel(self):
        values = deepcopy(BASE)
        values["global"]["platform"]["network"]["routes"] = {
            "secret": {"enabled": True, "namespace": "secret", "service": {"name": "app", "port": 80}, "exposure": "private", "auth": "oidc", "hostname": "app.example.invalid"},
        }
        self.assertIn("private route", self.render(values, success=False))

    def test_shared_cilium_ingress_identity_is_rejected(self):
        values = deepcopy(BASE)
        values["global"] = {"platform": {"network": {"gateways": {"public": {"driver": "cilium"}}}}}
        self.assertIn("ingress identity", self.render(values, success=False))

    def test_explicit_http_origin_uses_independent_backend_port(self):
        values = deepcopy(BASE)
        values["origin"].update(scheme="http", allowPlaintext=True, port=80)
        values["networkPolicy"] = {"originTargetPort": 10080}
        docs = self.render(values)
        cnp = next(d for d in docs if d["kind"] == "CiliumNetworkPolicy")
        self.assertEqual(cnp["spec"]["egress"][-1]["toPorts"][0]["ports"][0]["port"], "10080")

    def test_common_single_node_and_scheduling_defaults_propagate(self):
        values = deepcopy(BASE)
        common = values["global"]["platform"]
        common["availability"] = {"replicas": 1, "mode": "singleNode", "pdb": {"enabled": False}}
        common["scheduling"] = {
            "nodeSelector": {
                "platform.example.org/node-pool": "services",
                "platform.example.org/runtime": "gvisor",
            },
            "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "services", "effect": "NoSchedule"}],
            "priorityClassName": "platform-services",
            "runtimeClassName": "runsc",
            "topologyKey": "topology.kubernetes.io/zone",
            "whenUnsatisfiable": "DoNotSchedule",
        }
        common["registry"] = {"imagePullSecrets": [{"name": "registry-auth"}]}
        common["security"] = {"userNamespaces": {"enabled": True}}
        docs = self.render(values)
        deployment = next(d for d in docs if d["kind"] == "Deployment")
        pod = deployment["spec"]["template"]["spec"]
        self.assertEqual(deployment["spec"]["replicas"], 1)
        self.assertFalse(any(d["kind"] == "PodDisruptionBudget" for d in docs))
        self.assertEqual(pod["nodeSelector"]["platform.example.org/node-pool"], "services")
        self.assertEqual(pod["nodeSelector"]["platform.example.org/runtime"], "gvisor")
        self.assertEqual(pod["tolerations"], common["scheduling"]["tolerations"])
        self.assertEqual(pod["imagePullSecrets"], [{"name": "registry-auth"}])
        self.assertEqual(pod["runtimeClassName"], "runsc")
        self.assertEqual(pod["priorityClassName"], "platform-services")
        self.assertIs(pod["hostUsers"], False)
        self.assertEqual(pod["topologySpreadConstraints"][0]["topologyKey"], "topology.kubernetes.io/zone")
        common["availability"]["replicas"] = 3
        self.assertFalse(any(d["kind"] == "PodDisruptionBudget" for d in self.render(values)))

    def test_explicit_zero_empty_lists_and_false_override_common_defaults(self):
        values = deepcopy(BASE)
        common = values["global"]["platform"]
        common["availability"] = {"replicas": 3, "pdb": {"enabled": True}}
        common["registry"] = {"imagePullSecrets": [{"name": "registry-auth"}]}
        common["scheduling"] = {
            "nodeSelector": {"pool": "shared"},
            "tolerations": [{"key": "dedicated", "operator": "Exists", "effect": "NoSchedule"}],
            "priorityClassName": "platform-services", "runtimeClassName": "runsc",
        }
        common["security"] = {"userNamespaces": {"enabled": True}}
        values.update(replicas=0, nodeSelector={}, tolerations=[], imagePullSecrets=[],
                      priorityClassName="", runtimeClassName="", userNamespaces=False,
                      availability={"pdb": False, "topologySpread": False})
        docs = self.render(values)
        deployment = next(d for d in docs if d["kind"] == "Deployment")
        pod = deployment["spec"]["template"]["spec"]
        self.assertEqual(deployment["spec"]["replicas"], 0)
        self.assertFalse(any(d["kind"] == "PodDisruptionBudget" for d in docs))
        for key in ("nodeSelector", "tolerations", "imagePullSecrets", "priorityClassName", "runtimeClassName", "hostUsers", "topologySpreadConstraints"):
            self.assertNotIn(key, pod)
        values["replicas"] = 3
        self.assertFalse(any(d["kind"] == "PodDisruptionBudget" for d in self.render(values)))


if __name__ == "__main__":
    unittest.main()
