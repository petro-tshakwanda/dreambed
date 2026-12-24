#!/usr/bin/env bash
# Prepares an Ubuntu 24.04 host. Run as root from the repository folder.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")/.."
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q gcc python3-venv iproute2 iputils-ping iptables ethtool tcpdump iperf3 openvswitch-switch wireguard-tools wireguard-go mosquitto mosquitto-clients frr
systemctl disable --now mosquitto frr 2>/dev/null || true        # the testbed starts its own instances inside namespaces
modprobe -a tun vxlan 2>/dev/null || true
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -e ".[test]"
gcc -O2 -Wall -o src/dreamlink/dreamlink src/dreamlink/dreamlink.c
for m in "ip netns add dbtest && ip netns del dbtest" "ip link add dbv type veth peer name dbw && ip link del dbv" "ip link add dbx type vxlan id 9 dstport 4789 dev lo && ip link del dbx"; do sh -c "$m" || { echo "kernel feature missing: $m"; exit 1; }; done
[ -n "${SUDO_USER:-}" ] && chown -R "$SUDO_USER" .venv src/dreamlink/dreamlink dreambed.egg-info 2>/dev/null || true
echo "ready: source .venv/bin/activate && sudo -E env PATH=\$PATH dreambed up"
