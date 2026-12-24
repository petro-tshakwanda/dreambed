"""E2: isolation of slices on a congested campus uplink (NMSU -> UNM, 50 Mbit/s access link, media flows want all of it)."""
from util import *
log_ = Log("e2"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 10
for name, qos, load_ in (("idle", "htb", 0), ("fifo", "fifo", 1), ("htb", "htb", 1)):
    cfg = load(); cfg["fabric"]["mode"] = "mesh"; os.environ["DREAMBED_SET"] = "fabric.mode=mesh"; start(cfg, net_only=True, qos=qos); C = cloud_ip(cfg)
    for rep in range(reps):
        th = None; R = {}
        if load_: th = threading.Thread(target=lambda: R.update(g=iperf(cfg, "edge-nmsu", "cloud", C, 12, "media", streams=8)[0]["bits_per_second"] / 1e6)); th.start(); time.sleep(3)
        A = Flow(cfg, "edge-nmsu", "edge-unm", edge_ip(cfg, "unm"), "control", hz=100); B = Flow(cfg, "edge-ntu", "cloud", C, "telemetry", hz=50); D = Flow(cfg, "edge-nmsu", "edge-nmt", edge_ip(cfg, "nmt"), "telemetry", hz=200, size=400); time.sleep(8)
        r = {k: dict(zip(("p50", "p99", "p999"), pct(x.stop().table()[:-60, 1] * 1e3, 50, 99, 99.9)), loss=float(np.isnan(x.table()[:-60, 1]).mean())) for k, x in (("control", A), ("telemetry", D))}; B.stop(); th and th.join(); log_(case=name, rep=rep, media=R.get("g"), **r)
    topo.down(cfg)
