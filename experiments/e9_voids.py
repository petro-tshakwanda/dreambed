"""E9: a blind spot that the testbed exposed. Detection of internal voids by width, for two training distributions."""
from util import *
from dreambed import cli, qc, process as pr
log_ = Log("e9"); cfg = load(); rng = np.random.default_rng(3)
for name, rg in (("narrow", (2.5, 6.0)), ("wide", (2.5, 14.0))):
    qc.VOID_MM = rg; r, w = cli.train(cfg, save=False); q = qc.quantise(w); log_(train=name, kind="model", **r)
    for d in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14):
        hit = n = 0
        for i in range(200):
            m = list(pr.MODELS)[i % 5]; M = pr.MODELS[m]; L = pr.parse(pr.coupon(rng.uniform(32, 40), 4, 8, seed=i)); seg = L[rng.integers(8)][0]; plan = pr.raster(seg); im, _ = pr.photograph(pr.raster(seg, rng=rng, noise=M["flow"], keep=(lambda X, Y: (abs(X - 24) > d / 2) | (abs(Y - 24) > d / 2)) if d else None), M["look"], rng); v = qc.judge(qc.infer(q, qc.patches(im, plan))[0]); hit += v["missing"] >= r["thresholds"][0] or v["surplus"] >= r["thresholds"][1]; n += 1
        log_(train=name, kind="void", width=d, detected=hit / n)
