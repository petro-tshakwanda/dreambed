"""One brownout seen packet by packet (figure): NTU's terrestrial link loses 10 % of its packets in bursts from t = 0 to 20 s."""
from util import *
log_ = Log("e1_trace")
for m in ("ospf-tuned", "dream"):
    cfg = load(); cfg["fabric"]["mode"] = m; os.environ["DREAMBED_SET"] = f"fabric.mode={m}"; start(cfg, net_only=True); time.sleep(15); settled(cfg)
    A = Flow(cfg, "edge-ntu", "edge-nmsu", edge_ip(cfg, "nmsu")); time.sleep(5); t0 = time.time(); fault_link(cfg, "ntu-re", "set", loss=.1, burst=3); time.sleep(20); fault_link(cfg, "ntu-re", "reset"); time.sleep(12); t = A.stop().table()
    log_(mode=m, trace=[(round(a - t0, 3), None if np.isnan(b) else round(b * 1e3, 2)) for a, b in t]); topo.down(cfg)
