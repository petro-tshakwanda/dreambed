"""dreambed command line. Run as root on the emulation host:

  dreambed train                 train the quality-control model (once)
  dreambed up [--net-only]       build the four-campus network and start every service and device
  dreambed status                health of campuses, paths, ledger, twins
  dreambed order [--finish] [--metal] [--n N] [--site S]   place orders and wait for them
  dreambed fault <link|printer|host> ...    inject a fault, see 'dreambed fault -h'
  dreambed trace <job>           provenance of a job from every campus ledger
  dreambed export <dir>          cyber-physical event graph (nodes.csv, edges.csv) from the logs of the running testbed
  dreambed down
"""
import argparse, json, os, socket, sys, time
import numpy as np
from .common import *
from . import identity, ledger, process as pr, qc, topo
from .devices.base import secret
from .sdnd import ask

PY = sys.executable
PORT = dict(printer=5000, cnc=7878, plc=502, lpbf=4840, robot=5000, cmm=8080)


def broker(cfg, s, acl=True):
    d = f"{cfg['runtime_dir']}/mq-{s}"; os.makedirs(d, exist_ok=True); open(f"{cfg['runtime_dir']}/secrets/broker-{s}", "w").write(os.urandom(12).hex())
    users = {"edge": secret(cfg, f"broker-{s}"), **{x["name"]: secret(cfg, x["name"]) for x in cfg["devices"].get(s, [])}}
    open(f"{d}/pw", "w").write("".join(f"{u}:{p}\n" for u, p in users.items())); sh(f"mosquitto_passwd -U {d}/pw")
    open(f"{d}/acl", "w").write("user edge\ntopic readwrite dream/#\n" + "".join(f"user {x['name']}\ntopic write dream/{s}/{x['name']}/telemetry\ntopic read dream/{s}/{x['name']}/order\n" for x in cfg["devices"].get(s, [])))
    open(f"{d}/m.conf", "w").write(f"user root\nlistener 1883 {edge_ip(cfg, s)}\nallow_anonymous false\npassword_file {d}/pw\n" + (f"acl_file {d}/acl\n" if acl else "") + "persistence false\nlog_type error\nset_tcp_nodelay true\n"); sh(f"chmod 700 {d}; chmod 600 {d}/pw {d}/acl")
    topo.spawn(cfg, f"mqtt-{s}", ["mosquitto", "-c", f"{d}/m.conf"], netns=f"edge-{s}")


def svc(cfg, name, mod, *a, netns=None, env=None): return topo.spawn(cfg, name, [PY, "-m", f"dreambed.{mod}", *a], netns=netns, env=env)


def wait_for(f, t=60, what="", logfile=None):
    end = time.time() + t
    while time.time() < end:
        try:
            if f(): return
        except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError): pass
        time.sleep(.25)
    if logfile and os.path.exists(logfile): print(f"last lines of {logfile}:\n" + "".join(open(logfile, errors="replace").readlines()[-15:]), file=sys.stderr)
    raise TimeoutError(f"{what} not ready after {t} s; see the logs in the runtime directory")


class in_ns:
    """Run a block of this process inside a network namespace, e.g. to call a campus API as a host of that campus."""
    def __init__(s, n): s.n = n
    def __enter__(s): s.o = os.open("/proc/thread-self/ns/net", os.O_RDONLY); f = os.open(f"/run/netns/{s.n}", os.O_RDONLY); os.setns(f, os.CLONE_NEWNET); os.close(f)
    def __exit__(s, *a): os.setns(s.o, os.CLONE_NEWNET); os.close(s.o)


