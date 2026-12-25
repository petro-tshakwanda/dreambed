"""Permissioned ledger with one validator per campus.

Consensus follows the Tendermint algorithm (Buchman, Kwon, Milosevic, arXiv:1807.04938): rotating proposer, prevote,
precommit, locking. With n = 4 campuses the quorum is 3, so safety and liveness survive one campus that is cut off, down or
Byzantine. mode=central keeps the same code but gives the vote to the cloud campus alone; it is the baseline in E5.

Contracts (deterministic, in class State): provenance events, artefact registry (G-code, firmware, model, enclave
measurements), beta reputation with decay and stake, credential revocation, and governance by campus vote.
"""
import asyncio, json, math, os, socket, sys, time
from collections import OrderedDict, defaultdict
from .common import *
from .identity import check, key, pubs

PEER, API = 7000, 7001
T_PROP, T_VOTE, T_INC, MAX_TX = .35, .25, .2, 500
BATCH = float(os.environ.get("DREAMBED_LEDGER_BATCH_MS", 0)) / 1000      # smallest block interval; a central orderer on a fast host outruns its followers without it


class State:
    DECAY = .98
    def __init__(s, orgs): s.orgs = orgs; s.events = defaultdict(list); s.reg = {}; s.rep = {}; s.revoked = {}; s.prop = {}; s.stake = defaultdict(lambda: 100.0); s.seen = {}
    def digest(s): return sha(canon([sorted(s.reg.items()), {k: [round(x, 9) for x in v[:2]] for k, v in sorted(s.rep.items())}, sorted(s.revoked), sorted((k, sorted(v["votes"])) for k, v in s.prop.items()), sum(map(len, s.events.values()))]))
    def apply(s, tx, h):
        b = tx["b"]; k, org = b["type"], b["org"]
        if tx["id"] in s.seen: return "duplicate"
        s.seen[tx["id"]] = h
        if k == "event": s.events[b["job"]].append(dict(h=h, org=org, stage=b["stage"], hash=b.get("hash"), t=b["t"], data=b.get("data")))
        elif k == "register":                                   # first registration wins; an update needs governance
            if b["name"] in s.reg and s.reg[b["name"]]["hash"] != b["hash"]: return "already registered"
            s.reg[b["name"]] = dict(hash=b["hash"], org=org, h=h)
        elif k == "rate":
            if b["subject"] == org: return "self rating"
            if s.stake[org] < 10: return "insufficient stake"
            if (org, b["job"], b["dim"]) in s.seen: return "duplicate rating"
            s.seen[org, b["job"], b["dim"]] = h; q = f"{b['subject']}|{b['dim']}"; a, z, h0 = s.rep.get(q, (1., 1., h)); d = s.DECAY ** max(0, h - h0); w = s.weight(org)
            s.rep[q] = (1 + (a - 1) * d + w * (b["v"] == 1), 1 + (z - 1) * d + w * (b["v"] != 1), h)
        elif k == "revoke": s.revoked[b["cred"]] = h
        elif k == "propose": s.prop[tx["id"]] = dict(change=b["change"], votes=[org], done=False)
        elif k == "vote":
            p = s.prop.get(b["proposal"])
            if not p: return "unknown proposal"
            if org not in p["votes"]: p["votes"].append(org)
            if len(p["votes"]) * 2 > len(s.orgs) and not p["done"]:
                p["done"] = True; c = p["change"]
                if c["type"] == "register": s.reg[c["name"]] = dict(hash=c["hash"], org="governance", h=h)
                elif c["type"] == "slash": s.stake[c["org"]] = max(0., s.stake[c["org"]] - c["amount"])
        else: return "unknown type"
        return "ok"
    def weight(s, org): return s.score(org, "quality")["score"] * 2 if f"{org}|quality" in s.rep else 1.0
    def score(s, subj, dim):
        a, b, _ = s.rep.get(f"{subj}|{dim}", (1., 1., 0)); n = a + b - 2; p = a / (a + b)
        if n <= 0: return dict(score=.5, lo=0., hi=1., n=0)
        z = 1.96; q = (a - 1) / n; c = (q + z * z / 2 / n) / (1 + z * z / n); w = z * math.sqrt(q * (1 - q) / n + z * z / 4 / n / n) / (1 + z * z / n); return dict(score=round(p, 4), lo=round(max(0, c - w), 4), hi=round(min(1, c + w), 4), n=round(n, 2))


