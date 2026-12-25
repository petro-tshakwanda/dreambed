"""Path agent of a campus gateway: the slice-aware, twin-informed interconnect ("dream" mode).

Every probe interval it measures round-trip time and loss of each (peer, underlay) tunnel. Tunnel costs per slice are
flooded inside the probes, and each gateway computes shortest paths over the campus graph for every slice separately.
A path can therefore be left for three reasons: it is dead, it is lossy, or it is slow, and a campus whose tunnels to
one peer have all failed is reached through a third campus.
"""
import heapq, json, os, select, socket, subprocess, sys, time
from .common import *
from .topo import vx, vx_ip


RELAY_MS = 3.0        # price of one extra decrypt/encrypt hop, so that relays are used for reachability, not for noise


class Path:
    def __init__(s, u, peer, sock, dst, rate, cap):
        s.u, s.peer, s.sock, s.dst, s.rate, s.cap = u, peer, sock, dst, rate, cap
        s.seq = 0; s.sent = {}; s.hist = []; s.rtt = None; s.last = 0; s.up = False; s.since = 0; s.loss = 0.0


def slice_cost(sl, p, gray):
    """One-way cost in milliseconds. Loss is priced by what it does to the slice, capacity only matters to media."""
    c = p.rtt / 2
    if p.loss > gray: c += (3000 if sl == "control" else 2000) * p.loss
    if sl in ("media", "best"): c += 20 * p.cap / p.rate
    return c


def spf(lsdb, src, sl):
    """Dijkstra on the flooded campus graph; returns {destination: (cost, first hop)}."""
    best, q = {}, [(0.0, src, None)]
    while q:
        c, n, fh = heapq.heappop(q)
        if n in best: continue
        best[n] = (c, fh)
        for m, k in lsdb.get(n, {}).get("l", {}).items():
            if m not in best and sl in k: heapq.heappush(q, (c + k[sl] + (RELAY_MS if fh else 0), m, fh or m))
    return best


