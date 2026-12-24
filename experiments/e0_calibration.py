"""E0: does the link emulator impose what it is told to? Configured against measured delay, loss and rate on one access link."""
from util import *
cfg = load(); start(cfg, net_only=True); log_ = Log("e0"); L = "ntu-re"; s = "gw-ntu"; hub = "100.64.1.17"
def ping(n, i): o = sh(f"ip netns exec {s} ping -q -c {n} -i {i} {hub}", check=False); return float(o.split("% packet loss")[0].split()[-1]) / 100, [float(x) for x in o.split("= ")[1].split()[0].split("/")] if "= " in o else None
for d in (0.5, 1, 2.5, 5, 10, 25, 50, 100):
    link_ctl(cfg, f"set {L} both rate_mbit=100 delay_ms={d} jitter_ms=0 loss=0")
    for rep in range(5): p, r = ping(100, .02); log_(kind="delay", set=2 * d, rtt=r[1], mdev=r[3], rep=rep)
for p in (0.001, .005, .01, .02, .05, .1, .2):
    link_ctl(cfg, f"set {L} both rate_mbit=100 delay_ms=1 loss={p} burst=3")
    for rep in range(5): a = [int(x) for x in link_ctl(cfg, f"stat {L}").split()]; ping(2000, .002); b = [int(x) for x in link_ctl(cfg, f"stat {L}").split()]; d = [y - x for x, y in zip(a, b)]; log_(kind="loss", set=p, got=d[2] / (d[0] + d[2]), n=d[0] + d[2], rep=rep)
for m in (5, 10, 20, 50, 80):
    link_ctl(cfg, f"set {L} both rate_mbit={m} delay_ms=1 loss=0 buf_ms=50")
    for rep in range(5):
        sv = subprocess.Popen(["ip", "netns", "exec", "u-abqg", "iperf3", "-s", "-1"], stdout=subprocess.DEVNULL); time.sleep(.3); r = json.loads(sh(f"ip netns exec {s} iperf3 -c {hub} -u -b {m * 1.3}M -l 1400 -t 4 -J")); sv.wait()
        log_(kind="rate", set=m, got=r["end"]["sum"]["bits_per_second"] * (1 - r["end"]["sum"]["lost_percent"] / 100) / 1e6 * 1442 / 1400, rep=rep)
topo.down(cfg)
