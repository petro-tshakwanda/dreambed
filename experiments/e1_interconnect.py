"""E1: five ways to interconnect the campuses under five faults. A 100 packet/s control stream runs NTU -> NMSU and back.

Usage: e1_interconnect.py [reps] [mode ...]"""
from util import *
reps = int(sys.argv[1]) if len(sys.argv) > 1 else 10; modes = sys.argv[2:] or ["hub", "mesh", "ospf", "ospf-bfd", "ospf-tuned", "dream"]
FAULTS = {
    "cut": lambda c: fault_link(c, "ntu-re", "down"),
    "gigapop": lambda c: [fault_link(c, f"{s}-re", "down") for s in sites(c)],
    "double": lambda c: [fault_link(c, "ntu-re", "down"), fault_link(c, "nmsu-ntn", "down")],
    "brownout": lambda c: fault_link(c, "ntu-re", "set", loss=.1, burst=3),
    "slow": lambda c: fault_link(c, "ntu-re", "set", delay_ms=150)}
log_ = Log("e1" if len(sys.argv) < 3 else "e1-" + "-".join(modes))
for m in modes:
    cfg = load(); cfg["fabric"]["mode"] = m; os.environ["DREAMBED_SET"] = f"fabric.mode={m}"; start(cfg, net_only=True); time.sleep(60 if m == "ospf" else 12)
    for f, inject in FAULTS.items():
        if m == "ospf" and f in ("brownout", "slow"): continue              # hello packets still pass: same (absent) reaction as ospf-bfd
        n = min(3, reps) if m in ("hub", "mesh", "ospf") else reps; T = 60 if m == "ospf" else 12
        for rep in range(n):
            settled(cfg)
            A = Flow(cfg, "edge-ntu", "edge-nmsu", edge_ip(cfg, "nmsu")); B = Flow(cfg, "edge-nmsu", "edge-ntu", edge_ip(cfg, "ntu")); time.sleep(2); t0 = time.time(); inject(cfg); time.sleep(T); A.stop(); B.stop()
            r = {}
            for d, x in (("fwd", A), ("rev", B)):
                t = x.table(); t = t[t[:, 0] < t[-1, 0] - .4]; pre = t[t[:, 0] < t0]; post = t[t[:, 0] >= t0]; late = t[t[:, 0] >= t0 + T - 3]
                r[d] = dict(outage=outage(t, t0), loss=float(np.isnan(post[:, 1]).mean()), late_loss=float(np.isnan(late[:, 1]).mean()), pre=pct(pre[:, 1] * 1e3, 50, 99), late=pct(late[:, 1] * 1e3, 50, 99))
            log_(mode=m, fault=f, rep=rep, T=T, **r)
            for s in sites(cfg):
                for u in cfg["underlays"]: fault_link(cfg, f"{s}-{u}", "up"); fault_link(cfg, f"{s}-{u}", "reset")
            time.sleep(50 if m == "ospf" else 12 if m in ("ospf-bfd", "dream") else 1)
    topo.down(cfg)
