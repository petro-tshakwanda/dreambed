"""Diagrams for the documentation: network with addresses, code map, course of an experiment run. Writes docs/network.png, docs/code_map.png, docs/pipeline.png."""
import os, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dreambed.common import *
OUT = f"{ROOT}/docs"; cfg = load(); plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"], "font.size": 9})
BLUE, ORANGE, GREEN, GREY, INK = "#1F5FA8", "#B8530A", "#3B7A3B", "#6B6B6B", "#222222"
FILL = {BLUE: "#E4EDF7", ORANGE: "#FBE9DB", GREEN: "#E6F0E6", GREY: "#F3F3F3", "#8A7A3A": "#F6F1E2"}
def canvas(w, h): f, a = plt.subplots(figsize=(w, h)); a.set_xlim(0, 100); a.set_ylim(0, 100); a.axis("off"); return f, a
def box(a, x, y, w, h, title, body="", c=GREY, fs=9):
    a.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=.6", fc=FILL[c], ec=c, lw=1)); n = body.count("\n") + 1 if body else 0
    if body: a.text(x + w / 2, y + h - 1.2, title, ha="center", va="top", fontsize=fs, fontweight="bold", color=INK); a.text(x + w / 2, y + (h - 3) / 2, body, ha="center", va="center", fontsize=fs - 1, color=INK, linespacing=1.3)
    else: a.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs, fontweight="bold", color=INK, linespacing=1.25)
def arrow(a, p, q, c=GREY, ls="-", lw=1.2, st="-|>"): a.annotate("", q, p, arrowprops=dict(arrowstyle=st, color=c, lw=lw, ls=ls, shrinkA=0, shrinkB=0))

# ------------------------------------------------------------- network
f, a = canvas(13, 8.6); a.text(0, 98.5, "Network of the testbed: namespaces, addresses, and tunnels", fontsize=13, fontweight="bold", va="center")
box(a, 1, 88.5, 98, 6.5, "u-leo: satellite hub     100.64.2.0/24, 20 Mbit/s and 11 ms one way per campus", "", ORANGE); box(a, 1, 78.5, 98, 6.5, "u-abqg: terrestrial hub (Albuquerque GigaPoP)     100.64.1.0/24, 50 Mbit/s per campus", "", BLUE)
for i, s in enumerate(sites(cfg)):
    n = sid(cfg, s); x = 1 + i * 25; w = 23; k = len(cfg["devices"][s]); d = link_params(cfg, "re", s)["delay_ms"]
    a.plot([x + 5, x + 5], [66, 78.5], color=BLUE, lw=1.8, zorder=0); [a.plot([x + 18, x + 18], q, color=ORANGE, lw=1.5, ls=(0, (4, 2)), zorder=0) for q in ((66, 78.5), (85, 88.5))]
    a.text(x + 5.6, 72.3, f"dreamlink\n{d:.2f} ms", fontsize=8, color=BLUE, va="center"); a.text(x + 17.4, 72.3, "dreamlink\n11 ms", fontsize=8, color=ORANGE, va="center", ha="right")
    box(a, x, 48, w, 18, f"gw-{s}", f"wan1 100.64.1.{4 * n + 2}, wan2 100.64.2.{4 * n + 2}\nWireGuard 172.16.1.{n}, 172.16.2.{n}\n6 VXLAN tunnels, HTB queues\npathd, 4 routing tables (101 to 104)\nlan 10.{n}.0.1", BLUE, 8.6)
    a.plot([x + w / 2] * 2, [43, 48], color=GREY, lw=1.4); box(a, x, 33, w, 10, f"br-{s} (Open vSwitch)", "OpenFlow 1.3, tables 0, 1, 2\ncontroller sdnd on the host", BLUE, 8.6)
    a.plot([x + 5.5] * 2, [28, 33], color=GREY, lw=1.4); a.plot([x + 17.5] * 2, [28, 33], color=GREY, lw=1.4)
    box(a, x, 13, 11.2, 15, f"edge-{s}", f"10.{n}.0.10\nedged :8000\nledger :7000\nMQTT :1883", GREEN, 8.6); box(a, x + 11.8, 13, 11.2, 15, f"{k} x d-<device>", f"10.{n}.1.<n>\none namespace\nper machine", "#8A7A3A", 8.6)
    box(a, x, 3, w, 8, f"hmi-{s} 10.{n}.0.30" + ("   cloud 10.1.0.20:9000" if s == cfg["cloud_site"] else ""), "", GREY, 8)
a.text(0, .3, "Each name is a Linux network namespace; br-<campus> and its controller live on the host. Satellite links (dashed) pass behind the terrestrial hub. Nothing is attached to a real interface of the host.", fontsize=9, color=GREY)
f.savefig(f"{OUT}/network.png", dpi=130, bbox_inches="tight"); plt.close(f)

