"""E8: model-level studies that need no network: slice controller (DQN), supply-chain twin, cost of verifiable inference."""
import time
from util import *
from dreambed import qc, slicing_env as se, supply, process as pr
log_ = Log("e8")
for seed in range(5):
    ag = se.train(120, seed)
    for n, p in (("static", se.static), ("reactive", se.reactive), ("dqn", ag.act)): x = se.evaluate(p, 30, 9000); log_(kind="slicing", policy=n, seed=seed, reward=x[:, 0].mean(), late=x[:, 1].mean(), media=x[:, 2].mean())
for pol, age in (("home", 0), ("twin", 0), ("twin", .5), ("twin", 2), ("twin", 8), ("twin", 24)):
    for seed in range(40): log_(kind="supply", policy=pol, age=age, seed=seed, **supply.simulate(pol, age, seed=seed))
with np.load(f"{ROOT}/models/qc.npz") as z: w = {k: z[k] for k in qc.KEYS}
rng = np.random.default_rng(0)
for hid in (64, 256, 1024, 2048):
    W = {**w, "W1": rng.normal(0, .1, (hid, qc.D)).astype(np.float32), "b1": np.zeros(hid, np.float32), "W2": rng.normal(0, .1, (3, hid)).astype(np.float32)} if hid != 64 else w; q = qc.quantise(W); qc.HID = hid
    X, _ = qc.dataset(list(pr.MODELS), 8, 3); ti, tv, bad = [], [], 0
    for rep in range(30):
        t = time.perf_counter(); s, tr = qc.infer(q, X); ti.append(time.perf_counter() - t); t = time.perf_counter(); ok = qc.verify(q, X, s, tr); tv.append(time.perf_counter() - t); assert ok
        for _ in range(10): b = dict(tr); b["a"] = tr["a"].copy(); b["a"][rng.integers(len(X)), rng.integers(hid)] += int(rng.integers(1, 1000)); bad += not qc.verify(q, X, s, b)
    log_(kind="verify", hidden=hid, n=len(X), infer_ms=np.median(ti) * 1e3, verify_ms=np.median(tv) * 1e3, caught=bad / 300)
