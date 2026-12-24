"""Process models: a parametric test coupon and its G-code, deposition, layer imaging and the power side channel.

All devices of one campus share a *physical channel* (<runtime>/phys). It stands for light, heat and touch: a camera sees
the bed, a CMM touches the part and a power meter clamps the cable. It is not a network path and no service reads it.
"""
import json, os
import numpy as np

PX, FIELD = 0.5, 48.0                   # mm per pixel, imaged field in mm
N = int(FIELD / PX)                     # 96 x 96 pixels

# nominal: hot end C, bed C, mm/s; noise: relative flow noise; look: (gain, offset, noise, blur, light gradient) of the camera
MODELS = {
    "prusa-xl":    dict(hot=215, bed=60, speed=80,  flow=.02, look=(150, 45, 5, 1, 15)),
    "hyrel":       dict(hot=220, bed=65, speed=35,  flow=.05, look=(110, 75, 10, 2, 30)),
    "ender3":      dict(hot=205, bed=60, speed=50,  flow=.04, look=(125, 30, 12, 1, 45)),
    "bambu-x1c":   dict(hot=220, bed=60, speed=150, flow=.02, look=(165, 60, 4, 1, 5)),
    "creality-k1": dict(hot=220, bed=60, speed=140, flow=.03, look=(95, 100, 9, 1, -35)),
}


def coupon(size=36.0, hole=5.0, layers=8, speed=60, flange=True, seed=0):
    """Slice a square coupon with four holes. Returns G-code text (Marlin dialect, absolute XY, relative E)."""
    r = np.random.default_rng(seed); c = FIELD / 2; g = [f"; DREAM coupon size={size} hole={hole} layers={layers}", "M104 S215", "M140 S60", "G28", "M109 S215", "M190 S60", "M83"]
    off = size / 4 * (1 + .1 * r.uniform(-1, 1)); holes = [(c + a * off, c + b * off, hole / 2) for a in (-1, 1) for b in (-1, 1)]
    for l in range(layers):
        half = size / 2 - (2.0 if flange and l >= layers // 2 else 0); lo, hi = c - half, c + half; g += [f";LAYER:{l}", f"G0 Z{0.2 * (l + 1):.2f} F600"]
        for k in np.arange(lo + PX / 2, hi, PX):                # rectilinear infill, direction alternates per layer
            cuts = sorted((q - np.sqrt(R * R - (k - p) ** 2), q + np.sqrt(R * R - (k - p) ** 2)) for x, y, R in holes for p, q in [((y, x) if l % 2 == 0 else (x, y))] if abs(k - p) < R)
            a = lo
            for u, v in cuts + [(hi, hi)]:
                if u - a > .3:
                    P, Q = ((a, k), (u, k)) if l % 2 == 0 else ((k, a), (k, u))
                    g += [f"G0 X{P[0]:.2f} Y{P[1]:.2f} F9000", f"G1 X{Q[0]:.2f} Y{Q[1]:.2f} E{(u - a) * .0333:.4f} F{speed * 60}"]
                a = v
    return "\n".join(g + ["M104 S0", "M140 S0", "M84"]) + "\n"


def parse(g):
    """G-code -> list of layers, each an array of extruding segments (x0, y0, x1, y1, e, mm/s) plus travel length."""
    L, x, y, f, cur, travel = [], 0., 0., 50., None, 0.
    for ln in g.splitlines():
        if ln.startswith(";LAYER:"): cur = []; travel = 0.; L.append([cur, 0.]); continue
        w = ln.split(";")[0].split()
        if not w or w[0] not in ("G0", "G1"): continue
        a = {t[0]: float(t[1:]) for t in w[1:]}; X, Y = a.get("X", x), a.get("Y", y); f = a.get("F", f * 60) / 60
        if cur is not None and "E" in a: cur.append((x, y, X, Y, a["E"], f))
        elif cur is not None: L[-1][1] += np.hypot(X - x, Y - y)
        x, y = X, Y
    return [(np.array(s).reshape(-1, 6), t) for s, t in L]


def raster(seg, flow=1.0, dx=0.0, keep=None, rng=None, noise=0.0):
    """Deposited material on the pixel grid. flow < 1 leaves gaps, keep(xmid, ymid) can suppress deposition (a void)."""
    m = np.zeros((N, N), np.float32); L = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1]); n = np.maximum(2, (L / (PX / 2)).astype(int)); k = np.repeat(np.arange(len(seg)), n)
    t = (np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n) + .5) / n[k]
    X, Y = seg[k, 0] + (seg[k, 2] - seg[k, 0]) * t + dx, seg[k, 1] + (seg[k, 3] - seg[k, 1]) * t; a = np.ones(len(k), bool)
    q = flow * (1 + (noise * rng.standard_normal(len(seg)) if rng is not None else np.zeros(len(seg))))
    if rng is not None: a &= (q[k] >= .93) | (rng.random(len(k)) < q[k] ** 2)       # under-extruded strands break up into gaps
    if keep is not None: a &= keep(X, Y)
    i, j = (Y[a] / PX).astype(int), (X[a] / PX).astype(int); ok = (i >= 0) & (j >= 0) & (i < N) & (j < N); m[i[ok], j[ok]] = 1
    return m


def photograph(dep, look, rng, strings=0):
    """Top-down layer image. Material is brighter than the bed; gain, offset, noise, blur and light depend on the printer cell."""
    g, o, s, b, lg = look; v = dep.copy()
    for _ in range(strings):                                      # stringing: thin material where none is expected
        a, c = rng.uniform(4, N - 4, 2), rng.uniform(4, N - 4, 2); t = np.linspace(0, 1, 2 * N); v[(a[0] + (c[0] - a[0]) * t).astype(int), (a[1] + (c[1] - a[1]) * t).astype(int)] = 1
    truth = v.copy(); im = v * g + o + lg * np.linspace(-1, 1, N)[None, :]
    for _ in range(b): im = (im + np.roll(im, 1, 0) + np.roll(im, -1, 0) + np.roll(im, 1, 1) + np.roll(im, -1, 1)) / 5
    im += rng.normal(0, s, im.shape) + rng.normal(0, s / 2, (N, 1))
    return np.clip(im, 0, 255).astype(np.uint8), truth


def layer_time(seg, travel, speed_scale=1.0):
    """Seconds to print one layer, with a fixed corner penalty per segment instead of a full look-ahead planner."""
    return float((np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1]) / (seg[:, 5] * speed_scale)).sum() + travel / 150 + .02 * len(seg))


def layer_energy(seconds, extruded_mm, hot, bed, ambient=23.0):
    """Joules per layer: electronics and fans, heat losses of hot end and bed, and melting of the filament fed."""
    return seconds * (14 + .055 * (hot - ambient) + 1.1 * (bed - ambient)) + extruded_mm * 9.0


class Phys:
    """The physical channel."""
    def __init__(self, cfg): self.d = f"{cfg['runtime_dir']}/phys"; os.makedirs(self.d, exist_ok=True)
    def put(self, name, meta, **arr):
        f = f"{self.d}/{name}"; np.savez(f + ".tmp.npz", meta=json.dumps(meta), **arr); os.replace(f + ".tmp.npz", f + ".npz")
    def get(self, name):
        try:
            with np.load(f"{self.d}/{name}.npz") as z: return json.loads(str(z["meta"])), {k: z[k] for k in z.files if k != "meta"}
        except (FileNotFoundError, ValueError, KeyError, EOFError, OSError): return None, None
