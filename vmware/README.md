# Optional VMware Workstation helper

If your VMs are already running, go straight to [runner setup](../docs/prerequisites.md#runner). The Windows helper uses Python and `vmrun` to manage existing guests. It does not create VMs or assign IPs.

1. Shut down the Kubernetes guests and close their Workstation tabs. Use separate directories and unencrypted VMX files.
2. From the repository root in PowerShell, create your local configuration.

```powershell
Copy-Item vmware/lab.example.json vmware/lab.json
notepad vmware/lab.json
```

3. Set the `vmrun` and VMX paths. List the control plane first, followed by workers. Exclude the runner. Keep local paths and VM files out of Git.
4. Check status, disable nested virtualization and start the guests headlessly.

```powershell
py -3 vmware/lab.py status
py -3 vmware/lab.py configure
py -3 vmware/lab.py start
```

Configure saves a `.vmx.before-klj.bak` backup before changing a VMX. To undo the change, power off the guest and restore its backup.

To shut down the guests in reverse order, run `py -3 vmware/lab.py stop`. Graceful shutdown requires VMware Tools or open-vm-tools.
