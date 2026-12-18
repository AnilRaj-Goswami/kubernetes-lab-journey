import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from playbooks.files.reset_guard import occupied, verify
from unittest.mock import patch
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
IP = '192.168.100.10'


class Reset(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / 'home/lab'
        self.config = self.home / '.kube/config'
        self.config.parent.mkdir(parents=True)
        self.admin = self.root / 'etc/kubernetes/admin.conf'
        self.admin.parent.mkdir(parents=True)
        self.admin.write_text(f'    server: https://{IP}:6443\n')

    def check(self, role='master'):
        verify(self.root, self.home, IP, role)

    def test_matching_config_preserved_by_audit(self):
        self.config.write_bytes(self.admin.read_bytes())
        self.check()
        self.assertTrue(self.config.exists())

    def test_unrelated_config(self):
        self.config.write_text('other')
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_role_or_endpoint(self):
        with self.assertRaises(ValueError):
            self.check('worker')
        self.admin.write_text('server: https://other:6443')
        with self.assertRaises(ValueError):
            self.check()

    def test_worker_and_retry(self):
        self.admin.rename(self.admin.with_name('kubelet.conf'))
        self.check('worker')
        self.admin.with_name('kubelet.conf').unlink()
        self.check('worker')

    def test_symlink(self):
        self.config.symlink_to(self.admin)
        with self.assertRaises(ValueError):
            self.check()

    def test_flannel_reset_preserves_only_empty_package_marker(self):
        cni = self.root / 'etc/cni/net.d'
        cni.mkdir(parents=True)
        marker = cni / '.kubernetes-cni-keep'
        marker.touch()
        flannel = cni / '10-flannel.conflist'
        flannel.touch()
        original = Path.lstat

        def root_owned(path):
            info = original(path)
            return SimpleNamespace(st_mode=info.st_mode, st_uid=0, st_size=info.st_size)

        with patch.object(Path, 'lstat', root_owned):
            self.check()
            self.admin.unlink()
            self.assertTrue(occupied(self.root, self.home))
            flannel.unlink()
            self.assertFalse(occupied(self.root, self.home))
            self.assertTrue(marker.exists())
            for kind in ('content', 'directory', 'link', 'unknown'):
                with self.subTest(kind=kind):
                    marker.unlink(missing_ok=True)
                    if kind == 'content':
                        marker.write_text('unexpected')
                    elif kind == 'directory':
                        marker.mkdir()
                    elif kind == 'link':
                        marker.symlink_to('missing')
                    else:
                        (cni / '.other').touch()
                    with self.assertRaises(ValueError):
                        self.check()
                    self.assertTrue(occupied(self.root, self.home))
                    if marker.is_dir():
                        marker.rmdir()
                    else:
                        marker.unlink(missing_ok=True)
            (cni / '.other').unlink()
            marker.touch()
        with patch.object(Path, 'lstat', return_value=SimpleNamespace(
                st_mode=marker.stat().st_mode, st_uid=1000, st_size=0)):
            with self.assertRaises(ValueError):
                self.check()
            self.assertTrue(occupied(self.root, self.home))

    def test_unknown_cni(self):
        cni = self.root / 'etc/cni/net.d'
        cni.mkdir(parents=True)
        (cni / 'other.conf').touch()
        with self.assertRaises(ValueError):
            self.check()

    def test_confirm_and_order(self):
        flow = yaml.safe_load((HERE.parents[1] / '.github/templates/build-lab.yml').read_text())
        steps = flow['jobs']['build']['steps']
        confirm = next(s for s in steps if 'CONFIRM_RESET' in s.get('env', {}))
        for value in ('', 'reset', 'RESET', 'RESET; true'):
            result = subprocess.run(['/bin/bash', '-c', confirm['run']],
                                    env={'CONFIRM_RESET': value}, capture_output=True)
            self.assertEqual(result.returncode == 0, value == 'RESET')
        plays = yaml.safe_load((HERE / 'playbooks/teardown.yml').read_text())
        self.assertEqual([p['hosts'] for p in plays[:-1]], ['kubernetes', 'workers', 'control_plane'])
        self.assertEqual(plays[1]['serial'], 1)
        self.assertTrue(plays[-1]['vars']['klj_require_clean'])
