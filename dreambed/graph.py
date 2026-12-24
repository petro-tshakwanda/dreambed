"""Exports what happened in a run as a heterogeneous information network for graph-based intrusion detection.

Nodes: host, device, campus, job, person-role, network service. Edges carry time, relation, attributes and, for injected
attacks, the ground-truth label. Human *behaviour* is not emulated; the operator and customer roles are placeholders to
which consented human-factor data can be joined.
"""
import csv, glob, json, os
from .common import *
from .sdnd import ask


def export(cfg, out):
    os.makedirs(out, exist_ok=True); N, E = {}, []; node = lambda i, t, **k: N.setdefault(i, dict(id=i, type=t, attr=json.dumps(k))) and i
    for s, ds in cfg["devices"].items():
        node(s, "campus")
        for d in ds: node(d["name"], "device", kind=d["kind"], model=d.get("model")); E.append((0, d["name"], "locatedAt", s, "", 0))
    for f in glob.glob(f"{cfg['runtime_dir']}/log/edge-*.log"):
        s = f.split("edge-")[1][:-4]; node(f"edge-{s}", "host")
        for l in open(f):
            try: r = json.loads(l)
            except ValueError: continue
            k, t = r["kind"], r["t"]
            if k == "qc": node(r["job"], "job"); E.append((t, f"edge-{s}", "inspected", r["job"], json.dumps(dict(layer=r["layer"], missing=r["missing"], surplus=r["surplus"])), 0))
            elif k == "alarm": h = r.get("host") or f"edge-{s}"; node(h, "host"); node("alarm:" + r["what"], "alarm"); E.append((t, h, "raised", "alarm:" + r["what"], json.dumps({a: b for a, b in r.items() if a not in ("t", "kind", "site", "what", "host")}), 1))
            elif k == "abort": node(r["job"], "job"); E.append((t, f"edge-{s}", "aborted", r["job"], r["why"], 1))
    for s in sites(cfg):
        for r in ask(cfg, s, op="stats"):
            if r["dst"]: d = f"{r['dst']}:{r['dport'] or '*'}"; node(d, "service"); node(r["host"], "host"); E.append((0, r["host"], "talksTo", d, json.dumps(dict(pkts=r["pkts"], bytes=r["bytes"])), 0))
        for r in ask(cfg, s, op="denied")["recent"]: d = f"{r['dst']}:{r['dport']}"; node(d, "service"); node(r["host"], "host"); E.append((r["t"], r["host"], "refused", d, "", 1))
    for j in glob.glob(f"{cfg['runtime_dir']}/journal-*.jsonl"):
        s = j.split("journal-")[1][:-6]
        for l in open(j):
            r = json.loads(l)
            if r["st"] == "EXECUTING": node("role:orchestrator", "person"); E.append((r["t"], "role:orchestrator", r["action"], r["device"], r["id"], 0))
    with open(f"{out}/nodes.csv", "w", newline="") as f: w = csv.DictWriter(f, ["id", "type", "attr"]); w.writeheader(); w.writerows(N.values())
    with open(f"{out}/edges.csv", "w", newline="") as f: w = csv.writer(f); w.writerow(["time", "source", "relation", "target", "attr", "attack"]); w.writerows(sorted(E, key=lambda e: e[0]))
    return dict(nodes=len(N), edges=len(E), attack_edges=sum(e[5] for e in E))
