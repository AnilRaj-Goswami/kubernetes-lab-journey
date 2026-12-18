# Reset and recovery

Use the [workflow options](../README.md#workflow-options) on `main`. Only one lab job runs at a time.

## Choose a reset

**Back up [etcd](cka-operations.md#snapshot-and-restore-single-member-etcd) and workload data outside the VMs first.** Both reset modes discard cluster state, including secrets. Rebuilding creates a new cluster identity.

- **Quick rebuild** — select `teardown` and enter `RESET`. The workflow verifies the guests, resets workers one at a time, then resets the control plane. It removes Kubernetes and Flannel state and the matching login kubeconfig, reboots the nodes and checks for a clean baseline. Installed tools and cached images remain.
- **Fresh package install** — select `purge` and enter `PURGE`. Purge includes teardown when needed. It also works directly after teardown. It removes Kubernetes packages, containerd, its entire image and snapshot store, and lab-managed APT, hosts, module and sysctl settings. It restores swap entries disabled by the lab, reboots and verifies cleanup.

Purge is for dedicated lab VMs only. It preserves SSH access, the OS and general prerequisites. Use a VM snapshot if you need to restore the original OS state.

After either reset, run `check` and then `provision`. Avoid manual cleanup between successful runs.

## If a run fails

| Symptom | Next step |
| --- | --- |
| Prerequisite failures | Review the job summary. Resolve remaining failures and rerun `check`. This mode can install prerequisites, disable swap and configure kernel modules and forwarding. |
| Changed SSH key | Verify the fingerprint on the VM console before updating the runner's known hosts. |
| Reset blocked | Inspect the named guest, API address, kubeconfig, CNI files or runtime namespaces. An empty root-owned `.kubernetes-cni-keep` marker is expected. |
| Timeout or interrupted reset | Inspect the last guest in the log. Earlier nodes may already have changed. Check for running commands before retrying. |

Automatic rollback applies only to a failed provisioning stage on a fresh lab and only to nodes marked during that attempt. Existing clusters, cancelled jobs and separate API or DNS test failures do not trigger automatic reset.
