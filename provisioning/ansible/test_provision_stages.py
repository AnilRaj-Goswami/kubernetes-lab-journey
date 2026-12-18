import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Stages(unittest.TestCase):
    def simulate(self, target, clean="false", failure="", recovery="false"):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp, "ansible-playbook")
            fake.write_text("""#!/bin/bash
echo "$1" >> "$RUNNER_TEMP/log"
if [[ "$1" == "$FAILURE" ]]; then exit 124; fi
for arg in "$@"; do
  case "$arg" in
    klj_decision_path=*) echo '{"klj_fresh_install":false}' > "${arg#*=}" ;;
    @*) grep -q false "${arg#@}" || exit 1 ;;
  esac
done
""")
            fake.chmod(0o700)
            env = dict(os.environ, PROVISION_UNTIL=target, REQUIRE_CLEAN=clean,
                       GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="2", RUNNER_TEMP=tmp,
                       PATH=tmp + os.pathsep + os.environ["PATH"], RECOVER_CALICO=recovery,
                       GITHUB_STEP_SUMMARY=str(Path(tmp, "summary")), FAILURE=failure)
            log = Path(tmp, "log")
            log.touch()
            proc = subprocess.run(["bash", "provision-stages.sh"], env=env,
                                  cwd=Path(__file__).parent, capture_output=True, text=True)
            self.assertFalse(list(Path(tmp).glob("klj-stages.*")))
            return proc, [Path(x).stem for x in log.read_text().splitlines()]

    def test_stopping_points(self):
        sequence = ["prepare-nodes", "install-containerd", "install-kubernetes", "baseline",
                    "init-control-plane", "join-workers", "install-network", "validate-cluster"]
        for target, count in zip(["prerequisites", "containerd", "kubernetes", "control-plane",
                                  "workers", "network", "full"], [0, 2, 3, 5, 6, 7, 8]):
            with self.subTest(target=target):
                result, calls = self.simulate(target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, sequence[:count])

    def test_safety(self):
        for target, recover in [("invalid", "false"), ("workers", "true")]:
            result, calls = self.simulate(target, recovery=recover)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(calls)
        result, calls = self.simulate("prerequisites", clean="true")
        self.assertEqual(calls, ["baseline"])
        self.assertEqual(result.returncode, 0)

    def test_timeout_stops_following_stages(self):
        result, calls = self.simulate("full", failure="playbooks/join-workers.yml")
        self.assertEqual(result.returncode, 124)
        self.assertIn("::error::workers", result.stdout)
        self.assertEqual(calls[-1], "join-workers")
