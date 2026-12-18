# Kubernetes Lab Journey

Build a Kubernetes cluster on existing Ubuntu Server VMs using GitHub Actions, Ansible and kubeadm. The tested setup uses VMware Workstation, one control plane, two workers and a separate self-hosted runner. Containerd runs the containers and Flannel connects the pods.

## Quick start

This repository is a template. Keep your live deployment in a separate **private** repository. Never attach a lab runner to the public copy. See [security guidance](SECURITY.md).

In your private copy, create the inventory and activate the workflow from the repository root.

```bash
cp inventory/kube_nodes.example.yml inventory/kube_nodes.yml
cp .github/templates/build-lab.yml .github/workflows/build-lab.yml
```

Edit the local inventory. For Actions, save its contents as the private repository secret `KLJ_INVENTORY` and commit only the workflow. For manual runs, use the ignored local file.

1. [Prepare the VMs and runner](docs/prerequisites.md). The workflow expects running guests with SSH access.
2. Set the hostnames, private IPs and SSH user in your local `inventory/kube_nodes.yml`. Review [versions.yml](inventory/group_vars/all/versions.yml) and [network ranges and resource limits](provisioning/ansible/playbooks/group_vars/all/kubernetes_configuration.yml).
3. Go to **Actions → Build Kubernetes lab → Run workflow** on `main`. Run `check` first. Once it passes, run `provision`.

## Workflow options

| Mode | What it does | Enter in `confirm_reset` |
| --- | --- | --- |
| `check` | Checks access and repairs eligible prerequisites | Leave blank |
| `provision` | Repeats checks, builds the cluster and tests networking, API and DNS | Leave blank |
| `teardown` | Deletes the cluster and keeps packages and cached images | `RESET` |
| `purge` | Also removes lab packages, runtime storage and managed settings | `PURGE` |

**Teardown and purge erase cluster data and reboot the Kubernetes guests.** Back up anything you need first. Both leave the VMs and runner in place. See [reset and recovery](docs/github-actions.md).

## Verify the cluster

Run on the control plane as the inventory user.

```bash
kubectl get nodes -o wide
kubectl get pods -A
kubectl get --raw=/readyz
```

Expect every node to be `Ready` with its inventory IP, Flannel running on each node, CoreDNS ready and the API returning `ok`.

## Add a worker

Prepare another VM with the same Ubuntu release and a unique hostname and private IP. Verify SSH and sudo from the runner. Add the following entry alongside the existing workers under `workers.hosts` in your local `inventory/kube_nodes.yml`, using an available address.

```yaml
lab-worker-3:
  ansible_host: 192.168.100.40
```

Update `KLJ_INVENTORY` in your private repository and run `check` and `provision`. Existing workers with a kubelet configuration skip the join step. No teardown is needed. Removing an inventory entry does not drain or delete a registered node.

## Further reading

[Lab decisions](docs/lab-journey.md) · [Manual Ansible runs](provisioning/README.md) · [CKA practice](docs/cka-operations.md) · [Optional VMware helper](vmware/README.md)
