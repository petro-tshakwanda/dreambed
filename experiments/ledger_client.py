"""Closed-loop ledger clients of one campus, started by e5_ledger.py: <site> <clients> <seconds>."""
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
