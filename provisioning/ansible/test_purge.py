import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from playbooks.files import purge_guard as guard

HERE = Path(__file__).resolve().parent


class Purge(unittest.TestCase):
    def test_confirmation(self):
        workflow = yaml.safe_load((HERE.parents[1] / '.github/templates/build-lab.yml').read_text())
        steps = workflow['jobs']['build']['steps']
        confirm = next(s for s in steps if 'CONFIRM_PURGE' in s.get('env', {}))
        for value in ('', 'RESET', 'purge', 'PURGE; true', 'PURGE'):
            result = subprocess.run(['bash', '-c', confirm['run']],
                                    env={'CONFIRM_PURGE': value}, capture_output=True)
            self.assertEqual(result.returncode == 0, value == 'PURGE')
        purge = next(s for s in steps if 'playbooks/purge.yml' in s.get('run', ''))
        self.assertEqual(purge['if'], "success() && inputs.mode == 'purge'")
        self.assertLess(steps.index(confirm), steps.index(purge))

    def test_shared_runtime(self):
        guard.check_runtime('k8s.io\n')
        with self.assertRaises(ValueError):
            guard.check_runtime('k8s.io\nmoby\n')

    def test_storage(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            path = root / 'store'
            guard.check_storage(path, '1 2 3 / /other')
            for mount in (path, path / 'vol'):
                with self.assertRaises(ValueError):
                    guard.check_storage(path, f'1 2 3 / {mount}')
            path.symlink_to(root)
            with self.assertRaises(ValueError):
                guard.check_storage(path, '')

    def test_no_unrelated_package_changes(self):
        guard.check_plan('Purg kubelet [1.35]\nRemv containerd.io:amd64')
        for line in ('Purg openssh-server', 'Remv git', 'Inst newpackage'):
            with self.assertRaises(ValueError):
                guard.check_plan(line)

    def test_package_status(self):
        with patch.object(guard, 'output', return_value='kubectl installed\nkubeadm config-files\ngit not-installed\n'):
            self.assertEqual(guard.packages(), {'kubectl', 'kubeadm'})

    def test_unmanaged_config(self):
        with patch.object(guard, 'packages', return_value={'containerd.io'}), \
             patch.object(Path, 'is_file', return_value=True), \
             patch.object(Path, 'stat', return_value=type('Info', (), {'st_uid': 0})), \
             patch.object(Path, 'is_symlink', return_value=False), \
             patch.object(Path, 'read_text', return_value=''), \
             patch.object(guard, 'check_storage'), patch('sys.argv', ['guard', 'before', 'expected']):
            with self.assertRaisesRegex(SystemExit, 'Unexpected containerd configuration'):
                guard.main('before')

    def test_reset_before_package_removal(self):
        plays = yaml.safe_load((HERE / 'playbooks/purge.yml').read_text())
        self.assertIn("klj_confirm_purge | default('') == 'PURGE'",
                      plays[0]['tasks'][1]['ansible.builtin.assert']['that'])
        reset = next(i for i, p in enumerate(plays) if p.get('import_playbook') == 'teardown.yml')
        self.assertEqual(plays[reset]['when'], 'reset_needed | bool')
        self.assertTrue(plays[reset + 1]['vars']['klj_require_clean'])
        self.assertEqual(plays[-2]['serial'], 1)
        self.assertTrue(plays[-1]['vars']['klj_require_clean'])
