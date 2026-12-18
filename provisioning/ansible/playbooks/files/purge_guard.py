"""Read-only checks for the dedicated lab containerd and package set."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

PACKAGES = ("kubeadm", "kubelet", "kubectl", "cri-tools", "kubernetes-cni", "containerd.io")
TOOLS = ("kubeadm", "kubelet", "kubectl", "crictl", "containerd", "ctr", "runc")
STORE = "/var/lib/containerd"


def output(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=60, env=dict(os.environ, LC_ALL="C"))


def packages():
    rows = output("dpkg-query", "-W", "-f=${Package} ${db:Status-Status}\\n")
    return {name for name, status in map(str.split, rows.splitlines()) if status != "not-installed"}


def check_storage(path, mounts):
    if path.resolve() != path or (path.exists() and not path.is_dir()):
        raise ValueError(f"Unexpected runtime path {path}")
    for line in mounts.splitlines():
        mount = line.split()[4]
        if mount == str(path) or mount.startswith(str(path) + "/"):
            raise ValueError(f"Refusing to remove mounted storage at {mount}")


def check_plan(plan):
    for line in plan.splitlines():
        fields = line.split()
        if fields and fields[0] in ("Remv", "Purg", "Inst"):
            if fields[0] == "Inst" or fields[1].split(":")[0] not in PACKAGES:
                raise ValueError(f"Unexpected APT change: {line}")


def check_runtime(namespaces):
    other = set(namespaces.split()) - {"k8s.io"}
    if other:
        raise ValueError(f"Shared containerd namespaces: {sorted(other)}")


def main(mode):
    store = Path(STORE)
    check_storage(store, Path("/proc/self/mountinfo").read_text())
    if mode == "stopped":
        if subprocess.run(["systemctl", "is-active", "--quiet", "containerd"]).returncode == 0:
            sys.exit("containerd is still active")
        return
    installed = packages()
    targets = sorted(installed.intersection(PACKAGES))
    if mode == "verify":
        remaining = [name for name in TOOLS if shutil.which(name)]
        if targets or remaining or store.exists():
            sys.exit(f"Residual packages {targets}, binaries {remaining}, storage {store.exists()}")
        return
    if installed.intersection({"docker-ce", "docker.io", "moby-engine", "containerd"}):
        sys.exit("Unexpected Docker or containerd packages on this guest")
    if targets or store.exists() or Path("/etc/containerd/config.toml").exists():
        if "containerd.io" not in targets:
            sys.exit("Unmanaged containerd state, inspect before purging")
        for name in ("klj-docker", "klj-kubernetes"):
            source = Path(f"/etc/apt/sources.list.d/{name}.list")
            if not source.is_file() or source.is_symlink() or source.stat().st_uid != 0:
                sys.exit(f"Missing trusted lab source {source}")
        config = Path("/etc/containerd/config.toml")
        if config.is_symlink() or config.read_text().strip() != sys.argv[2].strip():
            sys.exit("Unexpected containerd configuration")
        check_runtime(output("ctr", "namespaces", "list", "-q"))
        if mode == "clean" and output("ctr", "-n", "k8s.io", "containers", "list", "-q").strip():
            sys.exit("Containers remain after teardown")
    if targets:
        check_plan(output("apt-get", "--simulate", "--allow-change-held-packages", "purge", *targets))
    print(" ".join(targets))


if __name__ == "__main__":
    main(sys.argv[1])
