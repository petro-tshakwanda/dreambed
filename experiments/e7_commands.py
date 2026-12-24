"""E7: cloud commands to a robot arm at NMT when the campus is cut off, with and without the command lifecycle."""
from util import *
log_ = Log("e7"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 10; S = "nmt"
def moves(cfg):
    with in_ns(f"edge-{S}"): return http("GET", edge_ip(cfg, S), 8000, "/twins")[1]["nmt-robot"]["v"]["moves"]
for lc in ("on", "off"):
    cfg = load(); os.environ["DREAMBED_SET"] = ""; start(cfg, env={"DREAMBED_LIFECYCLE": lc}); time.sleep(3); cut = lambda w: [link_ctl(cfg, f"{w} {S}-{u}") for u in cfg["underlays"]]
    for name, lead, dur in (("none", 0, 0), ("reply lost, 4 s", -1, 4), ("before dispatch, 4 s", .3, 4), ("before dispatch, 20 s", .3, 20)):
        for rep in range(reps):
            m0 = moves(cfg); R = {}; jf0 = f"{cfg['runtime_dir']}/journal-{S}.jsonl"; z = os.path.getsize(jf0) if os.path.exists(jf0) else 0
            def go():
                with in_ns("cloud"): R["t"] = time.time(); R["r"] = http("POST", cloud_ip(cfg), 9000, "/emu/command", dict(device="nmt-robot", action="pick", wait=40), timeout=60)[1]
            th = threading.Thread(target=go)
            if dur and lead > 0: cut("down"); time.sleep(lead); th.start()
            else:
                th.start()
                if dur:                                                       # cut the moment the edge journals the start, so that the reply is lost
                    jf = f"{cfg['runtime_dir']}/journal-{S}.jsonl"; end = time.time() + 3
                    while time.time() < end and not (os.path.exists(jf) and os.path.getsize(jf) > z): pass
                    cut("down")
            if dur: time.sleep(dur); cut("up")
            th.join(); time.sleep(5); n = (moves(cfg) - m0) / 3; J = [json.loads(l) for l in open(f"{cfg['runtime_dir']}/journal-{S}.jsonl")]; ex = [x["t"] - R["t"] for x in J if x["st"] == "EXECUTING" and x["t"] >= R["t"] - .1]; st = R["r"]["st"]
            log_(lifecycle=lc, fault=name, rep=rep, actions=n, started_after=ex, stale=sum(x > 8.05 for x in ex), outcome=st, truthful=(st == "SUCCEEDED") == (n >= 1) if st != "UNKNOWN" else False); time.sleep(3)
    topo.down(cfg)
