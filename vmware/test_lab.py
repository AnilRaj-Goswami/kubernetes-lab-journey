import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lab


class Workstation(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.paths = [self.root / (name + " node.vmx") for name in ("master", "worker")]
        self.data = b'virtualHW.version = "21"\r\nvhv.enable = "TRUE"\r\n'
        for path in self.paths:
            path.write_bytes(self.data)
        self.config = {"vmrun": __file__, "nodes": dict(enumerate(self.paths))}

    def test_preserve(self):
        with patch.object(lab, "active", return_value=set()):
            for _ in range(2):
                lab.manage(self.config, "configure")
        for p in self.paths:
            self.assertEqual(p.read_bytes(), self.data.replace(b'TRUE', b'FALSE'))
            self.assertEqual(p.with_suffix(".vmx.before-klj.bak").read_bytes(), self.data)

    def test_running(self):
        with patch.object(lab, "active", return_value={self.paths[1]}):
            with self.assertRaises(RuntimeError):
                lab.manage(self.config, "configure")
        self.assertEqual(self.paths[0].read_bytes(), self.data)

    def test_suspended(self):
        (self.root / "suspended.vmss").touch()
        with self.assertRaises(RuntimeError):
            lab.check_off(self.paths[0], set())

    def test_no_start_with_nested(self):
        with patch.object(lab, "active", return_value=set()), self.assertRaises(RuntimeError):
            lab.manage(self.config, "start")

    def test_lifecycle(self):
        running = []
        calls = []
        def simulate(exe, command, *args):
            if command == "list":
                return f"Total running VMs: {len(running)}\n" + "\n".join(running)
            calls.append((command, *args))
            (running.append if command == "start" else running.remove)(args[0])
        with patch.object(lab, "run", side_effect=simulate):
            for action in ("configure", "start", "start", "stop", "stop"):
                lab.manage(self.config, action)
        self.assertEqual(calls, [("start", str(p), "nogui") for p in self.paths] +
                         [("stop", str(p), "soft") for p in reversed(self.paths)])

    def test_invalid_list(self):
        with patch.object(lab, "run", return_value="error"), self.assertRaises(RuntimeError):
            lab.active("vmrun")

    def test_valid_setting_with_compact_spacing(self):
        self.assertTrue(lab.enabled_off(b'VHV.enable="FALSE"\r\n'))
        self.assertFalse(lab.enabled_off(b'vhv.enable="TRUE"\nvhv.enable="FALSE"\n'))

    def test_backup_on_second_guest_blocks_first_write(self):
        self.paths[1].with_suffix(".vmx.before-klj.bak").write_bytes(b"prior")
        with patch.object(lab, "active", return_value=set()), self.assertRaises(RuntimeError):
            lab.manage(self.config, "configure")
        self.assertEqual(self.paths[0].read_bytes(), self.data)

    def test_encrypted_vmx_is_not_edited(self):
        self.paths[1].write_bytes(self.data + b'encryption.encryptedKey = "example"\n')
        with patch.object(lab, "active", return_value=set()), self.assertRaises(ValueError):
            lab.manage(self.config, "configure")
        self.assertEqual(self.paths[0].read_bytes(), self.data)
