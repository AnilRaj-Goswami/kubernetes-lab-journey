"""Check all independent prerequisites before allowing the site playbook."""
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
VERSION_PATTERNS = {
    "kubernetes_minor": r"1[.][0-9]+",
    "containerd_minor": r"2[.][0-9]+",
    "flannel_release": r"latest|v[0-9]+[.][0-9]+[.][0-9]+",
    "busybox_version": r"[0-9]+[.][0-9]+[.][0-9]+",
}


def execute(argv, stdin=None, timeout=90):
    try:
        p = subprocess.run(argv, input=stdin, cwd=ROOT, capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", type(exc).__name__


def audit(inv, run=execute, plans=None, expected=None):
    entries = []

    def add(node, msg, status="FAIL"):
        entries.append((status, node, msg))

    def hosts(group):
        return inv.get(group, {}).get("hosts", [])

    cp, workers = hosts("control_plane"), hosts("workers")
    if len(cp) != 1:
        add("inventory", "define exactly one control plane")
    if not workers:
        add("inventory", "define at least one worker")
    if set(cp) & set(workers):
        add("inventory", "workers and control plane overlap")
    if set(inv.get("kubernetes", {}).get("children", [])) != {"control_plane", "workers"} or hosts("kubernetes"):
        add("inventory", "kubernetes must contain only control_plane and workers groups")

    seen = {}
    profiles = set()
    versions = set()
    networks = {}
    eligible = {}
    excluded = set()
    for name in sorted(set(cp + workers)):
        v = inv.get("_meta", {}).get("hostvars", {}).get(name, {})
        ip, user = str(v.get("ansible_host", "")), str(v.get("ansible_user", ""))
        profile = str(v.get("lab_profile", ""))
        profiles.add(profile)
        method = str(v.get("ansible_become_method", ""))
        python = str(v.get("ansible_python_interpreter", ""))
        port = str(v.get("ansible_port", 22))
        try:
            addr = ipaddress.IPv4Address(ip)
            valid_ip = addr.is_private and not (addr.is_loopback or addr.is_link_local or
                                                addr.is_reserved or addr.is_unspecified)
        except ValueError:
            valid_ip = False
        checks = [
            (valid_ip, "set a private IPv4 ansible_host"),
            (re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", name), "use a short DNS hostname"),
            (re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*", user), "set ansible_user"),
            (port.isdecimal() and len(port) <= 5 and 0 < int(port) <= 65535, "invalid SSH port"),
            (profile in ("ubuntu2604", "ubuntu2404"), "select ubuntu2604 or ubuntu2404"),
            (method == "sudo", "select sudo"),
            (re.fullmatch(r"/[a-zA-Z0-9_./+-]+", python), "set absolute Python path"),
        ]
        for key in ("pod_cidr", "service_cidr"):
            try:
                network = ipaddress.IPv4Network(v.get(key, ""))
            except (ValueError, TypeError):
                add(name, "invalid or missing " + key)
                continue
            if key in networks and network != networks[key]:
                add(name, "inconsistent " + key)
            networks[key] = network
            if valid_ip and addr in network:
                add(name, "node address overlaps " + key)
        for ok, reason in checks:
            if not ok:
                add(name, reason)
        if ip and ip in seen:
            excluded.update((name, seen[ip]))
            add(name, "duplicate IP with " + seen[ip])
        seen[ip] = name
        if not valid_ip or not checks[2][0] or not checks[3][0]:
            add(name, "guest checks skipped: invalid SSH destination", "SKIP")
            continue

        for key, pattern in VERSION_PATTERNS.items():
            value = v.get(key)
            if not isinstance(value, str) or not re.fullmatch(pattern, value):
                add(name, f"invalid {key} in inventory/group_vars/all/versions.yml")
        versions.add(tuple(str(v.get(k)) for k in VERSION_PATTERNS))
        limits = []
        for key in ("min_cpus", "min_memory_mib", "min_root_gib"):
            val = v.get(key)
            if type(val) is not int or val <= 0:
                add(name, "set positive integer " + key)
                val = 1
            limits.append(str(val))
        args = [profile, name, ip, method if checks[5][0] else "false",
                python if checks[6][0] else "/bin/false", *limits]
        cmd = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
               "-oConnectTimeout=8", "-p", port, user + "@" + ip,
               "sh -s -- " + " ".join(map(shlex.quote, args))]
        rc, out, err = run(cmd, (ROOT / "probe.sh").read_text())
        if rc or "DONE" not in out.splitlines():
            reason = err.strip().splitlines()[-1][:200] if err.strip() else "incomplete probe"
            add(name, "SSH/probe failed: " + reason)
            add(name, "unavailable guest checks were not evaluated", "SKIP")
        lines = out.splitlines()
        trusted = (not rc and "DONE" in lines and "UNSAFE" not in lines
                   and all(ok for ok, _ in checks)
                   and not any(n == name and t == "FAIL" for t, n, _ in entries))
        ids = [line[5:] for line in lines if line.startswith("UUID ")]
        if trusted and len(ids) == 1 and re.fullmatch(
                r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", ids[0]):
            if expected and name in expected and ids[0] != expected[name]:
                add(name, "guest identity changed during recovery")
            if any(line.startswith("AUTO ") for line in lines):
                eligible[name] = ids[0]
        elif trusted and plans is not None:
            add(name, "no valid unique VM product UUID returned")
        for line in lines:
            tag, _, value = line.partition(" ")
            if tag in ("FAIL", "INFO", "AUTO"):
                add(name, value, tag)
            elif tag == "UUID":
                key = "uuid:" + value.lower()
                if key in seen:
                    excluded.update((name, seen[key]))
                    add(name, "duplicate product UUID with " + seen[key])
                seen[key] = name
    if len(networks) == 2 and networks["pod_cidr"].overlaps(networks["service_cidr"]):
        add("inventory", "pod_cidr and service_cidr overlap")
    if len(versions) > 1:
        add("inventory", "use the same tool versions across the cluster")
    if len(profiles) > 1:
        add("inventory", "use one OS profile across the cluster")
    if plans is not None and not any(n == "inventory" for _, n, _ in entries):
        plans.update({n: uid for n, uid in eligible.items() if n not in excluded})
    return entries


def install_runner_key(name, host, password):
    """Use a verified SSH connection to authorize the runner's default Ed25519 key."""
    key = Path.home() / ".ssh" / "id_ed25519"
    key.parent.mkdir(mode=0o700, exist_ok=True)
    if not key.exists():
        if key.is_symlink() or key.with_suffix(".pub").exists():
            raise ValueError("restore the runner's missing SSH private key")
        if execute(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)])[0]:
            raise ValueError("could not generate runner SSH key")
    rc, public, _ = execute(["ssh-keygen", "-y", "-P", "", "-f", str(key)])
    if rc or not public.startswith("ssh-ed25519 "):
        raise ValueError("runner needs a usable Ed25519 key or preconfigured SSH access")
    public = " ".join(public.split()[:2])
    remote = """set -eu
test "$(hostname | cut -d. -f1)" = "$1" || exit 42
umask 077
mkdir -p "$HOME/.ssh"
file="$HOME/.ssh/authorized_keys"
touch "$file"
if ! grep -Fq "$2" "$file"; then
    printf '\\n%s\\n' "$2" >> "$file"
fi
"""
    # Only this SSH process receives the secret. The helper contains no credentials.
    with tempfile.TemporaryDirectory() as directory:
        helper = Path(directory) / "askpass"
        helper.write_text('#!/bin/sh\nprintf "%s\\n" "$KLJ_BOOTSTRAP_PASSWORD"\n')
        helper.chmod(0o700)
        env = dict(os.environ, SSH_ASKPASS=str(helper), SSH_ASKPASS_REQUIRE="force",
                   DISPLAY="klj", KLJ_BOOTSTRAP_PASSWORD=password)
        command = ["ssh", "-T", "-oStrictHostKeyChecking=yes", "-oBatchMode=no",
                   "-oPreferredAuthentications=password", "-oNumberOfPasswordPrompts=1",
                   "-oConnectTimeout=8", "-p", str(host.get("ansible_port", 22)),
                   host["ansible_user"] + "@" + host["ansible_host"],
                   "sh -s -- " + shlex.join([name, public])]
        result = subprocess.run(command, input=remote, text=True, capture_output=True,
                                env=env, timeout=30, start_new_session=True)
    if result.returncode == 42:
        raise ValueError("remote hostname mismatch during SSH setup")
    if result.returncode:
        raise ValueError("SSH setup failed; check host trust and password login")


def recover(inv, run=execute, allow=True, credentials=None):
    """Inspect the whole inventory before any writes. Retry checks after all repairs."""
    plans = {}
    before = audit(inv, run, plans)
    results = []
    if credentials and allow:
        user, password = credentials
        attempted = set()
        for tag, name, message in before:
            if tag != "FAIL" or not message.startswith("SSH/probe failed:") or "Permission denied (" not in message:
                continue
            host = inv["_meta"]["hostvars"][name]
            if any(t == "FAIL" and n in ("inventory", name) and m != message
                   for t, n, m in before):
                continue
            if host["ansible_user"] != user:
                results.append(("FAIL", name, "KLJ_SSH_USER must match the inventory login"))
                continue
            try:
                install_runner_key(name, host, password)
                attempted.add(name)
            except ValueError as exc:
                results.append(("FAIL", name, str(exc)))
            except (OSError, subprocess.TimeoutExpired):
                results.append(("FAIL", name, "SSH setup failed or timed out"))
        if attempted:
            plans = {}
            before = audit(inv, run, plans)
            for name in sorted(attempted):
                if not any(n == name and m.startswith("SSH/probe failed:") for _, n, m in before):
                    results.append(("FIXED", name, "verified runner SSH key access"))
    if plans and allow:
        cmd = ["ansible-playbook", "playbooks/recover.yml", "--limit", ",".join(sorted(plans)),
               "--extra-vars", json.dumps({"verified_uuids": plans})]
        rc, out, err = run(cmd, timeout=1200 * len(plans))
        for line in (out + err).splitlines():
            print("  recovery |", line)
        if rc:
            results.append(("FAIL", "recovery", "repair play failed or timed out; inspect failed groups in log"))
        after = audit(inv, run, {}, expected=plans)
        for tag, node, msg in before:
            if tag != "AUTO" or node not in plans or (tag, node, msg) in after:
                continue
            if not any(n == node and (t == "SKIP" or "identity changed" in m or "product UUID" in m)
                       for t, n, m in after):
                results.append(("FIXED", node, msg))
    else:
        after = before
    for tag, node, msg in after:
        if tag == "AUTO":
            if node in plans and allow:
                results.append(("FAIL", node, "still unresolved after repair: " + msg))
            else:
                results.append(("SKIP", node, "repair blocked: " + msg))
                if allow and not any(t == "FAIL" for t, _, _ in after):
                    results.append(("FAIL", node, "requires another repair pass: " + msg))
        else:
            results.append((tag, node, msg))
    return results


def runner_versions(settings, output):
    errors = []
    for key, pattern in (("runner_ansible_core", r"core ([0-9]+[.][0-9]+)"),
                         ("runner_python", r"python version = ([0-9]+[.][0-9]+)")):
        allowed = settings.get(key)
        match = re.search(pattern, output)
        if not isinstance(allowed, list) or not match or match[1] not in allowed:
            errors.append(("FAIL", "runner", f"{key} requires one of {allowed}, found "
                           + (match[1] if match else "unknown")))
    return errors


def main():
    entries = []
    user = os.environ.pop("KLJ_SSH_USER", "")
    password = os.environ.pop("KLJ_SSH_PASSWORD", "")
    credentials = (user, password) if user and password else None
    if bool(user) != bool(password):
        entries.append(("FAIL", "runner", "set both KLJ_SSH_USER and KLJ_SSH_PASSWORD"))
    for tool in ("ssh", "ansible", "ansible-playbook", "ansible-inventory"):
        if not shutil.which(tool):
            entries.append(("FAIL", "runner", "install " + tool))
    rc, data, err = execute(["ansible-inventory", "--playbook-dir", "playbooks", "--list"])
    try:
        inv = json.loads(data) if not rc else {}
        if not inv.get("_meta"):
            raise ValueError
    except (ValueError, AttributeError):
        entries.append(("FAIL", "inventory", "cannot load inventory; run ansible-inventory --graph"))
        inv = {}
    for play in ("site", "recover"):
        rc, _, err = execute(["ansible-playbook", f"playbooks/{play}.yml", "--syntax-check"])
        if rc:
            entries.append(("FAIL", "runner", play + " syntax check failed: " + err[:400]))
    if inv:
        _, output, _ = execute(["ansible", "--version"])
        settings = next(iter(inv["_meta"]["hostvars"].values()), {})
        entries.extend(runner_versions(settings, output))
        entries.extend(recover(inv, execute, allow=not any(t == "FAIL" for t, _, _ in entries),
                               credentials=credentials))
    unsafe = any((node == "inventory" and not msg.startswith("pod_cidr")) or
                 (status == "SKIP" and "destination" in msg)
                 for status, node, msg in entries)
    if inv and unsafe:
        entries.append(("SKIP", "runner", "privileged Ansible ping requires valid inventory destinations"))
    elif inv:
        rc, out, err = execute(["ansible", "kubernetes", "-b", "-m", "ping"], timeout=240)
        if rc:
            entries.append(("FAIL", "runner", "privileged Ansible ping failed; inspect the job log"))
            for line in (out + err).splitlines():
                print("  ansible |", line)
    count = sum(status == "FAIL" for status, _, _ in entries)
    lines = [f"{s:4}  {node}: {' '.join(msg.split())}" for s, node, msg in entries]
    lines.append(f"{count} blocker(s). FIXED = verified after repair. SKIP = blocked or unavailable.")
    print("\n".join(lines))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as report:
            report.write("## Kubernetes prerequisites\n\n" + "".join("    " + l + "\n" for l in lines))
    return int(count > 0)


if __name__ == "__main__":
    sys.exit(main())
