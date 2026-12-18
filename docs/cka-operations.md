# CKA practice with kubeadm and stacked etcd

Use a disposable lab and save a recovery copy before practicing. Run these exercises manually after the staged build. The bootstrap playbooks target the versions in `inventory/group_vars/all/versions.yml`. After a manual upgrade, check node and runtime versions directly or update the lab release series before using version-sensitive validation.

## Upgrade Kubernetes

1. On the master, check node and pod health, save an etcd snapshot, and back up the kubeadm configuration and PKI securely. Use the guide for your target version. Choose an available patch in the current minor or advance one minor at a time. For a minor upgrade, switch the signed `pkgs.k8s.io` APT source on each node to the target minor and check the Flannel and containerd compatibility matrices.
2. On the master, use `apt-cache madison kubeadm` to find the full package revision. Unhold `kubeadm`, install that exact version, and hold it again. Run `sudo kubeadm upgrade plan` and then `sudo kubeadm upgrade apply v<target-version>`. Expect a brief API interruption on this single-control-plane lab.
3. Drain the master before changing its kubelet. Unhold, upgrade and re-hold `kubelet` and `kubectl` to the selected package version. Run `sudo systemctl daemon-reload` and `sudo systemctl restart kubelet`, then uncordon the master.
4. For each worker in turn, upgrade its `kubeadm` package. Drain it from the master with `kubectl drain <node> --ignore-daemonsets`, run `sudo kubeadm upgrade node` on that worker, then upgrade and re-hold its `kubelet` and `kubectl` packages. Restart the kubelet, uncordon from the master and confirm Ready before proceeding. Review disruption budgets and any emptyDir data before draining.
5. Check API readiness, node versions, DNS and Flannel status after the rollout. Verify the kube-flannel daemonset on every node.

[Kubernetes kubeadm upgrade guide](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/) · [Flannel releases](https://github.com/flannel-io/flannel/releases) · [containerd compatibility matrix](https://containerd.io/releases/)

## Snapshot and restore single-member etcd

On the master, read the image version, TLS flags, member name and peer URLs from `/etc/kubernetes/manifests/etcd.yaml`. Use upstream `etcdctl` and `etcdutl` that match the running etcd version. The default local kubeadm TLS paths are shown below. Store the snapshot off the guest in a secured location because it contains Kubernetes secrets.

```bash
sudo install -d -m 0700 /root/klj-backup
sudo etcdctl --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/healthcheck-client.crt \
  --key=/etc/kubernetes/pki/etcd/healthcheck-client.key \
  snapshot save /root/klj-backup/etcd.db
sudo etcdutl snapshot status /root/klj-backup/etcd.db -w table
```

1. Set aside the API server and etcd static Pod manifests outside `/etc/kubernetes/manifests` so kubelet stops both Pods. Keep kubelet running and use `sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock ps` to confirm the containers have stopped before restoring. Keep copies of the original manifests and data directory.
2. Use `sudo etcdutl snapshot restore /root/klj-backup/etcd.db` with `--data-dir /var/lib/etcd-restored` and the single-member values from the original manifest for `--name`, `--initial-advertise-peer-urls` and `--initial-cluster` (in `name=peer-url` form). For Kubernetes, add `--bump-revision 1000000000 --mark-compacted` to invalidate informer caches. Use a fresh target directory and preserve the original member data until verification.
3. Update the etcd manifest's `etcd-data` hostPath to `/var/lib/etcd-restored`. Keep the mounted path inside the container consistent with its `--data-dir`. Move the etcd manifest back, check etcd endpoint health using the same TLS flags, then restore the API server manifest. If the kubeadm ClusterConfiguration records a different etcd data directory, reconcile it with the manifest before the next upgrade.
4. Check `kubectl get --raw=/readyz`, node readiness and expected objects from the snapshot. Snapshot recovery rolls Kubernetes state back in time. It covers the etcd keys and values and requires separate recovery for persistent volume contents.

[Kubernetes etcd operations](https://kubernetes.io/docs/tasks/administer-cluster/configure-upgrade-etcd/) · [etcd disaster recovery](https://etcd.io/docs/v3.6/op-guide/recovery/)
