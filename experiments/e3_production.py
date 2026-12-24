"""E3: end-to-end production. Orders arrive as a batch of n; every third part goes through finishing. Also twin freshness when
NTU loses its terrestrial link in the middle of production, with a static mesh and with the slice-aware fabric."""
from util import *
log_ = Log("e3"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
def batch(cfg, n, wait=400):
    from dreambed import identity
    k, c = identity.key(cfg, "customer"), identity.cred(cfg, "customer"); J = []; t0 = time.time()
    with in_ns("cloud"):
        for i in range(n): J.append(http("POST", cloud_ip(cfg), 9000, "/orders", identity.signed(k, c, dict(seed=i, finish=i % 3 == 2, nonce=os.urandom(4).hex())))[1]["job"])
        while time.time() < t0 + wait:
            r = {j: http("GET", cloud_ip(cfg), 9000, f"/jobs/{j}", timeout=10)[1] for j in J}
            if all("t1" in x for x in r.values()): break
            time.sleep(.5)
    return t0, list(r.values())
cfg = load(); os.environ["DREAMBED_SET"] = ""; start(cfg)
for n in (1, 4, 8, 16, 32):
    for rep in range(reps if n > 1 else 3 * reps):
        t0, r = batch(cfg, n); log_(kind="batch", n=n, rep=rep, makespan=max(x.get("t1", np.nan) for x in r) - t0, done=sum(x["state"] == "DONE" for x in r), states=[x["state"] for x in r], tries=sum(x["tries"] for x in r), errors=[x.get("error") for x in r if x.get("error")], stages=[dict(stage=s["stage"], s=s["s"]) for x in r for s in x["stages"]], sites=[x.get("site") for x in r], finish=[bool(x["spec"].get("finish")) for x in r], jobs=[x["t1"] - x["t0"] for x in r if "t1" in x])
topo.down(cfg)
for m in ("mesh", "dream"):
    for rep in range(reps):
        cfg = load(); cfg["fabric"]["mode"] = m; os.environ["DREAMBED_SET"] = f"fabric.mode={m}"; start(cfg); A = []; stop_ = []
        def watch():
            with in_ns("cloud"):
                while not stop_: T = http("GET", cloud_ip(cfg), 9000, "/twins")[1]; A.append((time.time(), {s: float(np.median([t["aoi"] for t in T.values() if t["site"] == s])) for s in sites(cfg)})); time.sleep(.25)
        th = threading.Thread(target=watch); th.start(); R = {}
        w = threading.Thread(target=lambda: R.update(r=batch(cfg, 12, 150))); w.start(); time.sleep(8); tf = time.time(); fault_link(cfg, "ntu-re", "down"); time.sleep(35); tr = time.time(); fault_link(cfg, "ntu-re", "up"); w.join(); time.sleep(3); stop_.append(1); th.join(); t0, r = R["r"]
        log_(kind="cut", mode=m, rep=rep, t_fault=tf - t0, t_repair=tr - t0, aoi=[(round(t - t0, 2), a["ntu"], a["nmsu"]) for t, a in A], done=sum(x["state"] == "DONE" for x in r), states=[x["state"] for x in r], sites=[x.get("site") for x in r], makespan=max(x.get("t1", t0 + 150) for x in r) - t0, errors=[x.get("error") for x in r if x.get("error")]); topo.down(cfg)