def start(cfg, net_only=False, ledgers=True, devices=True, qos="htb", env=None):
    topo.up(cfg, qos); identity.provision(cfg); env = env or {}
    for s in sites(cfg): svc(cfg, f"sdn-{s}", "sdnd", env={"DREAMBED_SITE": s, **env})
    for s in sites(cfg): wait_for(lambda: ask(cfg, s, op="ping")["ok"], 30, f"SDN {s}", f"{cfg['runtime_dir']}/log/sdn-{s}.log")
    if cfg["fabric"]["mode"] == "dream": wait_for(lambda: all(len([w for w in json.load(open(f"{cfg['runtime_dir']}/path-{s}.json"))["routes"].values() if w]) == 12 for s in sites(cfg)), 30, "paths")
    if net_only: return
    if ledgers:
        for s in sites(cfg): svc(cfg, f"ledger-{s}", "ledger", s, netns=f"edge-{s}", env=env)
        with in_ns("cloud"): [wait_for(lambda: len(ledger.call(cfg, s, "status", timeout=2)["peers"]) == 3, 30, f"ledger {s}") for s in [cfg["cloud_site"]]]
    if not devices: return
    for s in sites(cfg): broker(cfg, s, env.get("DREAMBED_DEFENCE", "on") == "on")
    svc(cfg, "cloud", "cloudd", netns="cloud", env=env); time.sleep(.5)
    for s in sites(cfg): svc(cfg, f"edge-{s}", "edged", s, netns=f"edge-{s}", env=env)
    for s, ds in cfg["devices"].items():
        for d in ds:
            if d.get("adapter"): continue                       # physical machine: nothing to emulate
            m = "devices.printer" if d["kind"] == "printer" else "devices.sensors" if d["kind"] in ("camera", "power", "env") else "devices.machines"; svc(cfg, f"dev-{d['name']}", m, d["name"], d["kind"], netns=f"d-{d['name']}", env=env)
    n = sum(map(len, cfg["devices"].values()))
    with in_ns("cloud"): wait_for(lambda: len(http("GET", cloud_ip(cfg), 9000, "/twins")[1]) >= n, 90, "device twins")
    for s, ds in cfg["devices"].items():                        # readiness probe: every machine must accept its edge's connection
        with in_ns(f"edge-{s}"):
            for d in ds:
                if PORT.get(d["kind"]) and not d.get("adapter"): wait_for(lambda: socket.create_connection((dev_ip(cfg, s, d), PORT[d["kind"]]), 1).close() is None, 60, d["name"])


def order(cfg, n=1, wait=240, **spec):
    k, c = identity.key(cfg, "customer"), identity.cred(cfg, "customer"); J = []
    with in_ns("cloud"):
        for i in range(n): J.append(http("POST", cloud_ip(cfg), 9000, "/orders", identity.signed(k, c, dict(seed=i, nonce=os.urandom(4).hex(), **spec)))[1]["job"])
        end = time.time() + wait
        while time.time() < end:
            r = {j: http("GET", cloud_ip(cfg), 9000, f"/jobs/{j}")[1] for j in J}
            if all("t1" in x for x in r.values()): break
            time.sleep(.3)
    return r


def fault_link(cfg, link, what, **kw):
    if what in ("down", "up"): return link_ctl(cfg, f"{what} {link}")
    s, u = link.rsplit("-", 1); p = {**link_params(cfg, u, s), **kw} if what == "set" else link_params(cfg, u, s); return link_ctl(cfg, f"set {link} both " + " ".join(f"{a}={v}" for a, v in p.items()))


def fault_printer(cfg, name, **f):
    s, d = find_device(cfg, name)
    with in_ns(f"d-{name}"): return http("POST", dev_ip(cfg, s, d), 5000, "/emu/fault", f)[1]


def train(cfg, n=600, save=True):
    X, Y = qc.dataset(list(pr.MODELS), n, 1); w = qc.init(0); mom = None
    for e, lr in enumerate([.05] * 10 + [.01] * 5): w = qc.train(w, X, Y, 1, lr, seed=e)
    rng = np.random.default_rng(5); q = qc.quantise(w); M, S_ = [], []
    for i in range(400): im, pl, tr = qc.sample(list(pr.MODELS)[i % 5], rng, "none"); v = qc.judge(qc.infer(q, qc.patches(im, pl))[0]); M.append(v["missing"]); S_.append(v["surplus"])
    thr = [max(2, int(np.quantile(M, .985)) + 1), max(2, int(np.quantile(S_, .985)) + 1)]; save and (os.makedirs(f"{ROOT}/models", exist_ok=True), np.savez(f"{ROOT}/models/qc.npz", **w, thr=thr)); Xt, Yt = qc.dataset(list(pr.MODELS), 200, 99)
    r = dict(macro_f1=round(qc.macro_f1(Yt, qc.predict(w, Xt)), 4), thresholds=thr); return r if save else (r, w)


