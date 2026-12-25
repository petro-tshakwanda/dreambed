#!/usr/bin/env bash
# Checks whether this computer can run the experiments. Changes nothing that lasts. Usage: sudo scripts/preflight.sh
cd "$(dirname "$0")/.."; [ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
bad=0; ok(){ echo "  ok    $*"; }; warn(){ echo "  WARN  $*"; }; fail(){ echo "  FAIL  $*"; bad=1; }
echo "System"; . /etc/os-release; [ "$VERSION_ID" = 24.04 ] && ok "$PRETTY_NAME, kernel $(uname -r)" || warn "$PRETTY_NAME: only Ubuntu 24.04 was tested"
[ "$(nproc)" -ge 2 ] && ok "$(nproc) logical processors" || fail "at least 2 processors are needed"
m=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo); [ "$m" -ge 4 ] && ok "$m GiB of memory available" || fail "only $m GiB of memory available, 4 needed"
for d in / "$PWD"; do g=$(df -BG --output=avail "$d" | tail -1 | tr -dc 0-9); [ "$g" -ge 3 ] && ok "$g GiB free for $d" || fail "only $g GiB free for $d, 3 needed"; done
l=$(cut -d' ' -f1 /proc/loadavg); awk -v l="$l" -v n="$(nproc)" 'BEGIN{exit !(l < n/4+1)}' && ok "load average $l" || warn "load average $l: close other programs, latencies will suffer"
a=$(cat /sys/class/power_supply/*/online 2>/dev/null | sort -r | head -1); [ "${a:-1}" = 1 ] && ok "mains power" || warn "running on battery: plug in the charger"
command -v powerprofilesctl >/dev/null && { p=$(powerprofilesctl get 2>/dev/null); [ "$p" = performance ] && ok "power profile performance" || warn "power profile '$p': run  powerprofilesctl set performance"; }
echo "Kernel"; for k in tun veth vxlan sch_htb cls_u32 xt_dscp xt_mark; do modprobe -q $k 2>/dev/null || grep -qE "/$k\.ko" /lib/modules/$(uname -r)/modules.builtin 2>/dev/null && ok "$k" || warn "$k: not loadable by name (harmless if the self-test of the next step succeeds)"; done
[ -c /dev/net/tun ] && ok "/dev/net/tun" || fail "/dev/net/tun is missing"
echo "Name conflicts (the testbed lives in its own namespaces; only these names must be free)"
[ -d /run/dreambed ] && warn "a testbed is running or was left behind: sudo -E env PATH=\$PATH dreambed down"
c=0; if [ ! -d /run/dreambed ]; then
  for i in br-unm br-nmsu br-nmt br-ntu; do ip link show $i >/dev/null 2>&1 && { fail "interface $i exists already"; c=1; }; done
  for n in cloud u-abqg u-leo gw-unm edge-unm hmi-unm; do ip netns list 2>/dev/null | grep -qw -- "$n" && { fail "network namespace $n exists already"; c=1; }; done; [ $c = 0 ] && ok "no conflicts"; fi
echo "Services already on this computer (left alone)"; s=0
for p in mosquitto frr openvswitch-switch docker libvirtd; do systemctl is-active -q $p 2>/dev/null && { echo "        $p is running"; s=1; }; done; [ $s = 0 ] && echo "        none of interest"
[ $bad = 0 ] && echo "Preflight passed." || { echo "Preflight failed: fix the lines marked FAIL."; exit 1; }
