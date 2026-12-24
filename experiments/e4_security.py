"""E4: attack suite, with the DREAM defences and on a conventional flat shop-floor network without them."""
from util import *
from dreambed import attacks as at, identity, ledger, process as pr
from dreambed.sdnd import ask
log_ = Log("e4"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 10; S = "nmt"
def alarms(cfg, t0, what=None):
    with in_ns(f"edge-{S}"): a = http("GET", edge_ip(cfg, S), 8000, "/alarms")[1]
    return [x for x in a if x["t"] >= t0 and (not what or x["what"] in what)]
def twins(cfg):
    with in_ns(f"edge-{S}"): return http("GET", edge_ip(cfg, S), 8000, "/twins")[1]
def seen(cfg, t0, what, wait=2.0):
    end = time.time() + wait
    while time.time() < end:
        a = alarms(cfg, t0, what)
        if a: return a[0]["t"] - t0
        time.sleep(.05)
def quar(cfg, h, wait=1.5):
    end = time.time() + wait
    while time.time() < end:
        q = ask(cfg, S, op="denied")["quarantined"]
        if h in q: return q[h]
        time.sleep(.02)
def printed(cfg, job, g, dev="nmt-ender3", reg=None):
    with in_ns("cloud"): ledger.call(cfg, "unm", "submit", tx=ledger.tx(identity.key(cfg, "cloud"), "cloud", type="register", name=f"gcode:{job}", hash=sha(reg or g))); http("PUT", edge_ip(cfg, S), 8000, f"/file/{job}", g.encode(), "media"); return http("POST", cloud_ip(cfg), 9000, "/emu/command", dict(device=dev, action="print", args=dict(job=job)), timeout=70)[1]
for cond in ("dream", "flat"):
    env = {} if cond == "dream" else {"DREAMBED_POLICY": "flat", "DREAMBED_DEFENCE": "off", "DREAMBED_QC": "off"}
    cfg = load(); os.environ["DREAMBED_SET"] = ""; os.environ["DREAMBED_DEFENCE"] = env.get("DREAMBED_DEFENCE", "on"); start(cfg, env=env); time.sleep(3)
    def clean():
        time.sleep(2.5)                                                            # let pending detections of the last attack fire
        while True:
            q = list(ask(cfg, S, op="denied")["quarantined"])
            if not q: break
            for h in q: ask(cfg, S, op="release", host=h)
            time.sleep(.6)
        time.sleep(2.2)
    for rep in range(reps):
        for nm, host, hn in (("lateral movement from a compromised printer", "d-nmt-k1", "nmt-k1"), ("rogue host scanning", f"rogue-{S}", f"rogue-{S}")):
            t0 = time.time(); r = at.lateral(cfg, S, host); q = quar(cfg, hn); log_(cond=cond, attack=nm, rep=rep, success=r["reached"] / r["tried"], detected=q and q - t0, **r); clean()
        t0 = time.time(); at.forge(cfg, S, "nmt-env", "nmt-ender3"); time.sleep(.3); f = bool(twins(cfg)["nmt-ender3"]["v"].get("forged")); log_(cond=cond, attack="forged telemetry", rep=rep, success=float(f), detected=seen(cfg, t0, ("bad_mac",), 1)); clean()
        old = []; run = [1]; pass
        def poll():
            m = 0
            while run:
                q = twins(cfg)["nmt-env"]["seq"]; old.append(q < m); m = max(m, q); time.sleep(.01)
        th = threading.Thread(target=poll); th.start(); t0 = time.time(); at.replay(cfg, S, "nmt-env"); time.sleep(.3); run.clear(); th.join(); a = alarms(cfg, t0, ("replay",)); log_(cond=cond, attack="replayed telemetry", rep=rep, success=float(any(old)), detected=(a[0]["t"] - t0 - 2.7) if a else None); clean()
        for nm, kw in (("command with a customer credential", {}), ("command with a revoked operator credential", dict(revoked=True))):
            t0 = time.time(); c = at.forged_command(cfg, S, "nmt-robot", **kw); log_(cond=cond, attack=nm, rep=rep, success=float(c < 300), detected=0.0 if c == 403 else None)
        with in_ns(f"edge-{S}"): rx = lambda: int(sh(f"ip netns exec edge-{S} cat /sys/class/net/lan/statistics/rx_packets"))
        assert "nmt-power" not in ask(cfg, S, op="denied")["quarantined"]; b = rx(); t0 = time.time(); r = at.flood(cfg, S, "d-nmt-power", 4); got = rx() - b; q = quar(cfg, "nmt-power", .5); log_(cond=cond, attack="flood from a compromised sensor", rep=rep, success=min(1, got / r["sent"]), detected=q and q - t0, sent=r["sent"]); clean()
        if rep >= max(1, reps // 2): continue                                  # the remaining attacks need a print each
        g = pr.coupon(seed=rep); bad = "\n".join(l for l in g.splitlines() if not (l.startswith("G1") and " E" in l and 20 < float(l.split(" Y")[1].split()[0]) < 28 and 14 < float(l.split("X")[1].split()[0]) < 40 ))
        t0 = time.time(); r = printed(cfg, f"T{cond}{rep}", bad, reg=g); log_(cond=cond, attack="tampered G-code", rep=rep, success=float(r["st"] == "SUCCEEDED"), detected=0.0 if r["st"] == "FAILED" else None, why=r["r"].get("why") or r["r"].get("evidence"))
        fault_printer(cfg, "nmt-ender3", void=[24, 24, 8], from_layer=2); t0 = time.time(); r = printed(cfg, f"V{cond}{rep}", g); ab = alarms(cfg, t0, ("abort",)); log_(cond=cond, attack="trojaned firmware (internal void)", rep=rep, success=float(r["st"] == "SUCCEEDED"), detected=(ab[0]["t"] - t0) if ab else None, why=r["r"].get("why") or r["r"].get("evidence")); fault_printer(cfg, "nmt-ender3")
        with in_ns("cloud"): http("POST", edge_ip(cfg, S), 8000, "/emu/set", {"lie": True})
        j = order(cfg, 1, sites=[S], audit=cond == "dream"); x = list(j.values())[0]
        with in_ns("cloud"): au = [a for a in http("GET", cloud_ip(cfg), 9000, "/audits")[1] if a["job"] == x["id"]]; http("POST", edge_ip(cfg, S), 8000, "/emu/set", {"lie": False})
        log_(cond=cond, attack="edge that falsifies quality results", rep=rep, success=float(all(a["ok"] for a in au)), detected=0.0 if any(not a["ok"] for a in au) else None, state=x["state"])
    if cond == "dream":                                                         # false positives: clean production, same detectors
        t0 = time.time(); r = order(cfg, 24); al = []
        for s in sites(cfg):
            with in_ns(f"edge-{s}"): al += [a for a in http("GET", edge_ip(cfg, s), 8000, "/alarms")[1] if a["t"] > t0]
        log_(cond=cond, attack="none (24 clean jobs)", alarms=[(a["what"], a.get("job"), a.get("host")) for a in al], done=sum(x["state"] == "DONE" for x in r.values()), tries=sum(x["tries"] for x in r.values()))
        from dreambed.graph import export; log_(cond=cond, attack="export", **export(cfg, f"{OUT}/event-graph"))
    topo.down(cfg)