def main():
    a = argparse.ArgumentParser(prog="dreambed", formatter_class=argparse.RawDescriptionHelpFormatter, description=__doc__); sp = a.add_subparsers(dest="c", required=True)
    sp.add_parser("train"); x = sp.add_parser("up"); x.add_argument("--net-only", action="store_true"); x.add_argument("--qos", default="htb", choices=["htb", "fifo"]); sp.add_parser("down"); sp.add_parser("status")
    x = sp.add_parser("order"); x.add_argument("--finish", action="store_true"); x.add_argument("--metal", action="store_true"); x.add_argument("--n", type=int, default=1); x.add_argument("--site"); x.add_argument("--layers", type=int, default=8)
    x = sp.add_parser("export"); x.add_argument("dir")
    x = sp.add_parser("trace"); x.add_argument("job")
    x = sp.add_parser("fault", description="fault link ntu-re down|up|set|reset [loss=0.1 delay_ms=30] ;  fault printer nmt-k1 [flow=0.6] [shift=2] [from_layer=3] [overheat=60] ;  fault host nmt-k1 quarantine|release"); x.add_argument("what", choices=["link", "printer", "host"]); x.add_argument("name"); x.add_argument("args", nargs="*")
    q = a.parse_args(); cfg = load()
    if q.c != "train" and os.geteuid(): sys.exit("dreambed needs root: it creates network namespaces")
    if q.c == "train": print(train(cfg))
    elif q.c == "up": t = time.time(); start(cfg, q.net_only, qos=q.qos); print(f"up in {time.time() - t:.1f} s: {len(sites(cfg))} campuses, {sum(map(len, cfg['devices'].values()))} devices, interconnect '{cfg['fabric']['mode']}'")
    elif q.c == "down": topo.down(cfg); print("down")
    elif q.c == "status":
        with in_ns("cloud"):
            T = http("GET", cloud_ip(cfg), 9000, "/twins")[1]
        for s in sites(cfg):                                    # the ledger API is reachable from inside the campus only
            with in_ns(f"edge-{s}"): L = ledger.call(cfg, s, "status")
            D = [t for t in T.values() if t["site"] == s]; print(f"{s:5} twins {len(D):2} (oldest {max(t['aoi'] for t in D):.2f} s)  ledger height {L['h']} peers {len(L['peers'])} state {L['digest'][:12]}")
        for s in sites(cfg):
            f = f"{cfg['runtime_dir']}/path-{s}.json"
            if os.path.exists(f): print(f"{s:5}", "  ".join(f"{p['peer']}/{p['underlay']} {'up' if p['up'] else 'DOWN'} {p['rtt']} ms" for p in json.load(open(f))["paths"]))
    elif q.c == "order":
        for j, r in order(cfg, q.n, layers=q.layers, **({"finish": True} if q.finish else {}), **({"process": "metal"} if q.metal else {}), **({"sites": [q.site]} if q.site else {})).items(): print(j, r["state"], f"{r.get('t1', 0) - r['t0']:.1f} s", r.get("printer"), r.get("error", "")); [print(f"    {x['stage']:10} {x['s']:8.3f} s  {x['dev'] or ''}") for x in r["stages"]]
    elif q.c == "export":
        from .graph import export; print(export(cfg, q.dir))
    elif q.c == "trace":
        for s in sites(cfg):
            with in_ns(f"edge-{s}"): T = ledger.call(cfg, s, "trace", job=q.job)
            print(s, sha(canon(T))[:12]); s == cfg["cloud_site"] and [print("   ", e["h"], e["org"], e["stage"], (e["hash"] or "")[:16], e["data"]) for e in T]
    elif q.c == "fault":
        kw = {k: float(v) for k, v in (x.split("=") for x in q.args if "=" in x)}; w = [x for x in q.args if "=" not in x]
        print(fault_link(cfg, q.name, w[0], **kw) if q.what == "link" else fault_printer(cfg, q.name, **{k: int(v) if k in ("from_layer", "strings") else v for k, v in kw.items()}) if q.what == "printer" else ask(cfg, cfg and find_device(cfg, q.name)[0], op=w[0], host=q.name))


if __name__ == "__main__": main()
