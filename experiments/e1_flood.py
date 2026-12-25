"""E1b: how the flooding of link costs affects recovery. periodic: every tenth probe (500 ms), as in E1. immediate: with the next probe after a change."""
from util import *
reps = int(sys.argv[1]) if len(sys.argv) > 1 else 10; log_ = Log("e1_flood")
for flood in ("periodic", "immediate"):
    cfg = load(); cfg["fabric"].update(mode="dream", flood=flood); os.environ["DREAMBED_SET"] = f"fabric.mode=dream,fabric.flood={flood}"; start(cfg, net_only=True); time.sleep(12)
    for fault, cut in (("cut", ("ntu-re",)), ("double", ("ntu-re", "nmsu-ntn"))):
        for rep in range(reps):
            settled(cfg); time.sleep(np.random.default_rng(rep).uniform(0, .5))
            A = Flow(cfg, "edge-ntu", "edge-nmsu", edge_ip(cfg, "nmsu")); B = Flow(cfg, "edge-nmsu", "edge-ntu", edge_ip(cfg, "ntu")); time.sleep(2); t0 = time.time(); [fault_link(cfg, x, "down") for x in cut]; time.sleep(5); r = {}
            for d, x in (("fwd", A), ("rev", B)): x.stop(); t = x.table(); r[d] = outage(t[t[:, 0] < t[-1, 0] - .4], t0)
            log_(flood=flood, fault=fault, rep=rep, **r); [fault_link(cfg, x, "up") for x in cut]; time.sleep(8)
    topo.down(cfg)
