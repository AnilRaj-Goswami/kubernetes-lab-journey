# Kubernetes Lab Journey

Build a Kubernetes cluster on existing Ubuntu Server VMs using GitHub Actions, Ansible and kubeadm. The tested setup uses VMware Workstation, one control plane, two workers and a separate self-hosted runner. Containerd runs the containers and Flannel connects the pods.

## Fork and customize

This is a read-only reference project. We don’t accept pull requests. To customize the examples, select **Fork → Create fork** and make changes in your own copy.

**Forks of public repositories are public.** Keep your inventory, credentials and self-hosted runner out of the fork. The lab workflow runs only in a private repository.

## Quick start

1. Create an empty **private** GitHub repository for your lab.
2. In your fork, select **Code → Download ZIP**. Extract the archive and commit the contents of the project folder to `main` in the private repository. Include the hidden `.github` directory and `.gitignore` file.
3. Clone the private repository. From its root, create the local inventory and enable the deployment workflow.

```bash
cp inventory/kube_nodes.example.yml inventory/kube_nodes.yml
cp .github/templates/build-lab.yml .github/workflows/build-lab.yml
```

4. [Prepare the VMs and runner](docs/prerequisites.md). The workflow expects running guests with SSH access.
5. Set the hostnames, private IPs and SSH user in your local `inventory/kube_nodes.yml`. Review [versions.yml](inventory/group_vars/all/versions.yml) and [network ranges and resource limits](provisioning/ansible/playbooks/group_vars/all/kubernetes_configuration.yml).
6. Save the completed inventory as the private repository secret `KLJ_INVENTORY`. Commit and push only `.github/workflows/build-lab.yml` to the private repository. Keep the ignored inventory file local. See [security guidance](SECURITY.md).
7. Go to **Actions → Build Kubernetes lab → Run workflow** on `main`. Run `check` first. Once it passes, run `provision`.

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
