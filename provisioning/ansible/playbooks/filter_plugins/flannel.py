"""Adapt the upstream Flannel objects for a multi-NIC kubeadm lab."""
import ipaddress
import json


def flannel_objects(documents, cidr):
    network = str(ipaddress.IPv4Network(cidr))
    objects = [obj for obj in documents if obj]
    config, = [obj for obj in objects if obj["kind"] == "ConfigMap"
               and obj["metadata"]["name"] == "kube-flannel-cfg"]
    daemon, = [obj for obj in objects if obj["kind"] == "DaemonSet"
               and obj["metadata"]["name"] == "kube-flannel-ds"]
    settings = json.loads(config["data"]["net-conf.json"])
    settings["Network"] = network
    config["data"]["net-conf.json"] = json.dumps(settings)
    container, = [c for c in daemon["spec"]["template"]["spec"]["containers"]
                  if c["name"] == "kube-flannel"]
    if any(a.startswith("--iface") for a in container["args"]):
        raise ValueError("Review the existing Flannel interface selection")
    container.setdefault("env", []).append({
        "name": "KLJ_NODE_IP", "valueFrom": {"fieldRef": {"fieldPath": "status.hostIP"}}})
    container["args"].append("--iface=$(KLJ_NODE_IP)")
    return {"apiVersion": "v1", "kind": "List", "items": objects}


class FilterModule:
    def filters(self):
        return {"klj_flannel": flannel_objects}
