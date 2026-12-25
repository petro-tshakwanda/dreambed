"""Builds and removes the emulated New Mexico network.

  device/edge/HMI/cloud netns -- OVS bridge per campus (OpenFlow 1.3) -- gateway netns
  gateway: WireGuard interface per underlay, VXLAN tunnel per (peer, underlay), HTB slice scheduler on WireGuard egress
  gateway -- dreamlink access link -- underlay hub netns (GigaPoP or satellite ground segment)
"""
import os, signal, subprocess, sys, time
from .common import *

FRR = "/usr/lib/frr"


def ns(n, cmd): return f"ip netns exec {n} {cmd}"
def wgdev(u, s): return f"wg{u}{s}"
def vx(cfg, u, p): return f"vx{cfg['underlays'][u]['id']}{p}"
def vx_ip(cfg, u, a, b): return f"172.2{cfg['underlays'][u]['id']}.{sid(cfg, a)}.{sid(cfg, b)}"


def spawn(cfg, name, cmd, netns=None, env=None):
    """Start a background process, log to <runtime>/log/<name>.log and record its pid."""
    d = run_dir(cfg); os.makedirs(f"{d}/log", exist_ok=True); os.makedirs(f"{d}/pid", exist_ok=True)
    if netns: cmd = ["ip", "netns", "exec", netns] + cmd
    p = subprocess.Popen(cmd, stdout=open(f"{d}/log/{name}.log", "a"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True, cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT, "PYTHONUNBUFFERED": "1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", **(env or {})})
    open(f"{d}/pid/{name}", "w").write(str(p.pid)); return p


def stop(cfg, name, sig=signal.SIGKILL):
    f = f"{cfg['runtime_dir']}/pid/{name}"
    if not os.path.exists(f): return
    try: os.killpg(int(open(f).read()), sig)
    except (ProcessLookupError, ValueError): pass
    os.unlink(f)


def free_port(p):
    """First free TCP port from p on. The controllers live on the host, where other software may own ports such as 6653 (OpenFlow)."""
    for q in range(p, p + 10):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try: s.bind(("127.0.0.1", q)); return q
            except OSError: pass
    raise RuntimeError(f"no free TCP port between {p} and {p + 9}")


def ensure_ovs(cfg):
    if subprocess.run("ovs-vsctl --timeout=3 show", shell=True, capture_output=True).returncode == 0: return
    os.makedirs("/var/run/openvswitch", exist_ok=True); os.makedirs("/etc/openvswitch", exist_ok=True)
    if not os.path.exists("/etc/openvswitch/conf.db"):
        sh("ovsdb-tool create /etc/openvswitch/conf.db /usr/share/openvswitch/vswitch.ovsschema")
    sh("ovsdb-server --remote=punix:/var/run/openvswitch/db.sock --pidfile --detach --log-file=/dev/null")
    sh("ovs-vsctl --no-wait init"); sh("ovs-vswitchd --pidfile --detach --log-file=/dev/null")


def port(cfg, site, netns, dev, ip, of):
    """veth between the campus bridge and a namespace. OpenFlow port numbers are fixed so that policy can name hosts."""
    h = f"v{sid(cfg, site)}-{of}"
    sh(f"ip netns add {netns}", check=False)
    sh(f"ip link add {h} type veth peer name {dev} netns {netns}")
    sh(f"ip link set {h} up; ethtool -K {h} tx off gso off tso off >/dev/null; ovs-vsctl add-port br-{site} {h} -- set interface {h} ofport_request={of}")
    sh(ns(netns, f"sh -c 'ip link set lo up; ip link set {dev} up; ip addr add {ip}/16 dev {dev}; ethtool -K {dev} tx off gso off tso off >/dev/null'"))


