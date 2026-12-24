"""Layer-wise quality control: patch classifier, pseudo-labelling, verifiable inference.

A layer image is cut into 8x8 pixel (4x4 mm) patches. Input: normalised image patch and the patch the G-code asked for.
Output: 0 as designed, 1 missing material, 2 surplus material.
"""
import numpy as np
from .common import canon, sha
from . import process as pr

B = 8; H = pr.N // B; D = 2 * B * B; C = 3; HID = 64; KEYS = ("W1", "b1", "W2", "b2")


def patches(im, plan):
    x = im.astype(np.float32); x = (x - np.median(x)) / (x.std() + 1e-3)
    f = lambda a: a.reshape(H, B, H, B).swapaxes(1, 2).reshape(H * H, B * B)
    return np.hstack([f(x), f(plan.astype(np.float32)) * 2 - 1])


def labels(truth, plan):
    f = lambda a: a.reshape(H, B, H, B).swapaxes(1, 2).reshape(H * H, B * B)
    t, p = f(truth), f(plan); miss, sur = ((p > 0) & (t == 0)).sum(1), ((p == 0) & (t > 0)).sum(1); y = np.zeros(H * H, np.int64)
    y[miss >= 10] = 1; y[(sur >= 6) & (sur > miss)] = 2; return y


VOID_MM = (2.5, 14.0)                                # widths of training voids; e9 shows what a narrower range misses


def sample(model, rng, defect=None):
    """One synthetic layer: returns (image, plan raster, truth raster)."""
    M = pr.MODELS[model]; L = pr.parse(pr.coupon(rng.uniform(26, 40), rng.uniform(3, 8), 2, seed=int(rng.integers(1 << 30)))); seg = L[rng.integers(2)][0]; plan = pr.raster(seg)
    d = defect if defect is not None else rng.choice(["none", "under", "void", "shift", "string"], p=[.4, .2, .15, .15, .1]); kw = dict(rng=rng, noise=M["flow"]); st = 0
    if d == "under": kw["flow"] = rng.uniform(.55, .85)
    elif d == "void": x, y, w = *rng.uniform(14, 34, 2), rng.uniform(*VOID_MM); kw["keep"] = lambda X, Y: (abs(X - x) > w / 2) | (abs(Y - y) > w / 2)
    elif d == "shift": kw["dx"] = rng.choice([-1, 1]) * rng.uniform(1, 3)
    elif d == "string": st = int(rng.integers(2, 6))
    im, truth = pr.photograph(pr.raster(seg, **kw), M["look"], rng, st); return im, plan, truth


def dataset(models, n, seed):
    rng = np.random.default_rng(seed); X, Y = [], []
    for i in range(n):
        im, plan, truth = sample(models[i % len(models)], rng); X.append(patches(im, plan)); Y.append(labels(truth, plan))
    return np.concatenate(X), np.concatenate(Y)


# ------------------------------------------------------------- the model
def init(seed=0):
    r = np.random.default_rng(seed)
    return dict(W1=(r.normal(0, np.sqrt(2 / D), (HID, D))).astype(np.float32), b1=np.zeros(HID, np.float32), W2=(r.normal(0, np.sqrt(2 / HID), (C, HID))).astype(np.float32), b2=np.zeros(C, np.float32))
def forward(w, X): h = np.maximum(X @ w["W1"].T + w["b1"], 0); return h, h @ w["W2"].T + w["b2"]
def softmax(z): e = np.exp(z - z.max(1, keepdims=True)); return e / e.sum(1, keepdims=True)
def predict(w, X): return forward(w, X)[1].argmax(1)
def flat(w): return np.concatenate([w[k].ravel() for k in KEYS])
def unflat(v):
    o, i = {}, 0
    for k, s in zip(KEYS, ((HID, D), (HID,), (C, HID), (C,))): n = int(np.prod(s)); o[k] = v[i:i + n].reshape(s).astype(np.float32); i += n
    return o


def train(w, X, Y, epochs=1, lr=.05, bs=128, seed=0, weight=(1, 2, 3), sw=None, mom=None):
    r = np.random.default_rng(seed); w = {k: v.copy() for k, v in w.items()}; m = mom or {k: np.zeros_like(v) for k, v in w.items()}; cw = np.array(weight, np.float32); T = np.eye(C, dtype=np.float32)
    for _ in range(epochs):
        for idx in np.array_split(r.permutation(len(X)), max(1, len(X) // bs)):
            x, y = X[idx], Y[idx]; h, z = forward(w, x); s = cw[y] * (sw[idx] if sw is not None else 1); g = (softmax(z) - T[y]) * (s / max(s.sum(), 1e-6))[:, None]; d = (g @ w["W2"]) * (h > 0)
            for k, G in (("W2", g.T @ h), ("b2", g.sum(0)), ("W1", d.T @ x), ("b1", d.sum(0))): m[k] = .9 * m[k] + G; w[k] -= lr * m[k]
    return w


def macro_f1(y, p):
    f = []
    for c in range(C): tp = ((y == c) & (p == c)).sum(); f.append(2 * tp / max(1, (y == c).sum() + (p == c).sum()))
    return float(np.mean(f))


def pseudo(w, X, tau=.95):
    """Confidence-thresholded pseudo labels. Returns (labels, mask)."""
    q = softmax(forward(w, X)[1]); return q.argmax(1), q.max(1) >= tau


# ------------------------------------------------- verifiable inference
P = (1 << 26) - 5                                   # prime modulus of the Freivalds check
S = 256                                             # fixed-point scale


def quantise(w):
    q = {k: np.rint(w[k] * S * (S if k[0] == "b" else 1)).astype(np.int64) for k in KEYS}
    q["b2"] = np.rint(w["b2"] * S * S).astype(np.int64); return q
def commit(q): return sha(b"".join(q[k].tobytes() for k in KEYS))


def infer(q, X):
    """Integer inference. Returns the class scores and the trace that the verifier needs."""
    x = np.rint(X * S).astype(np.int64); a = x @ q["W1"].T; h = np.maximum(a + q["b1"], 0) // S; z = h @ q["W2"].T
    return z + q["b2"], dict(a=a, z=z)


def verify(q, X, scores, trace, rng=None, reps=1):
    """Freivalds: tests A = X W' with a random vector in O(n d + h d) instead of O(n h d). A wrong product passes with
    probability at most 1/P per repetition. The cheap non-linear part is recomputed exactly."""
    rng = rng or np.random.default_rng(); x = np.rint(X * S).astype(np.int64); a, z = trace["a"], trace["z"]
    if a.shape != (len(x), HID) or z.shape != (len(x), C): return False
    h = np.maximum(a + q["b1"], 0) // S
    for _ in range(reps):
        for M, W, R in ((x, q["W1"], a), (h, q["W2"], z)):
            r = rng.integers(0, P, W.shape[0]); v = _dot(W.T % P, r)
            if ((_dot(M % P, v) - _dot(R % P, r)) % P).any(): return False
    return bool((scores == z + q["b2"]).all())


def _dot(A, r):
    """A @ r mod P without overflow: split r into 13-bit halves."""
    return ((A @ (r >> 13)) % P * (1 << 13) + A @ (r & 8191)) % P


# ---------------------------------------------------- layer level decision
def judge(scores):
    y = scores.argmax(1); return dict(missing=int((y == 1).sum()), surplus=int((y == 2).sum()), map=y.reshape(H, H).tolist())