class Node:
    def __init__(s, cfg, me, mode="bft", byz=None):
        s.cfg, s.me, s.S, s.byz = cfg, me, sites(cfg), byz; s.V = s.S if mode == "bft" else [cfg["cloud_site"]]; s.q = (2 * len(s.V)) // 3 + 1; s.k = key(cfg, f"node-{me}"); s.pub = {x: pubs(cfg)[f"node-{x}"] for x in s.S}; s.org = {**s.pub, "cloud": pubs(cfg)["cloud"]}
        s.st = State(s.S); s.chain = []; s.pool = OrderedDict(); s.h = 1; s.r = 0; s.step = None; s.lock = (-1, None); s.valid = (-1, None); s.msgs = defaultdict(dict); s.blocks = {}; s.wait = {}; s.wr = {}; s.kick = asyncio.Event(); s.fired = set(); s.peerh = {}; s.f = open(f"{cfg['runtime_dir']}/ledger-{me}.jsonl", "a"); s.lat = []; s.started = 0

    # --- transport: one outgoing connection per peer, slice "control" for votes and "telemetry" for bodies is not separable on
    # one TCP stream, so everything consensus-related travels in the control slice
    async def dial(s, p):
        while True:
            try:
                k = mark(socket.socket(), "control"); k.setblocking(False); k.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); k.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 1500)
                await asyncio.wait_for(asyncio.get_running_loop().sock_connect(k, (edge_ip(s.cfg, p), PEER)), 1.5); _, w = await asyncio.open_connection(sock=k); q = s.wr[p] = asyncio.Queue(2000)
                q.put_nowait(dict(k="status", h=s.h, f=s.me))
                while True: m = await q.get(); w.write(canon(m) + b"\n"); await asyncio.wait_for(w.drain(), 2)
            except (OSError, asyncio.TimeoutError): s.wr.pop(p, None); await asyncio.sleep(.3)
    def cast(s, m):
        for q in list(s.wr.values()): q.full() or q.put_nowait(m)
        s.on(m)
    async def peer(s, r, w):
        try:
            while l := await r.readline(): s.on(json.loads(l))
        except (OSError, ValueError, asyncio.LimitOverrunError): pass
        finally: w.close()

    # --- messages
    def sig(s, m): m["f"] = s.me; m["s"] = s.k.sign({k: v for k, v in m.items() if k not in ("s", "block")}); return m
    def ok(s, m): return m.get("f") in s.V and check(s.pub[m["f"]], {k: v for k, v in m.items() if k not in ("s", "block")}, m["s"])
    def on(s, m):
        k = m["k"]
        if k == "tx":
            if m["tx"]["id"] not in s.pool and m["tx"]["id"] not in s.st.seen and s.good(m["tx"]): s.pool[m["tx"]["id"]] = m["tx"]; s.kick.set()
        elif k == "status":
            s.peerh[m["f"]] = m["h"]
            if m["h"] < s.h and m["f"] in s.wr:
                for c in s.chain[m["h"] - 1:m["h"] + 49]: q = s.wr[m["f"]]; q.full() or q.put_nowait(dict(k="commit", c=c))
        elif k == "commit": s.adopt(m["c"])
        elif k in ("prop", "pv", "pc"):
            if m["h"] < s.h or m["h"] > s.h + 1 or not s.ok(m): return
            if k == "prop":
                if m["f"] != s.leader(m["h"], m["r"]) or sha(canon(m["block"])) != m["id"]: return
                s.blocks[m["id"]] = m["block"]
            s.msgs[k, m["h"], m["r"]].setdefault(m["f"], m); s.kick.set()
    def good(s, tx): b = tx["b"]; return b.get("org") in s.org and tx["id"] == sha(canon(b)) and check(s.org[b["org"]], b, tx["sig"])
    def leader(s, h, r): return s.V[(h + r) % len(s.V)]
    def votes(s, k, r, i=...):
        d = s.msgs.get((k, s.h, r), {}); return len(d) if i is ... else sum(m["id"] == i for m in d.values())

    # --- consensus round
    async def until(s, cond, timeout):
        end = time.monotonic() + timeout
        while not cond():
            left = end - time.monotonic()
            if left <= 0: return False
            s.kick.clear()
            try: await asyncio.wait_for(s.kick.wait(), left)
            except asyncio.TimeoutError: pass
        return True
    async def consensus(s):
        while True:
            h = s.h; ahead = lambda: s.h != h
            if s.me not in s.V: await s.until(ahead, 1); continue
            if s.r == 0 and not s.pool and not any(k[1] == h for k in s.msgs): await s.until(lambda: ahead() or s.pool or any(k[1] == h for k in s.msgs), 1); continue
            r = s.r; late = lambda: ahead() or any(len({f for k in ("prop", "pv", "pc") for f in s.msgs.get((k, h, x), {})}) >= len(s.V) - s.q + 1 for x in range(r + 1, r + 4))
            if BATCH and r == 0 and s.leader(h, r) == s.me and s.chain: await asyncio.sleep(max(0, BATCH - (time.monotonic() - s.last)))
            if s.leader(h, r) == s.me and s.byz != "silent":
                b = s.valid[1] or dict(h=h, prev=s.chain[-1]["id"] if s.chain else "", app=s.st.digest(), t=time.time(), by=s.me, txs=list(s.pool.values())[:MAX_TX]); i = sha(canon(b))
                s.cast(s.sig(dict(k="prop", h=h, r=r, id=i, vr=s.valid[0], block=b)))
            got = await s.until(lambda: late() or s.votes("prop", r), T_PROP + r * T_INC)
            if ahead(): continue
            p = next(iter(s.msgs.get(("prop", h, r), {}).values()), None); v = None
            if p and s.valid_block(p["block"]):
                L, B = s.lock
                if L == -1 or sha(canon(B)) == p["id"] or (L <= p["vr"] < r and s.votes("pv", p["vr"], p["id"]) >= s.q): v = p["id"]
            if s.byz != "silent": s.cast(s.sig(dict(k="pv", h=h, r=r, id=v if s.byz != "nil" else None)))
            pol = lambda: next((i for i in {m["id"] for m in s.msgs.get(("pv", h, r), {}).values()} if s.votes("pv", r, i) >= s.q), "")
            if await s.until(lambda: late() or s.votes("pv", r) >= s.q, T_PROP + r * T_INC): await s.until(lambda: late() or pol() != "", T_VOTE + r * T_INC)
            if ahead(): continue
            i = pol(); c = None
            if i and i in s.blocks: s.lock = s.valid = (r, s.blocks[i]); c = i
            if s.byz != "silent": s.cast(s.sig(dict(k="pc", h=h, r=r, id=c)))
            dec = lambda: next((m["id"] for x in range(r + 1) for m in s.msgs.get(("pc", h, x), {}).values() if m["id"] and s.votes("pc", x, m["id"]) >= s.q and m["id"] in s.blocks), None)
            if await s.until(lambda: late() or dec() or s.votes("pc", r) >= s.q, T_PROP + r * T_INC): await s.until(lambda: late() or dec(), T_VOTE + r * T_INC)
            if ahead(): continue
            if d := dec():
                x = next(x for x in range(r + 1) if s.votes("pc", x, d) >= s.q); c = dict(id=d, block=s.blocks[d], r=x, cert=[m for m in s.msgs["pc", h, x].values() if m["id"] == d][:s.q])
                s.adopt(c); s.cast(dict(k="commit", c=c)) if len(s.V) < len(s.S) else None; continue
            s.r = max([r + 1] + [x for x in range(r + 1, r + 4) if any(s.msgs.get((k, h, x)) for k in ("prop", "pv", "pc"))][:1])
    def valid_block(s, b): return b["h"] == s.h and b["prev"] == (s.chain[-1]["id"] if s.chain else "") and b["app"] == s.st.digest() and all(s.good(t) for t in b["txs"])
    def adopt(s, c):
        """Commit a block on the strength of its certificate, whether we took part in the vote or are catching up."""
        b = c["block"]
        if b["h"] != s.h or sha(canon(b)) != c["id"] or len({m["f"] for m in c["cert"] if m["id"] == c["id"] and m["h"] == b["h"] and m["r"] == c["r"] and m["k"] == "pc" and s.ok(m)}) < s.q or not s.valid_block(b): return
        s.chain.append(c); now = time.time(); s.last = time.monotonic()
        for t in b["txs"]:
            r = s.st.apply(t, b["h"]); s.pool.pop(t["id"], None); f = s.wait.pop(t["id"], None)
            if f and not f.done(): f.set_result(dict(h=b["h"], result=r))
        s.f.write(json.dumps(dict(h=b["h"], id=c["id"], n=len(b["txs"]), r=c["r"], t=now, by=b["by"])) + "\n"); s.f.flush()
        s.h += 1; s.r = 0; s.lock = s.valid = (-1, None); s.blocks = {}
        for k in [k for k in s.msgs if k[1] < s.h]: del s.msgs[k]
        s.kick.set()
    async def beat(s):
        while True: await asyncio.sleep(.5); s.cast(dict(k="status", h=s.h, f=s.me)); [s.cast(dict(k="tx", tx=t)) for t in list(s.pool.values())[:50]]

    # --- local API (JSON lines)
    async def api(s, r, w):
        try:
            while l := await r.readline(): asyncio.create_task(s.one(json.loads(l), w))
        except (OSError, ValueError): pass
    async def one(s, q, w):
        o = q["op"]; st = s.st
        try:
            if o == "submit":
                tx = q["tx"]
                if not s.good(tx): a = dict(error="bad signature")
                elif tx["id"] in st.seen: a = dict(h=st.seen[tx["id"]], result="duplicate")
                else:
                    f = s.wait.setdefault(tx["id"], asyncio.get_running_loop().create_future()); s.cast(dict(k="tx", tx=tx)); a = await asyncio.wait_for(asyncio.shield(f), q.get("timeout", 10))
            elif o == "reg": a = st.reg.get(q["name"])
            elif o == "trace": a = st.events.get(q["job"], [])
            elif o == "rep": a = st.score(q["subject"], q["dim"])
            elif o == "revoked": a = sorted(st.revoked)
            elif o == "status": a = dict(h=s.h, pool=len(s.pool), digest=st.digest(), last=s.chain[-1]["id"] if s.chain else None, peers=sorted(s.wr), txs=len(st.seen))
            else: a = dict(error="unknown op")
        except asyncio.TimeoutError: a = dict(error="timeout")
        w.write(json.dumps(dict(n=q.get("n"), a=a)).encode() + b"\n")
    async def main(s):
        me = edge_ip(s.cfg, s.me); await asyncio.start_server(s.peer, me, PEER, limit=1 << 26); await asyncio.start_server(s.api, me, API, limit=1 << 26); log("ledger_ready", site=s.me, validators=s.V, quorum=s.q)
        await asyncio.gather(s.consensus(), s.beat(), *(s.dial(p) for p in s.S if p != s.me))


def tx(k, org, **b): b = dict(org=org, t=time.time(), **b); return dict(id=sha(canon(b)), b=b, sig=k.sign(b))


def call(cfg, site, op, timeout=12, **q):
    """Blocking client for the campus ledger node."""
    k = mark(socket.socket(), "control"); k.settimeout(timeout); k.connect((edge_ip(cfg, site), API))
    with k, k.makefile("rwb") as f: f.write(json.dumps(dict(op=op, **q)).encode() + b"\n"); f.flush(); return json.loads(f.readline())["a"]


if __name__ == "__main__":
    asyncio.run(Node(load(), sys.argv[1], os.environ.get("DREAMBED_LEDGER", "bft"), os.environ.get("DREAMBED_BYZ") if os.environ.get("DREAMBED_BYZ_SITE") == sys.argv[1] else None).main())
