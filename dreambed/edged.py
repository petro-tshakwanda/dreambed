"""Campus edge service: device twins, command lifecycle, in-situ quality control, supervision and local defence.

It keeps working when the campus is cut off: safety actions (abort a bad print, quarantine a host) never wait for the cloud.
"""
import io, json, os, sys, threading, time
from collections import defaultdict, deque
import numpy as np
import paho.mqtt.client as mqtt
from .common import *
from . import adapters as ad, ledger, process as pr, qc, semantic
from .devices.base import seal, secret
from .identity import Verifier, key
from .sdnd import ask

RANGES = dict(hot=(0, 260), bed=(0, 120), temp=(-20, 700), rh=(0, 100), o2=(0, 1.0), vib=(0, 1.2))      # plausibility gate


class Edge:
    def __init__(s, site):
        s.cfg = load(); s.site = site; s.dev = {d["name"]: d for d in s.cfg["devices"].get(site, [])}; s.kind = {n: d["kind"] for n, d in s.dev.items()}; s.keys = {n: secret(s.cfg, n) for n in s.dev}
        s.k = key(s.cfg, f"node-{site}"); s.ver = Verifier(s.cfg); s.lifecycle = os.environ.get("DREAMBED_LIFECYCLE", "on") == "on"; s.defend = os.environ.get("DREAMBED_DEFENCE", "on") == "on"
        s.twin = {}; s.dirty = set(); s.tl = threading.Lock(); s.dl = defaultdict(threading.Lock); s.files = {}; s.plans = {}; s.jobs = {}; s.bad = defaultdict(deque); s.alarms = []; s.model = None; s.proofs = {}; s.lie = False
        s.jf = f"{s.cfg['runtime_dir']}/journal-{site}.jsonl"; s.J = {}
        if os.path.exists(s.jf):
            for l in open(s.jf): r = json.loads(l); s.J[r["id"]] = r
            for i, r in list(s.J.items()):
                if r["st"] == "EXECUTING": s.record(i, "UNKNOWN", why="edge restarted during execution")
        f = f"{ROOT}/models/qc.npz"
        if os.path.exists(f) and os.environ.get("DREAMBED_QC", "on") == "on":
            with np.load(f) as z: s.model = {k: z[k] for k in qc.KEYS}; s.thr = dict(zip(("missing", "surplus"), z["thr"].tolist()))
            s.q = qc.quantise(s.model)
        s.sync_on = True; s.actions = 0

    # ------------------------------------------------ telemetry and twins
    def alarm(s, what, host=None, **kw):
        a = dict(t=time.time(), site=s.site, what=what, host=host, **kw); s.alarms.append(a); log("alarm", **a)
        if s.defend and host and (host in s.dev or host.startswith("rogue")) and what in ("bad_mac", "replay", "scan", "flood", "rogue"):
            t0 = time.time(); ask(s.cfg, s.site, op="quarantine", host=host); log("quarantine", host=host, ms=round((time.time() - t0) * 1000, 1)); s.led(type="event", job="security", stage="quarantine", data=dict(host=host, why=what))

    def ingest(s, c, u, m):
        try: b = json.loads(m.payload); n = m.topic.split("/")[2]; mac = b.pop("mac"); known = s.kind[n]
        except (ValueError, KeyError, IndexError): return
        if s.defend:
            if b.get("dev") != n or seal(s.keys[n], b) != mac: s.strike(n, "bad_mac"); return
            if b["seq"] <= s.twin.get(n, {}).get("seq", 0): s.strike(n, "replay"); return
            if abs(time.time() - b["t"]) > 10: return                   # late but new, e.g. buffered during a disconnection: useless, not hostile
            out = [k for k, (lo, hi) in RANGES.items() if isinstance(b["v"].get(k), (int, float)) and not lo <= b["v"][k] <= hi]
            if out: s.anomaly(n, out, b["v"])
        if known == "power" and "energy" in b["v"]: s.supervise(b["v"])
        with s.tl: o = s.twin.get(n, dict(ver=0)); s.twin[n] = dict(v={**o.get("v", {}), **b["v"]}, seq=b["seq"], t=b["t"], ver=o["ver"] + 1); s.dirty.add(n)

    def strike(s, n, what, need=3, win=5):
        q = s.bad[n, what]; q.append(time.time())
        while q[0] < time.time() - win: q.popleft()
        if len(q) >= need: q.clear(); s.alarm(what, n)

    def anomaly(s, n, keys, v):
        s.strike(n, "anomaly:" + ",".join(keys), 2)
        if s.kind[n] == "printer" and "hot" in keys and v.get("job") and s.jobs.get(v["job"], {}).get("state") == "PRINTING": s.abort(v["job"], "thermal runaway")

    def sync(s):
        """Push changed twins to the cloud. Under a partition the newest state wins, nothing is queued."""
        while True:
            time.sleep(.5)
            if not s.sync_on: continue
            with s.tl: d = {n: s.twin[n] for n in s.dirty}; s.dirty.clear()
            if not d: continue
            try: http("POST", cloud_ip(s.cfg), 9000, "/twin", dict(site=s.site, twins=d), "telemetry", 2)
            except OSError:
                with s.tl: s.dirty.update(d)

    # ------------------------------------------------ command lifecycle
    def record(s, i, st, **kw):
        r = {**s.J.get(i, {}), "id": i, "st": st, "t": time.time(), **kw}; s.J[i] = r
        with open(s.jf, "a") as f: f.write(json.dumps(r) + "\n"); f.flush(); os.fsync(f.fileno())
        return r

    def command(s, r):
        q = r.json(); b = q["body"]; i = b["id"]
        why = s.ver.allow(q, b["action"]) if s.defend else None
        if why: s.alarm("refused_command", why=why, action=b["action"]); return 403, {"error": why}
        if b["device"] not in s.dev: return 404, {"error": "no such device"}
        if s.lifecycle:
            if i in s.J: return 200, s.J[i]                                     # duplicate or redelivery: never act twice
            if time.time() > b["expires"]: return 200, s.record(i, "EXPIRED")
        s.J[i] = dict(id=i, st="ACCEPTED", t=time.time()); threading.Thread(target=s.act, args=(b,), daemon=True).start(); return 202, s.J[i]

    def act(s, b):
        i, n, a, x = b["id"], b["device"], b["action"], b.get("args", {}); h = dev_ip(s.cfg, s.site, s.dev[n])
        with s.dl[n]:
            if s.lifecycle and time.time() > b["expires"]: return s.record(i, "EXPIRED")
            try:
                drv, ready = s.driver(n, h)
                if a in ("print", "machine", "anneal", "pick", "transport", "measure"):
                    if s.lifecycle and not ready(): return s.record(i, "REJECTED", why="device not ready")
                    s.record(i, "EXECUTING", action=a, device=n, basis=b.get("basis")); s.actions += 1
                ok, ev = getattr(s, "do_" + a)(n, drv, x)
            except Exception as e: return s.record(  # whatever goes wrong, the command gets an outcome
                i, "UNKNOWN" if s.J[i]["st"] == "EXECUTING" else "FAILED", why=repr(e))
            s.record(i, "SUCCEEDED" if ok else "UNKNOWN" if ok is None else "FAILED", evidence=ev)
            if ok and x.get("job"): s.led(type="event", job=x["job"], stage=a, hash=sha(canon(ev)), data=dict(device=n))

    def driver(s, n, h):
        k = s.kind[n]
        if k == "printer":
            d = s.dev[n]; real = d.get("adapter") == "octoprint"; o = ad.OctoPrint(d["host"] if real else h, d.get("port", 80) if real else 5000, os.environ.get(d.get("key_env", ""), s.keys[n])); return o, o.ready
        if k == "cnc": m = ad.MTConnect(h); return m, lambda: m.state() == "READY"
        if k == "plc": m = ad.Modbus(h); return m, lambda: m.inputs(0, 2)[1] == 0
        if k == "lpbf": m = ad.LPBFUA(h); return m, lambda: m.state() == "Idle"
        if k == "robot": return ad.RobotLine(h), lambda: True
        return h, lambda: s.twin.get(n, {}).get("v", {}).get("state") == "READY"

    def do_print(s, n, d, x):
        j = x["job"]
        if s.kind[n] == "lpbf":
            if not d.start(j, x.get("layers", 8)): return False, "refused"
            s.jobs[j] = dict(state="PRINTING", dev=n); time.sleep(.6)
            while d.state() != "Idle": time.sleep(.3)
            s.jobs[j]["state"] = "PRINTED"; return True, "opc-ua state returned to Idle"
        g = s.files[j]; want = ledger.call(s.cfg, s.site, "reg", name=f"gcode:{j}")
        if s.defend and (not want or want["hash"] != sha(g)): s.alarm("gcode_mismatch", job=j); return False, "G-code differs from the registered hash"
        L = pr.parse(g.decode()); sp = pr.MODELS[s.dev[n]["model"]]; s.plans[j] = [dict(plan=pr.raster(q), e=pr.layer_energy(pr.layer_time(q, t, sp["speed"] / 60), q[:, 4].sum(), 215, 60)) for q, t in L]
        s.jobs[j] = dict(state="PRINTING", dev=n, layers=len(L), qc=[], energy=[], drv=d); fn = f"{j}.gcode"
        if not (d.upload(fn, g) and d.start(fn)): s.jobs[j]["state"] = "FAILED"; return False, "printer refused the job"
        while True:
            time.sleep(.1); q = d.job()
            if s.jobs[j]["state"] == "ABORTED": return False, s.jobs[j]["why"]
            if q["state"] == "Operational": break
        if q["progress"]["completion"] < 100: s.jobs[j]["state"] = "FAILED"; return False, "stopped early"
        end = time.time() + 2
        while len(s.jobs[j]["qc"]) < len(L) and time.time() < end and s.model: time.sleep(.05)
        if s.jobs[j]["state"] == "ABORTED": return False, s.jobs[j]["why"]
        s.jobs[j]["state"] = "PRINTED"; return True, dict(completion=100, layers=len(L), inspected=len(s.jobs[j]["qc"]))
    def do_machine(s, n, d, x):
        if not d.cycle("DREAM-FINISH", f"{x['job']}.gcode" if x.get("polymer", True) else x["job"]): return False, "refused"
        time.sleep(.2)
        while d.state() != "READY": time.sleep(.1)
        return True, "MTConnect Execution returned to READY"
    def do_anneal(s, n, d, x):
        d.write(0, x.get("temp", 85)); d.write(1, x.get("minutes", 3)); d.write(2, 1); t = time.time(); peak = 0; time.sleep(.25)
        while time.time() - t < 60:
            v, st = d.inputs(0, 2); peak = max(peak, v / 10)
            if st == 0: return peak >= x.get("temp", 85) - 3, dict(peak=peak)
            time.sleep(.1)
        return None, "no completion within 60 s"
    def do_pick(s, n, d, x): r = d.move([(0, 100, 40), (80, 60, 10), (0, 100, 40)]); return r, "motion queue drained"
    def do_transport(s, n, h, x):
        o = os.urandom(4).hex(); s.mq.publish(f"dream/{s.site}/{n}/order", json.dumps(dict(orderId=o, nodes=[dict(nodeId="printer"), dict(nodeId=x.get("to", "cell"))])), 1); end = time.time() + 15
        while time.time() < end:
            v = s.twin.get(n, {}).get("v", {})
            if v.get("orderId") == o and v.get("state") == "READY": return True, dict(at=v["lastNodeId"])
            time.sleep(.05)
        return None, "no arrival report"
    def do_measure(s, n, h, x): c, r = http("POST", h, 8080, "/measure", dict(part=x["part"]), "control", 15); return c == 200, r
    def do_status(s, n, d, x): return True, s.twin.get(n)
    def do_cancel(s, n, d, x): return s.abort(x["job"], "operator"), "cancelled"

    # ------------------------------------------------ in-situ quality and supervision
    def abort(s, j, why):
        J = s.jobs.get(j)
        if not J or J["state"] != "PRINTING": return False
        J["state"], J["why"] = "ABORTED", why; s.alarms.append(dict(t=time.time(), site=s.site, what="abort", job=j, why=why)); log("abort", job=j, why=why); J["drv"].cancel(); return True

    def layer(s, r):
        t0 = time.perf_counter(); m = json.loads(r.headers["X-Meta"]); im = r.body[:pr.N * pr.N]; j = m["job"].removesuffix(".gcode"); cam = m["cam"]
        if s.defend and (cam not in s.keys or seal(s.keys[cam], dict(h=sha(im), m=r.headers["X-Meta"])) != r.headers.get("X-Mac")): s.alarm("bad_mac", cam); return 403, {"error": "bad signature"}
        J = s.jobs.get(j)
        if not J or not s.model or m["layer"] >= len(s.plans[j]): return 200, {"skipped": True}
        X = qc.patches(np.frombuffer(im, np.uint8).reshape(pr.N, pr.N), s.plans[j][m["layer"]]["plan"]); sc, tr = qc.infer(s.q, X)
        if s.lie: sc = sc.copy(); sc[:, 0] += 10 ** 9                       # test hook: an edge that reports "all good"
        v = qc.judge(sc); v.update(layer=m["layer"], ms=round((time.perf_counter() - t0) * 1000, 2), age=round(time.time() - m["t"], 4)); s.proofs[j, m["layer"]] = (X, sc, tr); J["qc"].append(v)
        if len(s.proofs) > 400: s.proofs.pop(next(iter(s.proofs)))
        bad = v["missing"] >= s.thr["missing"] or v["surplus"] >= s.thr["surplus"]; J["bad"] = J.get("bad", 0) + 1 if bad else 0
        log("qc", job=j, layer=m["layer"], missing=v["missing"], surplus=v["surplus"], ms=v["ms"], age=v["age"])
        if J["bad"] >= 2: s.abort(j, f"defect in layer {m['layer']}")
        return 200, {"defect": bad}

    def supervise(s, v):
        """Power side channel: accumulated energy against the prediction of the G-code twin (CUSUM, 1.2 % slack, limit 3 %)."""
        j = v["job"].removesuffix(".gcode"); J = s.jobs.get(j)
        if not J or "energy" not in J or v["layer"] >= len(s.plans.get(j, [])): return
        e = v["energy"] / s.plans[j][v["layer"]]["e"] - 1; J["energy"].append(round(e, 4)); base = np.median(J["energy"][:3]) if len(J["energy"]) > 3 else e
        J["cs"] = max(0, J.get("cs", 0) + abs(e - base) - .012)
        if J["cs"] > .03 and s.defend and not J.get("flag"): J["flag"] = True; s.alarm("energy_deviation", job=j, layer=v["layer"], dev=round(float(e - base), 4))

    def watch(s):
        """Network behaviour of local hosts, from the switch's refused packets."""
        last = {}; t = time.time()
        while True:
            time.sleep(.2)
            try: q = ask(s.cfg, s.site, op="denied", since=t - 2)
            except OSError: continue
            t = time.time(); by = defaultdict(list)
            for x in q.get("recent", []): by[x["host"]].append(x)
            for h, xs in by.items():
                if h in q["quarantined"] or not s.defend: continue
                if len({(x["dst"], x["dport"]) for x in xs}) >= 3: s.alarm("scan", h, targets=len({(x["dst"], x["dport"]) for x in xs}))
                elif len(xs) >= 200: s.alarm("flood", h, pkts=len(xs))

    def led(s, **b):
        def go():
            for _ in range(20):
                try: return ledger.call(s.cfg, s.site, "submit", tx=t)
                except (OSError, ValueError): time.sleep(.5)
        t = ledger.tx(s.k, s.site, **b); threading.Thread(target=go, daemon=True).start()
    def revocations(s):
        while True:
            try: s.ver.revoked = set(ledger.call(s.cfg, s.site, "revoked", timeout=2))
            except (OSError, ValueError): pass
            time.sleep(.5)

    # ------------------------------------------------ API
    def upload(s, r): j = r.path.rsplit("/", 1)[1]; s.files[j] = r.body; return 201, {"hash": sha(r.body)}
    def attest(s, r):
        n = r.path.split("nonce=")[1]; m = measurement(); q = dict(site=s.site, nonce=n, m=m); return 200, dict(q=q, sig=s.k.sign(q))
    def proof(s, r):
        _, _, _, j, l = r.path.split("/"); X, sc, tr = s.proofs[j, int(l)]; b = io.BytesIO(); np.savez(b, X=np.rint(X * qc.S).astype(np.int32), sc=sc, a=tr["a"].astype(np.int32), z=tr["z"]); return 200, b.getvalue(), "application/octet-stream"
    def main(s):
        s.mq = c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"edge-{s.site}"); c.username_pw_set("edge", secret(s.cfg, f"broker-{s.site}")); c.on_message = s.ingest; c.on_connect = lambda cl, *a: cl.subscribe(f"dream/{s.site}/+/telemetry", 0)
        c.connect_async(edge_ip(s.cfg, s.site), 1883, 10); c.loop_start()
        for f in (s.sync, s.watch, s.revocations): threading.Thread(target=f, daemon=True).start()
        strip = lambda J: {k: v for k, v in J.items() if k != "drv"}
        log("edge_ready", site=s.site)
        serve(edge_ip(s.cfg, s.site), 8000, {("POST", "/cmd"): s.command, ("GET", "/cmd/*"): lambda r: (200, s.J.get(r.path[5:], {"st": "NONE"})), ("POST", "/qc/layer"): s.layer, ("PUT", "/file/*"): s.upload, ("GET", "/attest"): s.attest,
            ("GET", "/qc/proof/*"): lambda r: s.proof(r), ("GET", "/job/*"): lambda r: (200, strip(s.jobs.get(r.path[5:], {}))), ("GET", "/twins"): lambda r: (200, s.twin), ("GET", "/alarms"): lambda r: (200, s.alarms),
            ("GET", "/health"): lambda r: (200, dict(ok=True, twins=len(s.twin), actions=s.actions, model=s.model is not None)), ("POST", "/sparql"): lambda r: (200, semantic.query(semantic.build(dict(s.twin), s.kind), r.json()["query"])),
            ("POST", "/emu/set"): lambda r: ([setattr(s, k, v) for k, v in r.json().items() if k in ("lie", "sync_on", "defend", "lifecycle")] and 200, {"ok": True})})


def measurement():
    """Software stand-in for an enclave measurement: hash of the service code that is installed."""
    d = os.path.dirname(os.path.abspath(__file__)); return sha("".join(sha(open(f"{d}/{f}", "rb").read()) for f in ("edged.py", "qc.py", "adapters.py", "identity.py", "ledger.py")))


if __name__ == "__main__": Edge(sys.argv[1]).main()
