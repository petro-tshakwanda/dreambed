"""E6: federated training of the quality model over the emulated WAN. NTU computes four times slower than UNM."""
from util import *
from dreambed import fl, qc, process as pr
from dreambed.cli import PY
log_ = Log("e6"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3; T = 60; os.environ["DREAMBED_SET"] = ""
cfg = load(); XT, YT = qc.dataset(list(pr.MODELS), 250, 4242); f1 = lambda w: qc.macro_f1(YT, qc.predict(w, XT)); start(cfg, net_only=True); ag = fl.Aggregator()
with in_ns("cloud"): serve(cloud_ip(cfg), 9000, ag.routes(), "media", block=False)
for rep in range(reps):                                              # references that need no network
    D = {s: fl.local_data(cfg, s) for s in sites(cfg)}
    for s in sites(cfg):
        w = qc.init(rep)
        for n in range(60): w = fl.local_round(w, D[s], n >= 15, n + 100 * rep)
        log_(kind="local", site=s, rep=rep, f1=f1(w))
for cut in (0, 1):
    for mode, semi in (("sync", "sup"), ("sync", "semi"), ("async", "sup"), ("async", "semi")):
        if cut and semi == "sup": continue
        for rep in range(reps):
            P = {s: subprocess.Popen(["ip", "netns", "exec", f"edge-{s}", PY, "-m", "dreambed.fl", s, mode, str(T), semi], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT, "OPENBLAS_NUM_THREADS": "1"}) for s in sites(cfg)}
            for p in P.values(): p.stdout.readline()
            ag.reset(mode, 4)
            for p in P.values(): p.stdin.write("\n"); p.stdin.flush()
            if cut: time.sleep(15); [fault_link(cfg, f"ntu-{u}", "down") for u in cfg["underlays"]]; time.sleep(25); [fault_link(cfg, f"ntu-{u}", "up") for u in cfg["underlays"]]
            r = [json.loads(p.communicate(timeout=T + 80)[0] or "{}") for p in P.values()]; h = [x for x in ag.hist if x[0] <= T]; pick = h[::max(1, len(h) // 60)] + [h[-1]]
            log_(kind="fl", cut=cut, mode=mode, data=semi, rep=rep, updates=len(h) - 1, curve=[(round(t, 2), round(f1(qc.unflat(w)), 4)) for t, w in pick], clients=r); time.sleep(4)
topo.down(cfg)
