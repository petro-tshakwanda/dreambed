"""Supply-chain digital twin: discrete-event model of orders, filament stock, printers and disruptions over the four campuses.

The question it answers: what is a fresh twin worth? A dispatcher sees queue, stock and outage state through twins of a given
age and assigns each order to a campus. 'home' ignores the twins and prints at the campus where the order arrives.
"""
import heapq
import numpy as np

SITES = ("unm", "nmsu", "nmt", "ntu"); PRN = dict(unm=2, nmsu=3, nmt=2, ntu=1)
SHIP = np.array([[0, 5, 2, 4], [5, 0, 4, 9], [2, 4, 0, 6], [4, 9, 6, 0]], float)      # door-to-door hours between campuses


def simulate(policy="twin", age=0.0, days=60, load=.75, seed=0, outages=3, spool=40, lead=48.0):
    r = np.random.default_rng(seed); T = days * 24.; serv = lambda: r.lognormal(np.log(5), .35); E = []; n = 0; k = len(SITES); cap = [PRN[s] for s in SITES]
    t = 0.; rate = load * sum(cap) / 5.3; p = np.array([.3, .4, .15, .15])
    while t < T: t += r.exponential(1 / rate); heapq.heappush(E, (t, n, "order", int(r.choice(k, p=p)), None)); n += 1
    down = [[] for _ in range(k)]
    for _ in range(outages): s = int(r.integers(k)); a = r.uniform(24, T * .8); down[s].append((a, a + r.uniform(12, 72)))
    off = lambda s, t: next((b for a, b in down[s] if a <= t < b), None)
    q = [[] for _ in range(k)]; busy = [0] * k; stock = [spool] * k; pend = [0] * k; H = [(0., tuple([0] * k), tuple(stock), tuple([False] * k))]; done = []; order_out = [False] * k
    snap = lambda t: H.append((t, tuple(len(q[i]) + busy[i] for i in range(k)), tuple(stock), tuple(off(i, t) is not None for i in range(k))))
    def view(t):
        i = len(H) - 1
        while i > 0 and H[i][0] > t - age: i -= 1
        return H[i]
    def begin(s, t):
        nonlocal n
        while q[s] and busy[s] < cap[s] and stock[s] > 0:
            b = off(s, t)
            if b: heapq.heappush(E, (b + 1e-6, n, "wake", s, None)); n += 1; return
            j = q[s].pop(0); busy[s] += 1; stock[s] -= 1; heapq.heappush(E, (t + serv(), n, "end", s, j)); n += 1
            if stock[s] <= spool // 4 and not order_out[s]: order_out[s] = True; heapq.heappush(E, (t + lead * r.uniform(.7, 1.6), n, "supply", s, None)); n += 1
    while E:
        t, _, ev, s, j = heapq.heappop(E)
        if ev == "order":
            to = s
            if policy == "twin": _, load_, st, dn = view(t); to = min(range(k), key=lambda i: 5.3 * max(0, load_[i] - cap[i] + 1) / cap[i] + SHIP[i][s] + (60 if dn[i] else 0) + (30 if st[i] <= 0 else 0))
            q[to].append((t, s)); begin(to, t)
        elif ev == "end":
            busy[s] -= 1; b = off(s, t)
            if b: q[s].insert(0, j)                                              # the outage ruined the part: print again
            else: done.append((t + SHIP[s][j[1]] - j[0]))
            begin(s, t)
        elif ev == "supply": stock[s] += spool; order_out[s] = False; begin(s, t)
        else: begin(s, t)
        snap(t)
    d = np.array(done); return dict(n=len(d), mean=float(d.mean()), p95=float(np.percentile(d, 95)), late=float((d > 48).mean()))
