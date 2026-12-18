import json
import unittest

import preflight
from test_preflight import inventory
from playbooks.filter_plugins.flannel import flannel_objects


class Ubuntu(unittest.TestCase):
    def test_ubuntu_inventory(self):
        for profile in ("ubuntu2404", "ubuntu2604"):
            with self.subTest(profile=profile):
                self.check_profile(profile)

    def check_profile(self, profile):
        inv = inventory()
        for host in inv["_meta"]["hostvars"].values():
            host["lab_profile"] = profile
        def probe(cmd, script):
            self.assertIn(profile, cmd[-1])
            return 0, "DONE\n", ""
        self.assertEqual(preflight.audit(inv, probe), [])

    def test_flannel(self):
        config = {"kind": "ConfigMap", "metadata": {"name": "kube-flannel-cfg"},
                  "data": {"net-conf.json": '{"Network":"old","Backend":{"Type":"vxlan"}}'}}
        container = {"name": "kube-flannel", "args": ["--kube-subnet-mgr"]}
        daemon = {"kind": "DaemonSet", "metadata": {"name": "kube-flannel-ds"},
                  "spec": {"template": {"spec": {"containers": [container]}}}}
        result = flannel_objects([None, config, daemon], "10.245.0.0/16")
        self.assertEqual(result["items"], [config, daemon])
        self.assertEqual(json.loads(config["data"]["net-conf.json"]),
                         {"Network": "10.245.0.0/16", "Backend": {"Type": "vxlan"}})
        self.assertEqual(container["args"], ["--kube-subnet-mgr", "--iface=$(KLJ_NODE_IP)"])
        self.assertEqual(container["env"][0]["valueFrom"]["fieldRef"]["fieldPath"], "status.hostIP")
        with self.assertRaises(ValueError):
            flannel_objects([config, daemon], "10.245.0.0/16")

    def test_unknown_manifest_fails_closed(self):
        with self.assertRaises(ValueError):
            flannel_objects([], "10.244.0.0/16")


class RuntimeCheck(unittest.TestCase):
    def test_cri_tools_and_missing_commands(self):
        import subprocess
        import tempfile
        from pathlib import Path
        import yaml

        tasks = Path(__file__).parent / "playbooks" / "tasks"
        install = yaml.safe_load((tasks / "ubuntu-install-kubernetes.yml").read_text())
        packages = [name for task in install if "ansible.builtin.apt" in task
                    for name in task["ansible.builtin.apt"]["name"]]
        self.assertIn("cri-tools", packages)
        checks = yaml.safe_load((tasks / "check-cri.yml").read_text())
        with tempfile.TemporaryDirectory() as path:
            def verify():
                return subprocess.run(["/bin/sh", "-c", checks[0]["ansible.builtin.shell"]],
                                      env={"PATH": path}, capture_output=True, text=True)
            for name in ("kubeadm", "kubelet", "kubectl", "containerd"):
                (Path(path) / name).symlink_to("/bin/true")
            missing = verify()
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("PATH: crictl", missing.stderr)
            (Path(path) / "crictl").symlink_to("/bin/true")
            self.assertEqual(verify().returncode, 0)


class InventoryVersions(unittest.TestCase):
    def test_runner_compatibility(self):
        settings = dict(runner_ansible_core=["2.21"], runner_python=["3.14"])
        output = "ansible [core 2.21.1]\n  python version = 3.14.0"
        self.assertEqual(preflight.runner_versions(settings, output), [])
        self.assertEqual(len(preflight.runner_versions(settings, output.replace("2.21", "2.19"))), 1)

    def test_extra_worker_and_version_guard(self):
        inv = inventory()
        hosts = inv["_meta"]["hostvars"]
        hosts["node-c"] = dict(hosts["node-b"], ansible_host="192.168.100.40")
        inv["workers"]["hosts"].append("node-c")
        def probe(*args):
            return 0, "DONE\n", ""
        self.assertEqual(preflight.audit(inv, probe), [])
        hosts["node-c"]["flannel_release"] = "../bad"
        self.assertIn("invalid flannel_release", str(preflight.audit(inv, probe)))
