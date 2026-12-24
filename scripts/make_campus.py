#!/usr/bin/env python3
"""Writes the gateway configuration of every campus for a deployment on real hardware (docs/DISTRIBUTED_DEPLOYMENT.md).

usage: make_campus.py config/campus.yaml out/      Needs only public keys; private keys stay on each gateway."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yaml
from dreambed.common import *
from dreambed.topo import vx, vx_ip, wgdev


def gateway(cfg, C, s):
    i = sid(cfg, s); o = ["#!/usr/bin/env bash", f"# DREAM gateway {s}. Generated; run as root. Re-running rebuilds the tunnels.", "set -euo pipefail",
        f"ip addr replace {gw_ip(cfg, s)}/16 dev {C[s]['lan_if']}", "sysctl -qw net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.default.rp_filter=0"]
    for u, U in cfg["underlays"].items():
        if u not in C[s]: continue
        k, w = U["id"], wgdev(u, s); rate = C[s][u]["mbit"] * cfg["shaped_fraction"][u] * 1000
        o += [f"\n# underlay {u}", f"ip link del {w} 2>/dev/null || true", f"ip link add {w} type wireguard", f"wg set {w} listen-port 5182{k} private-key /etc/wireguard/{u}.key"]
        for r in C:
            if r != s and u in C[r]: o.append(f"wg set {w} peer {C[r][u]['pub']} endpoint {C[r][u]['ip']}:5182{k} allowed-ips 172.16.{k}.{sid(cfg, r)}/32 persistent-keepalive 25")
        o.append(f"ip addr add 172.16.{k}.{i}/24 dev {w}; ip link set {w} mtu 1420 up")
        for r in C:
            if r == s or u not in C[r]: continue
            a, b = sorted((i, sid(cfg, r))); v = vx(cfg, u, r)
            o += [f"ip link del {v} 2>/dev/null || true", f"ip link add {v} type vxlan id {k}{a}{b} local 172.16.{k}.{i} remote 172.16.{k}.{sid(cfg, r)} dstport 4789 tos inherit ttl 64 dev {w}", f"ip link set {v} mtu 1370 up; ip addr add {vx_ip(cfg, u, s, r)} peer {vx_ip(cfg, u, r, s)} dev {v}"]
        o += [f"tc qdisc replace dev {w} root handle 1: htb default 40", f"tc class replace dev {w} parent 1: classid 1:1 htb rate {rate:.0f}kbit burst 32k"]
        for n, sl in cfg["slices"].items(): c = sl["id"] * 10; o += [f"tc class replace dev {w} parent 1:1 classid 1:{c} htb rate {sl['share'] * rate:.0f}kbit ceil {rate:.0f}kbit prio {sl['prio']}", f"tc filter add dev {w} parent 1: protocol ip prio {sl['id']} u32 match ip tos {sl['dscp'] << 2:#x} 0xfc flowid 1:{c}"]
    o.append("\n# slice routing tables")
    for n, sl in cfg["slices"].items(): m = sl["id"]; o += [f"iptables -t mangle -C PREROUTING -m dscp --dscp {sl['dscp']} -j MARK --set-mark {m} 2>/dev/null || iptables -t mangle -A PREROUTING -m dscp --dscp {sl['dscp']} -j MARK --set-mark {m}", f"ip rule del fwmark {m} 2>/dev/null || true; ip rule add fwmark {m} table {100 + m} priority {100 + m}"]
    o += ["\n# outsiders may reach the tunnel ports only", "iptables -N DREAM-IN 2>/dev/null || iptables -F DREAM-IN"] + [f"iptables -A DREAM-IN -i {C[s][u]['dev']} -p udp --dport 5182{U['id']} -j ACCEPT" for u, U in cfg["underlays"].items() if u in C[s]] + ["iptables -C INPUT -j DREAM-IN 2>/dev/null || iptables -I INPUT -j DREAM-IN"]
    return "\n".join(o) + "\n"


def unit(desc, mod, arg, env=""): return f"[Unit]\nDescription=DREAM {desc}\nAfter=network-online.target\nWants=network-online.target\n\n[Service]\nWorkingDirectory=/opt/dreambed\nEnvironment=PYTHONPATH=/opt/dreambed PYTHONUNBUFFERED=1 {env}\nExecStart=/opt/dreambed/.venv/bin/python -m dreambed.{mod} {arg}\nRestart=always\nRestartSec=2\n\n[Install]\nWantedBy=multi-user.target\n"


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    cfg, C = load(), yaml.safe_load(open(sys.argv[1]))["campuses"]
    for s in C:
        d = f"{sys.argv[2]}/{s}"; os.makedirs(d, exist_ok=True); f = f"{d}/gateway-up.sh"; open(f, "w").write(gateway(cfg, C, s)); os.chmod(f, 0o755)
        for n, m, a, e in (("pathd", "pathd", s, ""), ("sdnd", "sdnd", "", f"DREAMBED_SITE={s}"), ("ledger", "ledger", s, ""), ("edged", "edged", s, "")): open(f"{d}/dream-{n}.service", "w").write(unit(f"{n} {s}", m, a, e))
    print(f"wrote {len(C)} campus folders to {sys.argv[2]}")
