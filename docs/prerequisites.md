# Prepare the lab

## Ubuntu guests

Create dedicated x86-64 VMs with OpenSSH. Use the same Ubuntu Server LTS release on all Kubernetes nodes. The tested profile is `ubuntu2604`. For 24.04, select `ubuntu2404` in [versions.yml](../inventory/group_vars/all/versions.yml).

| Example VM | Private IP | Suggested resources |
| --- | --- | --- |
| lab-control | 192.168.100.10 | 2 vCPUs, 4 GiB RAM, 30 GiB disk |
| lab-worker-1 | 192.168.100.20 | 2 vCPUs, 3 GiB RAM, 30 GiB disk |
| lab-worker-2 | 192.168.100.30 | 2 vCPUs, 3 GiB RAM, 30 GiB disk |
| lab-runner | 192.168.100.50 | Separate Linux x64 runner |

- Give clones unique hostnames, MAC addresses, VM UUIDs, machine IDs and SSH host keys.
- Check `df -h /`. The default minimum is 20 GiB of total root filesystem capacity. Ubuntu LVM can leave part of a 30 GiB disk unallocated.
- Use a dedicated login with noninteractive sudo. Keep unrelated Docker and containerd workloads off these nodes.

## Networking

Use a private adapter for node traffic and a NAT adapter for internet access. In the example, VMnet1 uses `192.168.100.0/24` and VMnet8 provides the default route and DNS. Keep static addresses outside the DHCP pool.

Verify SSH from the runner, TCP 6443 from workers to the control plane and UDP 8472 between nodes for Flannel VXLAN. Keep [pod and service ranges](../provisioning/ansible/playbooks/group_vars/all/kubernetes_configuration.yml) separate from each other and existing routes.

## Runner

1. Install Git, OpenSSH client, Bash, GNU timeout, Python and Ansible Core. Check `ansible --version` against the allowed versions in [versions.yml](../inventory/group_vars/all/versions.yml). Make these tools available to the runner service account.
2. In your private copy under **Settings → Actions → Runners**, register a Linux x64 self-hosted runner with the additional label `kubernetes-lab`. Run it as a service and confirm it appears online. Keep it out of [kube_nodes.example.yml](../inventory/kube_nodes.example.yml).
3. Verify each guest's SSH fingerprint on its console with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Connect once from the runner account and accept only a matching key. Configure SSH key access for the inventory login.
4. From that same account, test each node. Substitute your own addresses and login.

```bash
for ip in 192.168.100.10 192.168.100.20 192.168.100.30; do
  ssh -o BatchMode=yes -o ConnectTimeout=5 "labadmin@$ip" 'hostname -s && sudo -n id -u'
done
```

Each guest should return its inventory hostname and `0`. Keep credentials, private keys, kubeconfigs and backups out of Git.

### Optional SSH bootstrap

If password login is enabled, set the Actions secrets `KLJ_SSH_USER` and `KLJ_SSH_PASSWORD` for the shared lab login. Verify host keys first. Run `check` to install the runner's public key where needed. Verify key access and remove both secrets.

[Return to the quick start](../README.md#quick-start)
