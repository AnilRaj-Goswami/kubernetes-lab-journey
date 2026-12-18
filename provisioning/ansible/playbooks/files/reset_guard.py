"""Read-only checks for dedicated Ubuntu kubeadm guests."""
import os
import pwd
import shutil
import stat
import sys
from pathlib import Path


def cni_marker(path):
    if path.name != ".kubernetes-cni-keep":
        return False
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_size == 0


def occupied(root, home):
    for name in ("etc/kubernetes", "var/lib/kubelet", "var/lib/etcd",
                 "etc/cni/net.d", "var/lib/cni", "var/lib/calico"):
        path = root / name
        if path.is_symlink():
            return True
        if path.exists():
            if not path.is_dir():
                return True
            for entry in path.iterdir():
                if name != "etc/cni/net.d" or not cni_marker(entry):
                    return True
    return os.path.lexists(home / ".kube/config")


def verify(root, home, address, role):
    admin = root / "etc/kubernetes/admin.conf"
    kubelet = root / "etc/kubernetes/kubelet.conf"
    config = home / ".kube/config"
    cni = root / "etc/cni/net.d"
    etcd = root / "var/lib/etcd"
    for path in (admin, kubelet, config, cni, etcd, root / "var/lib/kubelet",
                 root / "var/lib/cni", root / "etc/kubernetes"):
        if path.resolve() != path:
            raise ValueError(f"Unexpected symlink at {path}")
    for path in (root / "etc/kubernetes", root / "var/lib/kubelet", etcd, root / "var/lib/cni"):
        if path.is_mount():
            raise ValueError(f"Dedicated mount requires manual review at {path}")
    if not (admin.exists() or kubelet.exists()):
        for path in (root / "etc/kubernetes", etcd):
            if path.exists() and any(path.iterdir()):
                raise ValueError(f"Cannot verify cluster ownership of {path}")
    if role == "worker" and (admin.exists() or (etcd.exists() and any(etcd.iterdir()))):
        raise ValueError("Worker has control plane state")
    if config.exists() and (role != "master" or not admin.is_file()
                            or config.read_bytes() != admin.read_bytes()):
        raise ValueError("Back up and move the unrelated login kubeconfig before reset")
    for path in (admin, kubelet):
        if path.exists():
            servers = [line.strip() for line in path.read_text().splitlines()
                       if line.strip().startswith("server:")]
            if servers != [f"server: https://{address}:6443"]:
                raise ValueError(f"Unexpected Kubernetes API endpoint in {path}")
    if cni.exists():
        for entry in cni.iterdir():
            if cni_marker(entry):
                continue
            if entry.name != "10-flannel.conflist" or not stat.S_ISREG(entry.lstat().st_mode):
                raise ValueError(f"Unknown CNI configuration: {entry.name!r}. Inspect before reset.")
    if os.path.lexists(root / "var/lib/calico"):
        raise ValueError("Unexpected Calico state")


if __name__ == "__main__":
    if sys.argv[1] == "--baseline":
        home = Path(pwd.getpwnam(sys.argv[2]).pw_dir)
        print("existing" if occupied(Path("/"), home) else "fresh")
        sys.exit(0)
    user, address, role = sys.argv[1:]
    if not shutil.which("kubeadm"):
        sys.exit("Missing kubeadm. Check the node before resetting.")
    verify(Path("/"), Path(pwd.getpwnam(user).pw_dir), address, role)