def main(me):
    cfg = load(); F = cfg["fabric"]; dt = F["probe_ms"] / 1000; S = [s for s in sites(cfg) if s != me]; SL = list(cfg["slices"])
    try: os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))
    except OSError: pass
    cap = max(U["rate_mbit"] for U in cfg["underlays"].values()); P = []
    for u in cfg["underlays"]:
        for r in S:
            k = mark(socket.socket(socket.AF_INET, socket.SOCK_DGRAM), "control"); k.setblocking(False); k.bind((vx_ip(cfg, u, me, r), 5301))
            P.append(Path(u, r, k, (vx_ip(cfg, u, r, me), 5301), link_params(cfg, u, me)["rate_mbit"], cap))
    bysock = {p.sock: p for p in P}; lsdb = {}; myseq = int(time.time() * 1000); installed = {}; dirty = True; nxt = time.monotonic(); n = 0; t_stat = 0; now_ = F.get("flood", "periodic") == "immediate"; flood = fwd = False
    use = {}                                                     # (peer, slice) -> underlay currently used on that hop
    while True:
        now = time.monotonic()
        for k in select.select(list(bysock), [], [], max(0, nxt - now))[0]:
            p = bysock[k]
            for _ in range(20):
                try: m = json.loads(k.recvfrom(4096)[0])
                except (BlockingIOError, ConnectionRefusedError, OSError): break
                if "e" in m:                                     # echo of our probe
                    t0 = p.sent.pop(m["e"], None)
                    if t0 is None: continue
                    x = time.monotonic(); r = (x - t0) * 1000; p.rtt = r if p.rtt is None else 0.8 * p.rtt + 0.2 * r; p.last = x; p.hist.append(1)
                    if not p.up and sum(p.hist[-5:]) >= 5 and (not p.since or x - p.since > F["holddown_s"]):
                        p.up = True; dirty = True;         # the loss history survives, so a flapping path stays expensive
                        log("path_up", peer=p.peer, underlay=p.u, rtt=round(p.rtt, 2))
                else:
                    try: k.sendto(json.dumps({"e": m["s"]}).encode(), p.dst)
                    except OSError: pass
                    for a, l in (m.get("d") or {}).items():
                        if a != me and l["n"] > lsdb.get(a, {"n": 0})["n"]: lsdb[a] = l; dirty = True; fwd = now_
        flood = flood or fwd; fwd = False
        now = time.monotonic()
        if now >= nxt:
            nxt = max(nxt + dt, now); n += 1
            msg = {"d": lsdb} if flood or n % 10 == 0 else {}; flood = False
            for p in P:
                late = 0.2 if p.rtt is None else max(0.03, 3 * p.rtt / 1000)
                for q in [q for q, t in p.sent.items() if now - t > late]: del p.sent[q]; p.hist.append(0)
                del p.hist[:-60]; loss = 1 - sum(p.hist) / len(p.hist) if len(p.hist) >= 20 else 0.0
                if p.up and now - p.last > F["dead_probes"] * dt + (p.rtt or 0) / 1000 + 0.01:
                    p.up = False; p.since = now; dirty = True; log("path_down", peer=p.peer, underlay=p.u, silent_ms=round((now - p.last) * 1000, 1))
                if (loss > F["gray_loss"]) != (p.loss > F["gray_loss"]): dirty = True; log("path_gray" if loss > F["gray_loss"] else "path_clean", peer=p.peer, underlay=p.u, loss=round(loss, 3))
                p.loss = loss; p.seq += 1; p.sent[p.seq] = time.monotonic()
                try: p.sock.sendto(json.dumps({"s": p.seq, **msg}).encode(), p.dst)
                except OSError: pass
            if n % 20 == 0: dirty = True                          # periodic refresh of costs
        if dirty:
            dirty = False; links = {}
            for r in S:
                for sl in SL:
                    c = {p.u: slice_cost(sl, p, F["gray_loss"]) for p in P if p.peer == r and p.up}
                    if not c: use.pop((r, sl), None); continue
                    u = min(c, key=c.get); old = use.get((r, sl))
                    if old in c and c[u] > c[old] * (1 - F["hysteresis"]): u = old
                    # Hysteresis acts on the advertised cost, never on the next hop: all gateways then run plain
                    # shortest paths on the same graph, which cannot loop once the flood has settled.
                    was = lsdb.get(me, {}).get("l", {}).get(r, {}).get(sl)
                    keep = u == old and was is not None and abs(c[u] - was) < max(2.0, F["hysteresis"] * was)
                    use[r, sl] = u; links.setdefault(r, {})[sl] = was if keep else round(c[u], 2)
            if links != lsdb.get(me, {}).get("l"): myseq += 1; lsdb[me] = {"n": myseq, "l": links}; flood = now_
            batch = []
            for sl in SL:
                best = spf(lsdb, me, sl)
                for r in S:
                    fh = best.get(r, (None, None))[1]; key = (sl, r)
                    if fh and not F["relay"]: fh = r if (r, sl) in use else None
                    w = (use[fh, sl], fh) if fh else None
                    if w == installed.get(key): continue
                    T = 100 + cfg["slices"][sl]["id"]
                    batch.append(f"route replace {lan(cfg, r)} via {vx_ip(cfg, w[0], fh, me)} dev {vx(cfg, *w)} table {T}" if w else f"route del {lan(cfg, r)} table {T}")
                    if sl == "best": batch.append(batch[-1].rsplit(" table", 1)[0])
                    installed[key] = w; log("route", slice=sl, dst=r, via=w)
            if batch: subprocess.run(["ip", "-force", "-batch", "-"], input="\n".join(batch) + "\n", text=True, capture_output=True)
        if now - t_stat > 1:
            t_stat = now; f = f"{cfg['runtime_dir']}/path-{me}.json"
            json.dump(dict(t=time.time(), paths=[dict(peer=p.peer, underlay=p.u, up=p.up, rtt=p.rtt and round(p.rtt, 2), loss=round(p.loss, 3)) for p in P],
                           routes={f"{a}>{b}": w for (a, b), w in installed.items()}), open(f + ".tmp", "w")); os.replace(f + ".tmp", f)


if __name__ == "__main__": main(sys.argv[1])
