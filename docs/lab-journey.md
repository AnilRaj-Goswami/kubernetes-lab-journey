# Lab decisions

The lab started on VirtualBox and later moved to Ubuntu Server on VMware Workstation. We tested all four workflow modes on the Ubuntu setup.

| What we observed | What we changed |
| --- | --- |
| Manual VM changes left stale automation state. | Manage the VMs separately and give Ansible an inventory of reachable guests. |
| Guests reported CPU soft lockups during cluster setup. | Use sequential provisioning, stage timeouts and VMware guests with nested virtualization disabled. |
| Calico on Alpine encountered mount propagation errors and API timeouts. | Start with Flannel VXLAN to simplify pod networking. |
| Each guest had both private and NAT addresses. | Set the kubelet node IP from inventory and use it for Flannel. |
| A runtime check failed because `crictl` was missing. | Install `cri-tools` explicitly and verify the required commands. |
| The CNI package left an empty marker after reset. | Recognize the marker while continuing to reject unknown CNI files. |
