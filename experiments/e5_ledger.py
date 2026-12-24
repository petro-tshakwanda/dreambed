"""E5: provenance ledger with one validator per campus against a central orderer: latency, throughput, behaviour under faults."""
from util import *
from dreambed import identity, ledger
from dreambed.cli import svc, wait_for, PY
import asyncio
log_ = Log("e5"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 5
CLIENT = r'''
import asyncio,json,sys,time
from dreambed.common import *; from dreambed.identity import key; from dreambed.ledger import tx,API
cfg=load(); s,c,T=sys.argv[1],int(sys.argv[2]),float(sys.argv[3]); k=key(cfg,"node-"+s)
async def one(i,end,out):
    r,w=await asyncio.open_connection(edge_ip(cfg,s),API); n=0
    while time.time()<end:
        t=time.time(); w.write(json.dumps(dict(op="submit",timeout=3,tx=tx(k,s,type="event",job=f"b{i%16}",stage="print",hash="0"*64,c=i,n=n))).encode()+b"\n"); a=json.loads(await r.readline())["a"]; out.append((t,time.time()-t,"error" not in a)); n+=1
        if "error" in a: await asyncio.sleep(.2)
async def main():
    out=[]; end=time.time()+T; await asyncio.gather(*(one(i,end,out) for i in range(c)), return_exceptions=True); print(json.dumps(out))
asyncio.run(main())
'''
open("/tmp/lc.py", "w").write(CLIENT)
def clients(where, c, T): P = [subprocess.Popen(["ip", "netns", "exec", f"edge-{s}", PY, "/tmp/lc.py", s, str(c), str(T)], stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": ROOT}) for s in where]; return {s: json.loads(p.communicate()[0] or "[]") for s, p in zip(where, P)}
def boot(mode, env=None):
    cfg = load(); os.environ["DREAMBED_SET"] = ""; start(cfg, ledgers=True, devices=False, env={"DREAMBED_LEDGER": mode, **(env or {})}); time.sleep(1); return cfg
for mode in ("central", "bft"):
    cfg = boot(mode); S = sites(cfg)
    for c in (1, 4, 16, 64):                                   # closed-loop clients per campus
        for rep in range(reps):
            r = clients(S, c, 6); L = [x[1] * 1e3 for v in r.values() for x in v if x[2]]; log_(kind="load", mode=mode, clients=4 * c, rep=rep, tps=len(L) / 6, lat=pct(L, 50, 95), fail=sum(not x[2] for v in r.values() for x in v))
    topo.down(cfg)
FA = {"NTU isolated": lambda c: [fault_link(c, f"ntu-{u}", "down") for u in c["underlays"]], "UNM isolated": lambda c: [fault_link(c, f"unm-{u}", "down") for u in c["underlays"]], "UNM node crash": lambda c: topo.stop(c, "ledger-unm")}
for mode in ("central", "bft"):
    for name, f in FA.items():
        for rep in range(reps):
            cfg = boot(mode); S = sites(cfg); th = threading.Timer(6, lambda: f(cfg)); t0 = time.time(); th.start(); r = clients(S, 2, 20); tf = t0 + 6
            alive = [s for s in S if not name.lower().startswith(s)]; ok = [x for s in alive for x in r[s] if x[2] and x[0] > tf + 1]; pre = [x[1] * 1e3 for s in alive for x in r[s] if x[2] and x[0] < tf - .5]
            first = {s: min([x[0] + x[1] - tf for x in r[s] if x[2] and x[0] + x[1] > tf + .05], default=None) for s in alive}; tl = [round(x[0] + x[1] - tf, 2) for s in alive for x in r[s] if x[2]]
            log_(kind="fault", mode=mode, fault=name, rep=rep, tps_after=len(ok) / 13, lat_pre=pct(pre, 50, 95), lat_post=pct([x[1] * 1e3 for x in ok], 50, 95), resume=first, timeline=tl); topo.down(cfg)
for byz in ("silent", "nil"):
    for rep in range(reps):
        cfg = boot("bft", {"DREAMBED_BYZ": byz, "DREAMBED_BYZ_SITE": "nmt"}); S = [s for s in sites(cfg) if s != "nmt"]; r = clients(S, 4, 8); L = [x[1] * 1e3 for v in r.values() for x in v if x[2]]
        with in_ns("edge-unm"): d = ledger.call(cfg, "unm", "status")
        with in_ns("edge-ntu"): e = ledger.call(cfg, "ntu", "status")
        log_(kind="byz", behaviour=byz, rep=rep, tps=len(L) / 8, lat=pct(L, 50, 95), agree=d["digest"] == e["digest"] if d["h"] == e["h"] else None); topo.down(cfg)