# ------------------------------------------------------------- code map
f, a = canvas(13, 8.6); a.text(0, 98.5, "Code map: which file starts, uses, or produces what", fontsize=13, fontweight="bold", va="center")
box(a, 1, 86, 22, 8, "scripts/setup_host.sh", "packages, .venv, compiler"); box(a, 27, 86, 22, 8, "scripts/preflight.sh", "checks the computer"); box(a, 53, 86, 22, 8, "scripts/reproduce.sh", "all steps of a run"); box(a, 79, 86, 20, 8, "config/testbed.yaml", "sites, links, machines", ORANGE)
box(a, 53, 72, 22, 8, "experiments/run_all.sh", "E0 to E9 in sequence"); box(a, 53, 58, 22, 8, "experiments/e*.py", "one file per experiment"); box(a, 27, 58, 22, 8, "experiments/util.py", "flows, outage, logging"); box(a, 1, 58, 22, 8, "dreambed/cli.py", "up, order, fault, down", BLUE)
box(a, 79, 58, 20, 8, "results/*.jsonl", "raw measurements", ORANGE); box(a, 79, 44, 20, 8, "analyze.py, compare.py", "numbers, tables, figures"); arrow(a, (64, 86), (64, 80)); arrow(a, (64, 72), (64, 66)); arrow(a, (53, 62), (49, 62)); arrow(a, (27, 62), (23, 62)); arrow(a, (75, 62), (79, 62)); arrow(a, (89, 58), (89, 52)); arrow(a, (53, 90), (49, 90))
box(a, 1, 24, 23, 26, "Network", "topo.py: builds and removes all\ndreamlink.c: link emulator\npathd.py: path agent\nsdnd.py: switch controller", BLUE); box(a, 26, 24, 23, 26, "Edge and cloud", "edged.py: twins, commands,\ninspection, alarms\ncloudd.py: orders, scheduler,\naudit\nadapters.py: machine drivers\nsemantic.py: queries", GREEN)
box(a, 51, 24, 23, 26, "Trust and learning", "identity.py: keys, credentials\nledger.py: consensus, contracts\nqc.py: inspection model, audit\nfl.py: federated training\nattacks.py, graph.py", GREEN); box(a, 76, 24, 23, 16, "Models without network", "slicing_env.py: DQN\nsupply.py: supply chain", GREY)
box(a, 1, 8, 48, 11, "devices/: printer.py, machines.py, sensors.py, base.py", "one process per machine; process.py is the physics", "#8A7A3A"); box(a, 51, 8, 48, 11, "common.py", "configuration, addresses, HTTP, hashes: used by every module above")
arrow(a, (12, 58), (12, 50)); a.plot([12, 62], [54, 54], color=GREY, lw=1.2); arrow(a, (37, 54), (37, 50)); arrow(a, (62, 54), (62, 50)); arrow(a, (37, 24), (37, 19)); a.plot([75, 77, 77], [59.5, 59.5, 42], color=GREY, lw=1.2); arrow(a, (77, 44), (77, 40))
a.text(1, 3, "Arrows: starts, calls, or writes.", fontsize=9, color=GREY); f.savefig(f"{OUT}/code_map.png", dpi=130, bbox_inches="tight"); plt.close(f)

# ------------------------------------------------------------- pipeline
f, a = canvas(13, 5.6); a.text(0, 97.5, "Course of a full run (times of the 16-core laptop)", fontsize=13, fontweight="bold", va="center")
S = [("1  Preflight", "system, kernel,\npower, names", "seconds"), ("2  Train", "inspection model\nmodels/qc.npz", "seconds"), ("3  Smoke test", "up, one order,\ndown", "about 30 s"), ("4  Experiments", "E0 to E9,\nresults as JSON lines", "3 h 34 min"), ("5  Analysis", "numbers, tables,\nfigures", "seconds"), ("6  Comparison", "COMPARISON.md,\ncomparison.html", "seconds")]
for i, (t, b, z) in enumerate(S): x = i * 16.9; box(a, x, 62, 14.6, 26, t, b, BLUE if i == 3 else GREY, 9.5); a.text(x + 7.3, 57, z, ha="center", fontsize=9, color=GREY); i < 5 and arrow(a, (x + 14.6, 75), (x + 16.9, 75))
E = [("E0", "calibration", 6.5), ("E1", "interconnect", 94.2), ("E2", "slices", 6.2), ("E3", "production", 18.7), ("E4", "security", 19.9), ("E5", "ledger", 22.2), ("E6", "learning", 20.1), ("E7", "commands", 22.7), ("E8, E9", "models, voids", 1.9), ("E1 trace", "", 2.1)]; T = sum(e[2] for e in E); x = 0
a.text(0, 45, "Minutes per experiment", fontsize=10, fontweight="bold")
for i, (n, t, m) in enumerate(E):
    w = m / T * 99; a.add_patch(FancyBboxPatch((x, 24), max(w - .35, .3), 14, boxstyle="square,pad=0", fc="#1F5FA8" if i % 2 == 0 else "#7FA6D3", ec="none"))
    if m > 15: a.text(x + w / 2, 31, f"{n}\n{m:.0f}", ha="center", va="center", color="white" if i % 2 == 0 else INK, fontsize=9.5, fontweight="bold"); a.text(x + w / 2, 21.5, t, ha="center", va="top", fontsize=9)
    x += w
a.text(0, 7, "Not labeled: E0 calibration 7, E2 slices 6, E8 and E9 models and voids 2, E1 trace 2.", fontsize=9, color=GREY); f.savefig(f"{OUT}/pipeline.png", dpi=130, bbox_inches="tight"); plt.close(f)
