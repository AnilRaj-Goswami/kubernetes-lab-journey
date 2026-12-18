# Run Ansible manually

For normal builds, use [GitHub Actions](../README.md#quick-start). For troubleshooting, run these commands from the repository root as the [runner account](../docs/prerequisites.md#runner).

```bash
cd provisioning/ansible
python3 preflight.py &&
  ansible-playbook playbooks/site.yml --syntax-check &&
  ansible-playbook playbooks/site.yml
```

Preflight can modify guests. The site playbook prepares nodes, installs containerd and Kubernetes, initializes the control plane, joins workers, installs Flannel and validates the cluster. The manual command omits the workflow's stage timeouts, automatic rollback and separate DNS smoke test.

## Configuration

| File | Purpose |
| --- | --- |
| [kube_nodes.example.yml](../inventory/kube_nodes.example.yml) | Hostnames, addresses and SSH settings |
| [versions.yml](../inventory/group_vars/all/versions.yml) | Ubuntu profile, package series, Flannel release, DNS test image and runner compatibility |
| [kubernetes_configuration.yml](ansible/playbooks/group_vars/all/kubernetes_configuration.yml) | Resource minimums, network ranges and runtime socket |

Kubernetes and containerd minor versions select package streams for new installations. Editing them does not upgrade held packages. See [upgrade practice](../docs/cka-operations.md#upgrade-kubernetes).

Flannel defaults to the latest release on first download and reuses its cached manifest. Set an explicit release tag to select a versioned cache.
