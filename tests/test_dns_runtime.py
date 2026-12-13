"""Execute rendered CoreDNS rewrites against a real local CoreDNS process.

Uses TEST-NET mock gateway addresses, never a Kubernetes cluster or public DNS.
Requires Helm dependencies already built and COREDNS pointing to a trusted binary.
"""
from pathlib import Path
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM") or shutil.which("helm")
COREDNS = os.environ.get("COREDNS") or shutil.which("coredns")
import sys
sys.path.insert(0,str(ROOT/"scripts"))
from chart_paths import resolve_chart


def read_name(packet, offset):
    labels = []
    end = None
    for _ in range(128):
        size = packet[offset]
        if size == 0:
            return ".".join(labels) + ".", end or offset + 1
        if size & 0xC0 == 0xC0:
            end = end or offset + 2
            offset = ((size & 0x3F) << 8) | packet[offset + 1]
        else:
            labels.append(packet[offset + 1:offset + 1 + size].decode("ascii"))
            offset += 1 + size
    raise ValueError("DNS compression loop")


def query_a(port, hostname):
    qid = 0xCA7A
    name = b"".join(bytes([len(label)]) + label.encode("ascii") for label in hostname.rstrip(".").split(".")) + b"\0"
    packet = struct.pack("!6H", qid, 0x0100, 1, 0, 0, 0) + name + struct.pack("!2H", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(0.5)
        client.sendto(packet, ("127.0.0.1", port))
        reply, _ = client.recvfrom(4096)
    ident, flags, questions, answers, _, _ = struct.unpack("!6H", reply[:12])
    if ident != qid:
        raise ValueError("Unexpected DNS response ID")
    pos = 12
    for _ in range(questions):
        _, pos = read_name(reply, pos)
        pos += 4
    records = []
    for _ in range(answers):
        owner, pos = read_name(reply, pos)
        typ, cls, ttl, length = struct.unpack("!2HIH", reply[pos:pos + 10])
        pos += 10
        if typ == 1 and cls == 1 and length == 4:
            records.append((owner, socket.inet_ntoa(reply[pos:pos + length]), ttl))
        pos += length
    return flags & 0xF, records


@unittest.skipUnless(HELM and COREDNS, "Set HELM and COREDNS to execute DNS runtime verification")
class DNSRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="platform-dns-test-")
        directory = Path(cls.temp.name)
        values = {
            "routing": {"enabled": True, "publicEnabled": True},
            "global": {"platform": {
                "dns": {"internal": {"enabled": True, "zone": "platform.test", "ttl": 30}},
                "network": {"routes": {
                    "internal-app": {"enabled": True, "hostname": "admin.platform.test", "namespace": "admin", "exposure": "private", "auth": "oidc", "oidcConfigured": True, "service": {"name": "app", "port": 80}},
                    "external-app": {"enabled": True, "hostname": "app.platform.test", "namespace": "apps", "exposure": "public", "auth": "oidc", "oidcConfigured": True, "service": {"name": "app", "port": 80}},
                }},
            }},
        }
        vf = directory / "values.yaml"
        vf.write_text(yaml.safe_dump(values))
        rendered = subprocess.run([HELM, "template", "dns-test", str(resolve_chart("networking")), "-f", str(vf), "--kube-version", "1.36.0"], capture_output=True, text=True, check=True)
        docs = [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]
        cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "platform-dns-routes")
        cls.snippet = cm["data"]["platform.override"]
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            cls.port = reserve.getsockname()[1]
        corefile = ".:%d {\n%s\n    hosts {\n        192.0.2.10 cilium-gateway-private.networking.svc.cluster.local\n        192.0.2.20 cilium-gateway-public.networking.svc.cluster.local\n        ttl 600\n    }\n}\n" % (cls.port, cls.snippet)
        config = directory / "Corefile"
        config.write_text(corefile)
        cls.log_path = directory / "coredns.log"
        cls.log = cls.log_path.open("w+")
        cls.server = subprocess.Popen([COREDNS, "-conf", str(config)], stdout=cls.log, stderr=subprocess.STDOUT)
        try:
            for _ in range(30):
                if cls.server.poll() is not None:
                    raise AssertionError("CoreDNS refused rendered configuration: " + cls.log_path.read_text())
                try:
                    query_a(cls.port, "admin.platform.test")
                    break
                except (OSError, ValueError):
                    time.sleep(0.05)
            else:
                raise AssertionError("CoreDNS did not become ready: " + cls.log_path.read_text())
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "server", None) and cls.server.poll() is None:
            cls.server.terminate()
            cls.server.wait(timeout=5)
        if getattr(cls, "log", None):
            cls.log.close()
        if getattr(cls, "temp", None):
            cls.temp.cleanup()

    def test_private_route_resolves_to_private_gateway_and_preserves_name(self):
        rcode, records = query_a(self.port, "admin.platform.test")
        self.assertEqual(rcode, 0)
        self.assertEqual(records, [("admin.platform.test.", "192.0.2.10", 30)])

    def test_public_route_resolves_to_public_gateway_without_public_dns(self):
        rcode, records = query_a(self.port, "app.platform.test")
        self.assertEqual(rcode, 0)
        self.assertEqual(records, [("app.platform.test.", "192.0.2.20", 30)])


if __name__ == "__main__":
    unittest.main()
