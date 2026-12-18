import os
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import json

import preflight


def inventory():
    hosts = {}
    for i, name in enumerate(["leader", "node-a", "node-b"]):
        hosts[name] = dict(
            ansible_host=f"192.168.101.{100+i}", ansible_user="operator",
            ansible_become_method="sudo", ansible_python_interpreter="/usr/bin/python3",
            pod_cidr="10.244.0.0/16", service_cidr="10.96.0.0/12",
            lab_profile="ubuntu2604", min_cpus=2, min_memory_mib=1800, min_root_gib=20,
            kubernetes_minor="1.35", containerd_minor="2.2",
            flannel_release="latest", busybox_version="1.36.1")
    return {"_meta": {"hostvars": hosts}, "control_plane": {"hosts": ["leader"]},
            "workers": {"hosts": ["node-a", "node-b"]},
            "kubernetes": {"children": ["control_plane", "workers"]}}


class Checks(unittest.TestCase):
    def test_bootstrap_only_denied_and_recheck(self):
        def probe(cmd, script):
            if "operator@192.168.101.100" in cmd and not install.called:
                return 255, "", "Permission denied (publickey,password)."
            if "operator@192.168.101.101" in cmd:
                return 255, "", "Host key verification failed."
            return 0, "DONE\n", ""

        with patch.object(preflight, "install_runner_key") as install:
            rows = preflight.recover(inventory(), probe, credentials=("operator", "example"))
            install.assert_called_once()
            self.assertEqual(install.call_args.args[0], "leader")
            self.assertIn(("FIXED", "leader", "verified runner SSH key access"), rows)
            self.assertTrue(any(n == "node-a" and t == "FAIL" for t, n, _ in rows))

    def test_no_password_for_unmatched_login_or_disabled_repairs(self):
        def denied(cmd, script):
            return 255, "", "Permission denied (publickey,password)."

        with patch.object(preflight, "install_runner_key") as install:
            preflight.recover(inventory(), denied, credentials=("other", "example"))
            preflight.recover(inventory(), denied, allow=False, credentials=("operator", "example"))
            preflight.recover(inventory(), denied)
            install.assert_not_called()

    def test_clean_custom_names(self):
        calls = []

        def probe(cmd, script):
            calls.append(cmd)
            return 0, "INFO Ubuntu\nAUTO enable forwarding\nDONE\n", ""

        rows = preflight.audit(inventory(), probe)
        self.assertFalse([r for r in rows if r[0] == "FAIL"])
        self.assertEqual(len(calls), 3)
        self.assertIn("operator@192.168.101.100", calls[0])
        self.assertIn("-oStrictHostKeyChecking=yes", calls[0])

    @unittest.skipUnless(os.name == "posix", "requires POSIX sh")
    def test_network_overlaps(self):
        inv = inventory()
        for host in inv["_meta"]["hostvars"].values():
            host.update(pod_cidr="192.168.0.0/16", service_cidr="192.168.101.0/24")
        rows = preflight.audit(inv, lambda *args: (0, "DONE\n", ""))
        self.assertIn("node address overlaps", str(rows))
        self.assertIn("pod_cidr and service_cidr overlap", str(rows))

    def test_collect_all(self):
        inv = inventory()
        inv["_meta"]["hostvars"]["node-b"]["ansible_host"] = "192.168.101.100"
        results = iter([(0, "FAIL missing Python\nFAIL wrong CPU\nUUID abc\nDONE\n", ""),
                        (255, "", "unreachable"),
                        (0, "UUID ABC\nFAIL missing packages\nDONE\n", "")])
        rows = preflight.audit(inv, lambda *args: next(results))
        for problem in ("missing Python", "wrong CPU", "unreachable", "duplicate IP",
                        "duplicate product UUID", "missing packages"):
            self.assertIn(problem, str(rows))
        self.assertIn("SKIP", str(rows))

    def test_summary_and_exit_code(self):
        inv = inventory()
        inv["_meta"]["hostvars"]["leader"]["ansible_host"] = "127.0.0.1"
        with patch("preflight.shutil.which", return_value=None), patch(
                "preflight.execute", side_effect=[(0, json.dumps(inv), ""),
                                                (2, "", "syntax issue"), (0, "", ""), (0, "", ""), (1, "", "")]), patch(
                "preflight.audit", return_value=[("FAIL", "leader", "invalid IP")]), \
                tempfile.TemporaryDirectory() as folder:
            summary = Path(folder) / "summary"
            with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)):
                with patch("sys.stdout", new=io.StringIO()):
                    self.assertEqual(preflight.main(), 1)
            for problem in ("install ssh", "invalid IP", "syntax issue", "ping failed"):
                self.assertIn(problem, summary.read_text())

    def test_invalid_ip_does_not_prevent_other_probes(self):
        inv = inventory()
        inv["_meta"]["hostvars"]["leader"]["ansible_host"] = "127.0.0.1"
        calls = []
        def probe(cmd, script):
            calls.append(cmd)
            return 0, "DONE\n", ""
        self.assertIn("private IPv4", str(preflight.audit(inv, probe)))
        self.assertEqual(len(calls), 2)

    def test_repair_then_verify_all_nodes(self):
        calls = []
        def run(cmd, stdin=None, timeout=None):
            calls.append(cmd)
            if cmd[0] == "ansible-playbook":
                self.assertEqual(len(calls), 4)
                self.assertEqual(cmd[cmd.index("--limit") + 1], "leader,node-b")
                return 0, "", ""
            if "operator@192.168.101.101" in cmd:
                return 255, "", "unreachable"
            uid = "1" if "operator@192.168.101.100" in cmd else "2"
            issue = "AUTO install Python 3\n" if len(calls) < 4 or uid == "2" else ""
            return 0, f"UUID 12400000-1111-2222-3333-12345678901{uid}\n{issue}DONE\n", ""
        rows = preflight.recover(inventory(), run)
        self.assertEqual(len(calls), 7)
        self.assertIn(("FIXED", "leader", "install Python 3"), rows)
        self.assertIn(("FAIL", "node-b", "still unresolved after repair: install Python 3"), rows)
        self.assertIn("unreachable", str(rows))

    def test_duplicate_or_unsafe_guests_are_never_modified(self):
        def run(cmd, stdin=None, timeout=None):
            self.assertEqual(cmd[0], "ssh")
            if "operator@192.168.101.102" in cmd:
                return 0, "UUID 12400000-1111-2222-3333-123456789012\nUNSAFE\nFAIL wrong OS\nAUTO install curl\nDONE\n", ""
            return 0, "UUID 12400000-1111-2222-3333-123456789011\nAUTO install curl\nDONE\n", ""
        rows = preflight.recover(inventory(), run)
        self.assertIn("duplicate product UUID", str(rows))
        self.assertEqual(sum(tag == "SKIP" for tag, _, _ in rows), 3)

    def test_successful_repair_is_idempotent(self):
        fixes = []
        def run(cmd, stdin=None, timeout=None):
            if cmd[0] == "ansible-playbook":
                fixes.append(cmd)
                return 0, "", ""
            ip = cmd[-2].split(".")[-1]
            missing = "" if fixes else "AUTO disable swap\n"
            return 0, f"UUID 12400000-1111-2222-3333-123456789{ip}\n{missing}DONE\n", ""
        rows = preflight.recover(inventory(), run)
        self.assertEqual([row[0] for row in rows], ["FIXED"] * 3)
        self.assertEqual(preflight.recover(inventory(), run), [])
        self.assertEqual(len(fixes), 1)
