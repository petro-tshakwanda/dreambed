"""Federated, semi-supervised training of the quality model across campuses.

The aggregator (cloud) supports synchronous FedAvg and staleness-aware asynchronous aggregation: an update computed from
version v0 and applied at version v is weighted by (1 + v - v0)^-a. Each client trains on a few labelled layers of its own
printers plus confident pseudo labels on unlabelled ones. Images never leave the campus.

  client process:  python -m dreambed.fl <site> <mode> <seconds> [semi]
"""
import json, os, sys, threading, time
import numpy as np
from .common import *
from . import process as pr, qc

SLOW = dict(unm=1.0, nmsu=1.3, nmt=1.8, ntu=4.0)           # relative compute time of the campus edge node


def looks(cfg, s): return [d["model"] for d in cfg["devices"][s] if d["kind"] == "printer"]


class Aggregator:
    A, ETA = .5, .35
    def __init__(s, mode="async", n=4): s.lk = threading.Condition(); s.reset(mode, n)
    def reset(s, mode, n): s.mode, s.n, s.w, s.v, s.buf, s.hist, s.t0 = mode, n, qc.flat(qc.init(0)), 0, {}, [], time.time(); s.hist.append((0, s.w.copy()))
    def get(s, r): return 200, np.float32(s.w).tobytes(), "application/octet-stream"
    def put(s, r):
        site, v0 = r.headers["X-Site"], int(r.headers["X-Version"]); d = np.frombuffer(r.body, np.float32)
        if d.shape != s.w.shape or not np.isfinite(d).all(): return 400, {"error": "malformed update"}
        with s.lk:
            if s.mode == "async": s.w = s.w + s.ETA * (1 + s.v - v0) ** -s.A * d; s.v += 1; s.hist.append((time.time() - s.t0, s.w.copy()))
            else:
                s.buf[site] = d
                if len(s.buf) >= s.n: s.w = s.w + np.mean(list(s.buf.values()), 0); s.buf = {}; s.v += 1; s.hist.append((time.time() - s.t0, s.w.copy())); s.lk.notify_all()
                else:
                    t = s.v; s.lk.wait_for(lambda: s.v > t, 60)
        return 200, {"v": s.v}
    def routes(s): return {("GET", "/fl/model"): s.get, ("GET", "/fl/version"): lambda r: (200, {"v": s.v}), ("POST", "/fl/update"): s.put}


def local_data(cfg, site, labelled=20, unlabelled=120):
    k = sid(cfg, site) * 100; XL, YL = qc.dataset(looks(cfg, site), labelled, k); XU, _ = qc.dataset(looks(cfg, site), unlabelled, k + 1); return XL, YL, XU


def local_round(w, data, semi, seed, epochs=3, lr=.03):
    XL, YL, XU = data; X, Y, sw = XL, YL, np.ones(len(XL), np.float32)
    if semi:
        y, m = qc.pseudo(w, XU); r = np.random.default_rng(seed); i = np.flatnonzero(m); i = np.concatenate([r.permutation(i[y[i] == c])[:n] for c, n in ((0, 1200), (1, 600), (2, 600))]) if len(i) else i
        X, Y, sw = np.vstack([XL, XU[i]]), np.concatenate([YL, y[i]]), np.concatenate([sw, np.full(len(i), .5, np.float32)])
    return qc.train(w, X, Y, epochs, lr, seed=seed, sw=sw)


def client(site, mode, secs, semi, step=.3):
    cfg = load(); D = local_data(cfg, site); c = cloud_ip(cfg); print("ready", flush=True); sys.stdin.readline(); end = time.time() + secs; n = 0; fail = 0
    while time.time() < end:
        try:
            v = http("GET", c, 9000, "/fl/version", slice_="media", timeout=3)[1]["v"]; w0 = np.frombuffer(http("GET", c, 9000, "/fl/model", slice_="media", timeout=5, raw=True)[1], np.float32); t = time.time()
            w = qc.flat(local_round(qc.unflat(w0), D, semi and v >= (15 if mode == "sync" else 60), n)); time.sleep(max(0, step * SLOW[site] - (time.time() - t)))
            http("POST", c, 9000, "/fl/update", (w - w0).astype(np.float32).tobytes(), "media", 65, {"X-Site": site, "X-Version": str(v)}); n += 1
        except OSError: fail += 1; time.sleep(.3)
    print(json.dumps(dict(site=site, rounds=n, failed=fail)), flush=True)


if __name__ == "__main__": client(sys.argv[1], sys.argv[2], float(sys.argv[3]), len(sys.argv) > 4 and sys.argv[4] == "semi")
