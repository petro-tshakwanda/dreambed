"""Radio/N6 slicing environment and a small DQN, dependency-free beyond numpy, Gymnasium call signature.

One step = 10 ms. Three slices share R resource blocks whose capacity follows a Gauss-Markov channel. An action selects one of
the share templates. Cost: late control packets (deadline 10 ms), late telemetry (100 ms) and lost media throughput.
"""
import numpy as np

TEMPLATES = np.array([(a, b, 1 - a - b) for a in (.1, .2, .35, .5) for b in (.1, .2, .35) if a + b < .95])


class SliceEnv:
    R, STEPS = 50, 500
    def __init__(s, seed=0): s.r = np.random.default_rng(seed)
    def reset(s, seed=None):
        if seed is not None: s.r = np.random.default_rng(seed)
        s.q = np.zeros(3); s.g = 0.; s.burst = False; s.t = 0; s.a = np.zeros(3); return s.obs(), {}
    def obs(s): return np.concatenate([np.minimum(s.q / 40, 3), s.a / 40, [s.g, float(s.burst)]]).astype(np.float32)
    def step(s, k):
        s.burst = (s.r.random() > .04) if s.burst else (s.r.random() < .015)         # alarm storms: control and telemetry surge together
        s.a = np.array([s.r.poisson(18 if s.burst else 3), s.r.poisson(24 if s.burst else 8), s.r.poisson(32)], float)
        s.g = .95 * s.g + .31 * s.r.normal(); cap = s.R * np.clip(1 + .25 * s.g, .4, 1.6); s.q += s.a; c = TEMPLATES[k] * cap; served = np.minimum(s.q, c); spare = cap - served.sum()
        for i in (0, 1, 2): x = min(spare, s.q[i] - served[i]) * .5; served[i] += x; spare -= x      # half of the unused share can be reclaimed within a step
        s.q -= served; late = np.array([s.q[0], max(0, s.q[1] - 8 * max(c[1], 1))]); s.q[0] = min(s.q[0], 200); s.q[1] = min(s.q[1], 400); s.q[2] = min(s.q[2], 600)
        info = dict(late_control=late[0] / max(1, s.a[0]), media=served[2], late_tel=late[1]); s.t += 1
        return s.obs(), float(-(min(2, late[0] / 10) * 2 + min(2, late[1] / 20) + .5 * min(1, s.q[2] / 200))), False, s.t >= s.STEPS, info


def static(o): return int(np.argmin(abs(TEMPLATES - [.2, .2, .6]).sum(1)))
def reactive(o): d = np.maximum(o[:3] + o[3:6], 1e-3) * [2, 1.2, 1]; return int(np.argmin(abs(TEMPLATES - d / d.sum()).sum(1)))


class DQN:
    def __init__(s, n_in=8, n_out=len(TEMPLATES), h=48, seed=0):
        r = np.random.default_rng(seed); s.r = r; f = lambda a, b: r.normal(0, np.sqrt(2 / a), (a, b)); s.w = [f(n_in, h), np.zeros(h), f(h, h), np.zeros(h), f(h, n_out) * .1, np.zeros(n_out)]; s.t = [x.copy() for x in s.w]; s.m = [np.zeros_like(x) for x in s.w]; s.v = [np.zeros_like(x) for x in s.w]; s.k = 0
    @staticmethod
    def f(w, x): a = np.maximum(x @ w[0] + w[1], 0); b = np.maximum(a @ w[2] + w[3], 0); return a, b, b @ w[4] + w[5]
    def act(s, o, eps=0.): return int(s.r.integers(len(TEMPLATES))) if s.r.random() < eps else int(s.f(s.w, o[None])[2][0].argmax())
    def learn(s, O, A, R, O2, gamma=.9, lr=1e-3):
        n2 = s.f(s.w, O2)[2].argmax(1); y = R + gamma * s.f(s.t, O2)[2][np.arange(len(A)), n2]; a, b, q = s.f(s.w, O); d = np.zeros_like(q); i = np.arange(len(A)); d[i, A] = np.clip(q[i, A] - y, -1, 1) / len(A)
        gb = (d @ s.w[4].T) * (b > 0); ga = (gb @ s.w[2].T) * (a > 0); G = [O.T @ ga, ga.sum(0), a.T @ gb, gb.sum(0), b.T @ d, d.sum(0)]; s.k += 1
        for j, g in enumerate(G): s.m[j] = .9 * s.m[j] + .1 * g; s.v[j] = .999 * s.v[j] + .001 * g * g; s.w[j] -= lr * (s.m[j] / (1 - .9 ** s.k)) / (np.sqrt(s.v[j] / (1 - .999 ** s.k)) + 1e-8)
        if s.k % 250 == 0: s.t = [x.copy() for x in s.w]


def train(episodes=120, seed=0):
    env, ag = SliceEnv(seed + 1000), DQN(seed=seed); B = []; r = np.random.default_rng(seed)
    for e in range(episodes):
        o, _ = env.reset(); eps = max(.05, 1 - e / (episodes * .5))
        for _ in range(env.STEPS):
            a = ag.act(o, eps); o2, rw, _, tr, _ = env.step(a); B.append((o, a, rw, o2)); o = o2
            if len(B) > 1000 and env.t % 2 == 0: k = r.integers(max(0, len(B) - 40000), len(B), 64); ag.learn(*(np.array([B[i][j] for i in k]) for j in range(4)))
    return ag


def evaluate(policy, episodes=30, seed=9000):
    out = []
    for e in range(episodes):
        env = SliceEnv(); o, _ = env.reset(seed + e); R, L, M = 0, [], []
        for _ in range(env.STEPS): o, rw, _, _, i = env.step(policy(o)); R += rw; L.append(i["late_control"] > 0); M.append(i["media"])
        out.append((R / env.STEPS, np.mean(L), np.mean(M)))
    return np.array(out)
