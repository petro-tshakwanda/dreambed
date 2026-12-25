"""Measurement helpers shared by all experiments."""
import json, os, socket, struct, subprocess, sys, threading, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dreambed.common import *
from dreambed import topo
from dreambed.cli import in_ns, start, order, fault_link, fault_printer

OUT = os.path.abspath(os.environ.get("DREAMBED_RESULTS", f"{ROOT}/results")); os.makedirs(OUT, exist_ok=True)


class Log:
    def __init__(s, name): s.f = open(f"{OUT}/{name}.jsonl", "w")
    def __call__(s, **k): s.f.write(json.dumps(k, default=float) + "\n"); s.f.flush(); print(json.dumps(k, default=float)[:220], flush=True)


class Flow:
    """Constant-rate UDP stream between two namespaces in one slice. All hosts share a clock, so delays are one-way."""
    def __init__(s, cfg, a, b, bip, slice_="control", hz=100, size=120, port=5300):
        s.hz, s.size, s.n, s.rx, s.tx, s.run = hz, size, 0, {}, [], True
        with in_ns(b): s.r = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.r.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.r.bind((bip, port)); s.r.settimeout(.2)
        with in_ns(a): s.t = mark(socket.socket(socket.AF_INET, socket.SOCK_DGRAM), slice_)
        s.dst = (bip, port); s.th = [threading.Thread(target=f, daemon=True) for f in (s._rx, s._tx)]; [t.start() for t in s.th]
    def _tx(s):
        t = time.monotonic(); pad = b"x" * (s.size - 12)
        while s.run:
            x = time.time(); s.tx.append(x)
            try: s.t.sendto(struct.pack("!Id", s.n, x) + pad, s.dst)
            except OSError: pass
            s.n += 1; t += 1 / s.hz; d = t - time.monotonic(); d > 0 and time.sleep(d)
    def _rx(s):
        while s.run:
            try: d = s.r.recv(2048)
            except socket.timeout: continue
            n, x = struct.unpack("!Id", d[:12]); s.rx.setdefault(n, time.time() - x)
    def stop(s): time.sleep(.5); s.run = False; [t.join() for t in s.th]; s.r.close(); s.t.close(); return s
    def table(s): return np.array([(x, s.rx.get(i, np.nan)) for i, x in enumerate(s.tx)])


def outage(tab, t0, win=.5):
    """Seconds from the fault until delivery is back above 90 % for one window; None if it never is."""
    t, ok = tab[:, 0] - t0, ~np.isnan(tab[:, 1]); a = t >= 0; t, ok = t[a], ok[a]
    if len(t) == 0: return None
    for i in np.flatnonzero(ok):
        w = (t >= t[i]) & (t < t[i] + win)
        if ok[w].mean() >= .9: return float(t[i])
    return None


def iperf(cfg, a, b, bip, secs, slice_, streams=1, udp=None, rev=False, port=5300, netserver=True):
    """Goodput in Mbit/s measured by the receiver."""
    sv = subprocess.Popen(["ip", "netns", "exec", b, "iperf3", "-s", "-1", "-p", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(.3)
    r = subprocess.run(["ip", "netns", "exec", a, "timeout", str(secs + 8), "iperf3", "-c", bip, "-p", str(port), "-t", str(secs), "-P", str(streams), "-S", str(DSCP[slice_] << 2), "-J"] + (["-u", "-b", f"{udp}M", "-l", "1200"] if udp else []) + (["-R"] if rev else []), capture_output=True, text=True); sv.kill()
    e = json.loads(r.stdout)["end"]; return (e["sum"] if udp else e["sum_received"]), e
def pct(x, *p): x = np.asarray(x, float); x = x[~np.isnan(x)]; return [float(v) for v in np.percentile(x, p)] if len(x) else [None] * len(p)


def settled(cfg, a="ntu", b="nmsu", limit=90):
    """Wait until both directions between two campuses use the terrestrial path again; a trial that starts elsewhere measures nothing."""
    end = time.time() + limit; good = 0
    while time.time() < end:
        r = [subprocess.run(f"ip netns exec edge-{x} ping -Q 0xb8 -c 3 -i 0.05 -W 1 -q {edge_ip(cfg, y)}", shell=True, capture_output=True, text=True).stdout for x, y in ((a, b), (b, a))]
        good = good + 1 if all("= " in o and float(o.split("= ")[1].split("/")[2]) < 16 for o in r) else 0
        if good >= 4: return
        time.sleep(.5)
    raise RuntimeError("network did not return to the terrestrial path")