def hosts(cfg, s):
    """All LAN attachments of a campus: (netns, ip, openflow port, role)."""
    i = sid(cfg, s); r = [(f"gw-{s}", gw_ip(cfg, s), 1, "gw"), (f"edge-{s}", edge_ip(cfg, s), 10, "edge"), (f"hmi-{s}", hmi_ip(cfg, s), 30, "hmi")]
    if s == cfg["cloud_site"]: r.append(("cloud", cloud_ip(cfg), 20, "cloud"))
    r += [(f"d-{d['name']}", dev_ip(cfg, s, d), 100 + d["n"], "device") for d in cfg["devices"].get(s, [])]
    return r + [(f"rogue-{s}", f"10.{i}.9.9", 99, "rogue")]


def up(cfg, qos="htb"):
    down(cfg); d = run_dir(cfg); ensure_ovs(cfg)
    binp = f"{ROOT}/src/dreamlink/dreamlink"
    if not os.path.exists(binp): sh(f"gcc -O2 -o {binp} {binp}.c")
    S, U = sites(cfg), cfg["underlays"]
    # ---- campus LANs
    for s in S:
        c = free_port(26650 + 10 * sid(cfg, s)); open(f"{d}/ofp-{s}", "w").write(str(c))      # the controller reads its port from this file
        sh(f"ovs-vsctl --may-exist add-br br-{s} -- set bridge br-{s} datapath_type=netdev protocols=OpenFlow13 fail_mode=secure "
           f"other-config:datapath-id={sid(cfg, s):016x} -- set-controller br-{s} tcp:127.0.0.1:{c} -- set controller br-{s} inactivity_probe=5000 max_backoff=1000")
        for n, ip, of, role in hosts(cfg, s):
            port(cfg, s, n, "lan", ip, of)
            if role != "gw": sh(ns(n, f"ip route add default via {gw_ip(cfg, s)}"))
        sh(ns(f"gw-{s}", "sysctl -qw net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.default.rp_filter=0 net.ipv4.conf.all.send_redirects=0 net.ipv4.conf.lan.send_redirects=0"))
    # ---- underlays
    links = [f"{s}-{u}:t{sid(cfg, s)}{U[u]['id']}a:t{sid(cfg, s)}{U[u]['id']}b" for u in U for s in S]
    p = spawn(cfg, "dreamlink", [binp, f"{d}/dreamlink.sock"] + links); time.sleep(0.4)
    if p.poll() is not None: raise RuntimeError(open(f"{d}/log/dreamlink.log").read())
    for u in U:
        core = f"u-{U[u]['hub']['name']}"; k = U[u]["id"]
        sh(f"ip netns add {core}"); sh(ns(core, "sh -c 'ip link set lo up; sysctl -qw net.ipv4.ip_forward=1'"))
        for s in S:
            i = sid(cfg, s); a, b = f"t{i}{k}a", f"t{i}{k}b"; net = f"100.64.{k}.{4 * i}"; base = 4 * i
            sh(f"ip link set {a} netns gw-{s}; ip link set {b} netns {core}")
            sh(ns(f"gw-{s}", f"sh -c 'ip link set {a} name wan{k}; ip link set wan{k} up; ip addr add 100.64.{k}.{base + 2}/30 dev wan{k}; ip route add 100.64.{k}.0/24 via 100.64.{k}.{base + 1}'"))
            sh(ns(core, f"sh -c 'ip link set {b} up; ip addr add 100.64.{k}.{base + 1}/30 dev {b}'"))
            q = link_params(cfg, u, s); link_ctl(cfg, f"set {s}-{u} both " + " ".join(f"{a}={v}" for a, v in q.items()))
    # ---- WireGuard: one key pair per campus and underlay
    keys = {}
    for s in S:
        for u in U:
            pk = sh("wg genkey").strip(); keys[s, u] = (pk, sh("wg pubkey", input=pk).strip())
    for s in S:
        g = f"gw-{s}"; i = sid(cfg, s)
        for u in U:
            k = U[u]["id"]; w = wgdev(u, s)
            conf = f"[Interface]\nPrivateKey={keys[s, u][0]}\nListenPort=5182{k}\n"
            for r in S:
                if r != s: conf += f"[Peer]\nPublicKey={keys[r, u][1]}\nEndpoint=100.64.{k}.{4 * sid(cfg, r) + 2}:5182{k}\nAllowedIPs=172.16.{k}.{sid(cfg, r)}/32\n"
            cf = f"{d}/{w}.conf"; open(os.open(cf, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w").write(conf)
            for attempt in range(3):                              # a killed predecessor can leave its control socket behind
                stop(cfg, f"wg-{s}-{u}"); sh(f"rm -f /var/run/wireguard/{w}.sock")
                spawn(cfg, f"wg-{s}-{u}", ["wireguard-go", "-f", w], netns=g, env={"WG_PROCESS_FOREGROUND": "1", "LOG_LEVEL": "error"})
                for _ in range(40):
                    time.sleep(0.05)
                    if subprocess.run(ns(g, f"wg setconf {w} {cf}"), shell=True, capture_output=True).returncode == 0: break
                else: continue
                break
            else: raise RuntimeError(f"WireGuard {w} did not start, see {d}/log/wg-{s}-{u}.log")
            sh(ns(g, f"sh -c 'ip addr add 172.16.{k}.{i}/24 dev {w}; ip link set {w} mtu 1420 up'"))
            for r in S:
                if r == s: continue
                a, b = sorted((i, sid(cfg, r))); v = vx(cfg, u, r)
                sh(ns(g, f"sh -c 'ip link add {v} type vxlan id {k}{a}{b} local 172.16.{k}.{i} remote 172.16.{k}.{sid(cfg, r)} dstport 4789 tos inherit ttl 64 dev {w}; "
                         f"ip link set {v} mtu 1370 up; ip addr add {vx_ip(cfg, u, s, r)} peer {vx_ip(cfg, u, r, s)} dev {v}'"))
            if qos == "htb": shape(cfg, s, u)
        # every slice has its own routing table, selected by the DSCP of the inner packet
        for n, sl in cfg["slices"].items():
            m = sl["id"]; sh(ns(g, f"iptables -t mangle -A PREROUTING -m dscp --dscp {sl['dscp']} -j MARK --set-mark {m}")); sh(ns(g, f"ip rule add fwmark {m} table {100 + m} priority {100 + m}"))
    interconnect(cfg)


def shape(cfg, s, u, shares=None):
    """HTB on the WireGuard device. It classifies the VXLAN header's TOS, which the outer (public) header does not reveal."""
    w = wgdev(u, s); rate = link_params(cfg, u, s)["rate_mbit"] * cfg["shaped_fraction"][u] * 1000; g = f"gw-{s}"
    sh(ns(g, f"tc qdisc del dev {w} root"), check=False)
    b = [f"qdisc add dev {w} root handle 1: htb default 40", f"class add dev {w} parent 1: classid 1:1 htb rate {rate:.0f}kbit ceil {rate:.0f}kbit burst 6k cburst 6k"]
    for n, sl in cfg["slices"].items():
        c = sl["id"] * 10; r = (shares or {}).get(n, sl["share"]) * rate
        b += [f"class add dev {w} parent 1:1 classid 1:{c} htb rate {r:.0f}kbit ceil {rate * sl['ceil']:.0f}kbit prio {sl['prio']} burst 6k cburst 6k quantum 3000",
              f"qdisc add dev {w} parent 1:{c} handle {c}: pfifo limit {60 if n == 'control' else 200}",
              f"filter add dev {w} parent 1: protocol ip prio {sl['id']} u32 match ip tos {sl['dscp'] << 2:#x} 0xfc flowid 1:{c}"]
    sh(["ip", "netns", "exec", g, "tc", "-batch", "-"], input="\n".join(b) + "\n")


def reshape(cfg, s, u, shares):
    """Change slice shares of a running gateway without touching queues (used by the slice controller)."""
    w = wgdev(u, s); rate = link_params(cfg, u, s)["rate_mbit"] * cfg["shaped_fraction"][u] * 1000
    b = [f"class change dev {w} parent 1:1 classid 1:{sl['id'] * 10} htb rate {shares[n] * rate:.0f}kbit ceil {rate * sl['ceil']:.0f}kbit prio {sl['prio']} burst 6k cburst 6k quantum 3000" for n, sl in cfg["slices"].items()]
    sh(["ip", "netns", "exec", f"gw-{s}", "tc", "-batch", "-"], input="\n".join(b) + "\n")


def interconnect(cfg):
    """Program inter-campus reachability with the selected design."""
    m = cfg["fabric"]["mode"]; S = sites(cfg); hub = cfg["cloud_site"]
    if m in ("hub", "mesh"):
        for s in S:
            for r in S:
                if r == s: continue
                nh = r if m == "mesh" or s == hub or r == hub else hub
                sh(ns(f"gw-{s}", f"ip route replace {lan(cfg, r)} via {vx_ip(cfg, 're', nh, s)}"))
    elif m in ("ospf", "ospf-bfd", "ospf-tuned"):
        bfd = m != "ospf"; pr = cfg["fabric"]
        for s in S:
            n = f"{s}{m[-3:]}"; cd = f"/etc/frr/{n}"; vd = f"/var/run/frr/{n}"; os.makedirs(cd, exist_ok=True); os.makedirs(vd, exist_ok=True)
            c = "\n".join(f"interface {vx(cfg, u, r)}\n ip ospf network point-to-point\n ip ospf area 0\n ip ospf cost {10 if u == 're' else 100}\n" + (" ip ospf bfd\n" if bfd else "") + (" ip ospf hello-interval 1\n ip ospf dead-interval 4\n" if m == "ospf-tuned" else "") + "!" for u in cfg["underlays"] for r in S if r != s)
            c += f"\ninterface lan\n ip ospf area 0\n ip ospf passive\n!\nrouter ospf\n ospf router-id 10.{sid(cfg, s)}.0.1\n" + (" timers throttle spf 0 50 500\n timers throttle lsa all 50\n timers lsa min-arrival 25\n" if m == "ospf-tuned" else "") + "!\n"
            if bfd: c += "bfd\n" + "".join(f" peer {vx_ip(cfg, u, r, s)} interface {vx(cfg, u, r)}\n  detect-multiplier {pr['dead_probes']}\n  receive-interval {pr['probe_ms']}\n  transmit-interval {pr['probe_ms']}\n exit\n" for u in cfg["underlays"] for r in S if r != s) + "!\n"
            open(f"{cd}/frr.conf", "w").write(c); sh(f"chown -R frr:frr {cd} {vd}")
            for dm in ["zebra"] + (["bfdd"] if bfd else []) + ["ospfd"]:
                sh(ns(f"gw-{s}", f"{FRR}/{dm} -d -N {n} -f {cd}/frr.conf -i {vd}/{dm}.pid"))
    elif m == "dream":
        for s in S: spawn(cfg, f"pathd-{s}", [sys.executable, "-m", "dreambed.pathd", s], netns=f"gw-{s}")
    elif m != "none": raise ValueError(f"fabric.mode {m}")


def down(cfg):
    d = cfg["runtime_dir"]
    if os.path.isdir(f"{d}/pid"):
        for n in os.listdir(f"{d}/pid"): stop(cfg, n)
    for s in sites(cfg):
        for sfx in ("spf", "bfd", "ned"):
            vd = f"/var/run/frr/{s}{sfx}"
            if os.path.isdir(vd):
                for f in os.listdir(vd):
                    if f.endswith(".pid"):
                        try: os.kill(int(open(f"{vd}/{f}").read()), signal.SIGKILL)
                        except (ProcessLookupError, ValueError): pass
                sh(f"rm -rf {vd}")
        for h in sh("ovs-vsctl --timeout=3 list-ports br-" + s, check=False).split(): sh(f"ip link del {h}", check=False)
        sh(f"ovs-vsctl --timeout=5 --if-exists del-br br-{s}", check=False)
        for n, *_ in hosts(cfg, s): sh(f"ip netns del {n}", check=False)
    for u in cfg["underlays"].values(): sh(f"ip netns del u-{u['hub']['name']}", check=False)
    sh(f"rm -rf {d}")
