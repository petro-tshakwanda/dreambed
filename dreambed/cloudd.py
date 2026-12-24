"""Cloud tier: Manufacturing-as-a-Service front end, global twin registry, distributed scheduler, job orchestration, audit."""
import io, json, os, sys, threading, time
import numpy as np
from .common import *
from . import ledger, process as pr, qc
from .identity import Verifier, cred, key, signed

TTL = dict(print=20, machine=15, anneal=15, pick=8, transport=8, measure=8, status=5, cancel=5)


class Cloud:
    def __init__(s):
        s.cfg = load(); s.k = key(s.cfg, "cloud"); s.cr = cred(s.cfg, "cloud"); s.ver = Verifier(s.cfg); s.home = s.cfg["cloud_site"]; s.lifecycle = os.environ.get("DREAMBED_LIFECYCLE", "on") == "on"
        s.twin = {}; s.jobs = {}; s.busy = {}; s.lk = threading.Condition(); s.where = {d["name"]: (x, d) for x, ds in s.cfg["devices"].items() for d in ds}; s.edges = {}; s.audits = []

    # ------------------------------------------------ twins
    def push(s, r):
        q = r.json(); now = time.time()
        for n, t in q["twins"].items():
            if s.where.get(n, ("",))[0] == q["site"] and t["seq"] > s.twin.get(n, {}).get("seq", 0): s.twin[n] = {**t, "rx": now, "site": q["site"]}
        s.edges[q["site"]] = now
        with s.lk: s.lk.notify_all()
        return 200, {"ok": True}
    def aoi(s, n): t = s.twin.get(n); return time.time() - t["t"] if t else 1e9
    def modes(s): return {n: dict(site=t["site"], aoi=round(s.aoi(n), 3), mode="normal" if s.aoi(n) < 3 else "degraded", ver=t["ver"], v=t["v"]) for n, t in list(s.twin.items())}

    # ------------------------------------------------ command dispatch (sender half of the lifecycle)
    def command(s, dev, action, args, wait=90):
        """Deliver until acknowledged or expired, then ask for the outcome. Silence is never turned into an outcome."""
        site, _ = s.where[dev]; i = os.urandom(8).hex(); h = edge_ip(s.cfg, site); ttl = TTL[action]; b = dict(id=i, device=dev, action=action, args=args, basis=s.twin.get(dev, {}).get("ver"), issued=time.time(), expires=time.time() + ttl); m = signed(s.k, s.cr, b); st = None; end = time.time() + wait
        while time.time() < end:
            try:
                if st is None: c, r = http("POST", h, 8000, "/cmd", m, "control", 1.5); st = r.get("st", "REFUSED") if c < 300 else "REFUSED"
                else: c, r = http("GET", h, 8000, f"/cmd/{i}", None, "control", 1.5); st = r["st"]
                if st == "NONE": st = None                                 # the edge lost it before journaling: redeliver
                if st in ("SUCCEEDED", "FAILED", "REJECTED", "EXPIRED", "UNKNOWN", "REFUSED"): return st, r
            except OSError: time.sleep(.3)
            time.sleep(.1)
        return "UNKNOWN", {}

    # ------------------------------------------------ scheduling
    def acquire(s, kind, sites_=None, avoid=(), wait=120, need=None):
        """Pick the best free machine whose twin is fresh: trust of the campus first, then twin age, then queue."""
        end = time.time() + wait
        with s.lk:
            while time.time() < end:
                c = [n for n, (x, d) in s.where.items() if d["kind"] == kind and n not in s.busy and n not in avoid and (not sites_ or x in sites_) and (not need or need(x)) and s.aoi(n) < 3 and s.twin[n]["v"].get("state") in ("Operational", "READY", "IDLE", "Idle")]
                if c:
                    load_ = {x: sum(s.where[b][0] == x for b in s.busy) for x in s.cfg["sites"]}; n = min(c, key=lambda n: (-round(s.trust(s.where[n][0]), 1), load_[s.where[n][0]], s.aoi(n))); s.busy[n] = time.time(); return n
                s.lk.wait(.3)
        raise TimeoutError(f"no {kind} available")
    def free(s, n):
        with s.lk: s.busy.pop(n, None); s.lk.notify_all()
    def trust(s, x):
        try: return ledger.call(s.cfg, s.home, "rep", subject=x, dim="quality", timeout=1)["lo"]
        except (OSError, ValueError): return 0.0
    def led(s, wait=True, **b):
        t = ledger.tx(s.k, "cloud", **b)
        for _ in range(20):
            try: return ledger.call(s.cfg, s.home, "submit", tx=t, timeout=12)
            except (OSError, ValueError): time.sleep(.3)

    # ------------------------------------------------ the job workflow
    def order(s, r):
        q = r.json(); why = s.ver.allow(q, "order")
        if why: return 403, {"error": why}
        j = "J" + os.urandom(4).hex(); s.jobs[j] = dict(id=j, spec=q["body"], state="ACCEPTED", stages=[], tries=0, t0=time.time()); threading.Thread(target=s.run, args=(j,), daemon=True).start(); return 202, {"job": j}
    def run(s, j):
        J = s.jobs[j]; sp = J["spec"]; held = []; bad = []
        def stage(n, f, dev=None):
            t = time.time(); r = f(); J["stages"].append(dict(stage=n, dev=dev, s=round(time.time() - t, 4), ok=r if isinstance(r, bool) else True)); return r
        def cmd(dev, a, **x): st, r = s.command(dev, a, dict(job=j, **x)); J["last"] = dict(dev=dev, action=a, st=st, **{k: r.get(k) for k in ("why", "evidence")}); return st == "SUCCEEDED"
        try:
            metal = sp.get("process") == "metal"; g = stage("slice", lambda: pr.coupon(sp.get("size", 36), sp.get("hole", 5), sp.get("layers", 8), seed=sp.get("seed", 0))); h = sha(g)
            if not metal: stage("register", lambda: s.led(type="register", name=f"gcode:{j}", hash=h))
            while True:
                J["tries"] += 1; J["state"] = "SCHEDULING"; p = stage("schedule", lambda: s.acquire("lpbf" if metal else "printer", sp.get("sites"), bad)); held.append(p); site = s.where[p][0]; J["site"], J["printer"] = site, p
                if not metal: stage("transfer", lambda: s.send(site, j, g.encode()), p)
                J["state"] = "PRINTING"; ok = stage("print", lambda: cmd(p, "print", layers=sp.get("layers", 8)), p); s.free(held.pop())
                if ok: break
                s.led(type="rate", job=f"{j}:{J['tries']}", subject=site, dim="quality", v=0); bad.append(p)
                if J["tries"] >= 3: raise RuntimeError(f"print failed: {J['last']}")
            if not metal and sp.get("audit", True): stage("audit", lambda: s.audit(site, j), p)
            J["state"] = "FINISHING"; part = j if metal else f"{j}.gcode"
            def use(kind, a, at, **x):
                d = s.acquire(kind, [at], wait=60); held.append(d); ok = stage(a, lambda: cmd(d, a, **x), d); s.free(held.pop())
                if not ok: raise RuntimeError(f"{a} failed: {J['last']}")
            use("robot", "pick", site)
            if metal or sp.get("finish"):
                have = {x for x, d in s.where.values() if d["kind"] == "cnc"}; at = site if site in have else min(have, key=lambda x: (sum(s.where[b][0] == x for b in s.busy), x))
                if at != site: stage("ship", lambda: time.sleep(1.0)); s.led(type="event", job=j, stage="custody", data=dict(frm=site, to=at))
                use("agv", "transport", at, to="cnc"); use("cnc", "machine", at, part=part, polymer=not metal); use("plc", "anneal", at, temp=85 if not metal else 600); site = at
            use("cmm", "measure", site, part=part); m = J["last"]["evidence"]; tol = .6; want = 36 if metal else sp.get("size", 36); good = abs(m["x"] - want) <= tol and abs(m["y"] - want) <= tol
            stage("certify", lambda: s.led(type="event", job=j, stage="certificate", hash=sha(canon(m)), data=dict(x=m["x"], y=m["y"], ok=good))); s.led(type="rate", job=j, subject=J["site"], dim="quality", v=int(good)); J["state"] = "DONE" if good else "NONCONFORMING"
        except Exception as e: J["state"] = "FAILED"; J["error"] = repr(e)
        for d in held: s.free(d)
        J["t1"] = time.time(); log("job", id=j, state=J["state"], s=round(J["t1"] - J["t0"], 2), err=J.get("error"))
    def send(s, site, j, g):
        for _ in range(30):
            try:
                c, r = http("PUT", edge_ip(s.cfg, site), 8000, f"/file/{j}", g, "media", 5)
                if c == 201 and r["hash"] == sha(g): return True
            except OSError: time.sleep(.3)
        raise TimeoutError("transfer")

    # ------------------------------------------------ audit: attestation and verifiable inference
    def attested(s, site):
        from .edged import measurement
        from .identity import check
        n = os.urandom(8).hex(); _, a = http("GET", edge_ip(s.cfg, site), 8000, f"/attest?nonce={n}", None, "control"); return a["q"]["nonce"] == n and a["q"]["m"] == measurement() and check(s.ver.p[f"node-{site}"], a["q"], a["sig"])
    def audit(s, site, j, k=2):
        """Check the edge's quality verdicts for k random layers without repeating the inference."""
        f = f"{ROOT}/models/qc.npz"
        if not os.path.exists(f): return True
        with np.load(f) as z: w = {x: z[x] for x in qc.KEYS}
        q = qc.quantise(w); _, J = http("GET", edge_ip(s.cfg, site), 8000, f"/job/{j}", None, "telemetry"); ok = True
        for v in np.random.default_rng().permutation(J.get("qc", []))[:k]:
            c, b = http("GET", edge_ip(s.cfg, site), 8000, f"/qc/proof/{j}/{v['layer']}", None, "media", 5, raw=True)
            if c != 200: continue
            z = np.load(io.BytesIO(b)); t = time.perf_counter(); r = qc.verify(q, z["X"] / qc.S, z["sc"], dict(a=z["a"].astype(np.int64), z=z["z"])); s.audits.append(dict(site=site, job=j, layer=v["layer"], ok=r, ms=(time.perf_counter() - t) * 1000)); ok &= r
        if not ok: log("audit_failed", site=site, job=j); s.led(type="rate", job=j + ":audit", subject=site, dim="integrity", v=0)
        return ok

    def main(s):
        from .fl import Aggregator
        def rev():
            while True:
                try: s.ver.revoked = set(ledger.call(s.cfg, s.home, "revoked", timeout=2))
                except (OSError, ValueError): pass
                time.sleep(.5)
        threading.Thread(target=rev, daemon=True).start(); log("cloud_ready")
        pub = lambda J: {k: v for k, v in J.items()}
        serve(cloud_ip(s.cfg), 9000, {("POST", "/twin"): s.push, ("GET", "/twins"): lambda r: (200, s.modes()), ("POST", "/orders"): s.order, ("GET", "/jobs"): lambda r: (200, {k: pub(v) for k, v in list(s.jobs.items())}), ("GET", "/jobs/*"): lambda r: (200, pub(s.jobs[r.path[6:]])),
            ("GET", "/audits"): lambda r: (200, s.audits), ("POST", "/emu/command"): lambda r: (lambda q: (200, dict(zip(("st", "r"), s.command(q["device"], q["action"], q.get("args", {}), q.get("wait", 60))))))(r.json()), ("GET", "/attest/*"): lambda r: (200, {"ok": s.attested(r.path[8:])}),
            **Aggregator().routes(),
            ("GET", "/"): lambda r: (200, open(f"{ROOT}/dreambed/dashboard.html", "rb").read(), "text/html")}, "telemetry")


if __name__ == "__main__": Cloud().main()
