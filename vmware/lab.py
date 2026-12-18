"""Manage existing VMware Workstation guests locally on the Windows host."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
SETTING = (HERE / "workstation.vmx.inc").read_bytes().strip()
KEY = re.compile(rb'^[ \t]*vhv[.]enable[ \t]*=', re.I)


def configured(data):
    lines = data.splitlines(keepends=True)
    newline = b'\r\n' if b'\r\n' in data else b'\n'
    others = b''.join(line for line in lines if not KEY.match(line))
    if others and not others.endswith(b'\n'):
        others += newline
    return others + SETTING + newline


def enabled_off(data):
    matches = [line.strip().lower() for line in data.splitlines() if KEY.match(line)]
    return len(matches) == 1 and bool(re.fullmatch(
        rb'vhv[.]enable[ \t]*=[ \t]*"false"[ \t]*(?:#.*)?', matches[0]))


def read_vm(path):
    data = path.read_bytes()
    if not re.search(rb'(?im)^virtualHW[.]version\s*=', data):
        raise ValueError(f"Expected a plain-text VMX file: {path}")
    return data


def check_off(path, running):
    if path in running or list(path.parent.glob('*.lck')) or list(path.parent.glob('*.vmss')):
        raise RuntimeError(f"Shut down the guest fully and close its Workstation tab: {path}")


def configure(path):
    original = read_vm(path)
    if enabled_off(original):
        return
    backup = path.with_suffix(".vmx.before-klj.bak")
    with backup.open("xb") as stream:
        stream.write(original)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(configured(original))
    try:
        shutil.copymode(path, tmp)
        if path.read_bytes() != original:
            raise RuntimeError(f"VMX changed while editing {path}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def run(exe, *args):
    result = subprocess.run([exe, "-T", "ws", *args], capture_output=True,
                            text=True, timeout=120, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout or "vmrun failed")
    return result.stdout


def active(exe):
    lines = run(exe, "list").splitlines()
    paths = [Path(line.strip()).resolve() for line in lines[1:] if line.strip()]
    if not lines or not re.search(r'\b' + str(len(paths)) + r'\s*$', lines[0]):
        raise RuntimeError("Cannot verify running VM list")
    return set(paths)


def manage(config, action):
    exe = str(Path(config["vmrun"]).resolve(strict=True))
    nodes = {name: Path(p).resolve(strict=True) for name, p in config["nodes"].items()}
    if not nodes or len(set(nodes.values())) != len(nodes) or any(
            p.suffix.lower() != ".vmx" or not p.is_file() for p in nodes.values()):
        raise ValueError("Provide unique .vmx paths")
    running = active(exe)
    for name, path in nodes.items():
        data = read_vm(path)
        off = enabled_off(data)
        if action == "configure" and re.search(rb'(?im)^[ \t]*encryption[.]', data):
            raise ValueError(f"Encrypted VMX: configure manually in Workstation: {path}")
        print(name, "running" if path in running else "not running",
              "nested VT disabled" if off else "check nested VT setting")
        if action == "configure":
            check_off(path, running)
            if not off and path.with_suffix(".vmx.before-klj.bak").exists():
                raise RuntimeError(f"Existing backup for {path}. Review before configuring.")
        if action == "start" and not off:
            raise RuntimeError("Run configure with all nodes shut down first")
        if action == "start" and path not in running:
            check_off(path, running)
    if action == "status":
        return
    order = list(nodes.values())
    for path in (reversed(order) if action == "stop" else order):
        running = active(exe)
        if action == "configure":
            check_off(path, running)
            configure(path)
            continue
        start = action == "start"
        if (path in running) == start:
            continue
        if start:
            check_off(path, running)
            if not enabled_off(read_vm(path)):
                raise RuntimeError(f"Nested virtualization setting changed: {path}")
        run(exe, action, str(path), "nogui" if start else "soft")
        for _ in range(60):
            if (path in active(exe)) == start:
                break
            time.sleep(2)
        else:
            raise RuntimeError(f"Power state did not change for {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "configure", "start", "stop"])
    parser.add_argument("--config", type=Path, default=HERE / "lab.json")
    args = parser.parse_args()
    try:
        manage(json.loads(args.config.read_text(encoding="utf-8-sig")), args.action)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
