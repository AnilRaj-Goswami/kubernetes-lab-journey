#!/bin/sh
# Read-only guest checks. Run over SSH even when Python or become is broken.
export LC_ALL=C
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
fail() { printf 'FAIL %s\n' "$*"; }
unsafe() { fail "$*"; printf 'UNSAFE\n'; }
note() { printf 'AUTO %s\n' "$*"; }
profile=$1 name=$2 address=$3 method=$4 python=$5 cpus=$6 memory=$7 disk=$8
. /etc/os-release
printf 'INFO %s %s %s\n' "$ID" "$VERSION_ID" "$(uname -m)"
case "$profile:$ID:$VERSION_ID" in
    ubuntu2604:ubuntu:26.04|ubuntu2404:ubuntu:24.04) ;;
    *) unsafe "expected $profile, found $ID $VERSION_ID" ;;
esac
[ "$(uname -m)" = x86_64 ] || unsafe "requires x86_64 guest and OS image"
[ "$(hostname | cut -d. -f1)" = "$name" ] || unsafe "short hostname must match $name"
ip -4 addr show | awk '$1=="inet"{split($2,a,"/"); print a[1]}' | grep -Fxq "$address" ||
    unsafe "inventory address $address missing on guest"
ip route show | grep -q '^default ' || fail "no default route"
grep -Eq '^[[:space:]]*nameserver' /etc/resolv.conf || fail "no DNS nameserver"
[ "$(grep -c '^processor' /proc/cpuinfo)" -ge "$cpus" ] || fail "need $cpus vCPUs"
awk -v m="$memory" '/^MemTotal:/{ok=$2>=m*1024} END{exit !ok}' /proc/meminfo ||
    fail "need $memory MiB usable memory"
df -Pk / | awk -v g="$disk" 'NR==2{ok=$2>=g*1048576} END{exit !ok}' ||
    fail "need $disk GiB root filesystem"
if [ "$python" = /usr/bin/python3 ] && [ ! -e "$python" ]; then
    note "install Python 3 at $python"
elif ! "$python" -c 'import sys; sys.exit(sys.version_info < (3,8))' 2>/dev/null; then
    unsafe "install Python 3 at $python (or change ansible_python_interpreter)"
fi
if ! command -v "$method" >/dev/null; then
    unsafe "install $method or correct ansible_become_method"
elif [ "$("$method" -n id -u 2>/dev/null)" != 0 ]; then
    unsafe "$method needs noninteractive root access for this login"
else
    uuid=$("$method" -n cat /sys/class/dmi/id/product_uuid 2>/dev/null)
    if [ -n "$uuid" ]; then printf 'UUID %s\n' "$uuid"; else unsafe "cannot read VM product UUID"; fi
fi
if ! awk 'NR>1{exit 1}' /proc/swaps || grep -Eq '^[[:space:]]*[^#[:space:]][^[:space:]]*[[:space:]]+[^[:space:]]+[[:space:]]+swap([[:space:]]|$)' /etc/fstab; then
    note "disable swap"
fi
[ "$(cat /proc/sys/net/ipv4/ip_forward)" = 1 ] || note "enable IPv4 forwarding"
for module in overlay br_netfilter vxlan; do
    [ -d "/sys/module/$module" ] || note "load kernel module $module"
done
for key in bridge-nf-call-iptables bridge-nf-call-ip6tables; do
    [ "$(cat "/proc/sys/net/bridge/$key" 2>/dev/null)" = 1 ] || note "enable $key"
done
if [ "$profile" = ubuntu2404 ] || [ "$profile" = ubuntu2604 ]; then
    for config in /etc/cni/net.d/*.conflist /etc/cni/net.d/*.conf; do
        [ -f "$config" ] || continue
        [ "$config" = /etc/cni/net.d/10-flannel.conflist ] || unsafe "existing CNI config $config, use fresh Ubuntu guests"
    done
fi
if [ "$ID" = ubuntu ]; then
    for tool in apt-get dpkg systemctl getent; do
        command -v "$tool" >/dev/null || fail "missing $tool"
    done
    [ -d /run/systemd/system ] || fail "systemd is not running"
    [ "$(dpkg --print-architecture)" = amd64 ] || unsafe "install amd64 userland"
    for dep in ca-certificates curl gpg conntrack iptables kmod python3-apt; do
        dpkg-query -W -f='${Status}' "$dep" 2>/dev/null | grep -q 'ok installed$' || note "install $dep"
    done
    for host in pkgs.k8s.io download.docker.com; do
        getent ahostsv4 "$host" >/dev/null || fail "DNS lookup failed for $host"
    done
fi
printf 'DONE\n'
