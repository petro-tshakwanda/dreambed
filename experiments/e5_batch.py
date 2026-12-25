"""E5b: load on the ledger with a smallest block interval of 0 (as in E5) and 5 ms, and the share of clients outside UNM that are served."""
from util import *
from dreambed.cli import PY
log_ = Log("e5_batch"); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
def clients(where, c, T): P = [subprocess.Popen(["ip", "netns", "exec", f"edge-{s}", PY, f"{ROOT}/experiments/ledger_client.py", s, str(c), str(T)], stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": ROOT}) for s in where]; return {s: json.loads(p.communicate()[0] or "[]") for s, p in zip(where, P)}
for batch in (0, 5):
    for mode in ("central", "bft"):
        cfg = load(); os.environ["DREAMBED_SET"] = ""; start(cfg, ledgers=True, devices=False, env={"DREAMBED_LEDGER": mode, "DREAMBED_LEDGER_BATCH_MS": str(batch)}); time.sleep(1); S = sites(cfg)
        for c in (1, 4, 16, 64):
            for rep in range(reps):
                r = clients(S, c, 6); L = [x[1] * 1e3 for v in r.values() for x in v if x[2]]
                log_(batch_ms=batch, mode=mode, clients=4 * c, rep=rep, tps=len(L) / 6, lat=pct(L, 50, 95), fail=sum(not x[2] for v in r.values() for x in v), site_tps={s: sum(x[2] for x in v) / 6 for s, v in r.items()})
        topo.down(cfg)
