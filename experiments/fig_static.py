"""Figures that carry no measurement: the campus map, the architecture and the compared interconnects."""
import glob, os, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dreambed.common import *
OUT = os.path.abspath(os.environ.get("DREAMBED_PAPER", f"{ROOT}/paper")) + "/figures"; os.makedirs(OUT, exist_ok=True); cfg = load()
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"], "font.size": 8, "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": .02})
BLUE, ORANGE, INK, GREY, PALE = "#1F5FA8", "#B8530A", "#222222", "#6B6B6B", "#EEF3F9"

# ------------------------------------------------------------------- map
f, ax = plt.subplots(figsize=(3.4, 3.55)); nm = [(-109.05, 37), (-103, 37), (-103.06, 32), (-106.62, 32), (-106.53, 31.78), (-108.21, 31.78), (-108.21, 31.33), (-109.05, 31.33)]
ax.add_patch(Polygon(nm, closed=True, fc="#F7F5EF", ec="#B9B3A2", lw=1)); H = cfg["underlays"]["re"]["hub"]; leo = (-103.9, 36.3)
off = dict(unm=(.3, -.1, "left"), nmsu=(.28, .1, "left"), nmt=(-.22, -.35, "right"), ntu=(-.75, .38, "left"))
for s, c in cfg["sites"].items():
    x, y = c["lon"], c["lat"]; ax.plot([x, leo[0]], [y, leo[1]], color=ORANGE, lw=.9, ls=(0, (4, 2)), zorder=1)
    if s != "unm": ax.plot([x, H["lon"]], [y, H["lat"]], color=BLUE, lw=2, zorder=2)
for s, c in cfg["sites"].items():
    x, y = c["lon"], c["lat"]; n = len(cfg["devices"][s]); a, b, h = off[s]; ax.plot(x, y, "o", ms=8, color=BLUE, mec="white", mew=1, zorder=4)
    ax.text(x + a, y + b, f"{s.upper()}, {c['city']}\n{n} devices", ha=h, va="center", fontsize=7, color=INK, zorder=5, bbox=dict(fc="#F7F5EF", ec="none", pad=.6, alpha=.9))
ax.plot(H["lon"], H["lat"], "s", ms=4, color="white", mec=BLUE, zorder=6); ax.plot(*leo, "^", ms=9, color=ORANGE, zorder=4); ax.text(leo[0], leo[1] + .3, "LEO segment", ha="center", fontsize=7, color=ORANGE)
for s, t, xy in (("nmsu", "", (-106.85, 33.2)), ("ntu", "", (-107.5, 35.15)), ("nmt", "", (0, 0))):
    d = 2 * link_params(cfg, "re", s)["delay_ms"]
    if s != "nmt": ax.text(*xy, f"{d:.1f} ms", fontsize=7, color=BLUE, ha="right", va="center", bbox=dict(fc="#F7F5EF", ec="none", pad=.5))
ax.text(-107.0, 34.62, f"{2 * link_params(cfg, 're', 'nmt')['delay_ms']:.1f} ms", fontsize=7, color=BLUE, ha="right", va="center", bbox=dict(fc="#F7F5EF", ec="none", pad=.5))
ax.plot([], [], color=BLUE, lw=2, label="terrestrial, via Albuquerque GigaPoP"); ax.plot([], [], color=ORANGE, lw=.9, ls=(0, (4, 2)), label="non-terrestrial backup (22 ms)")
ax.legend(loc="upper center", bbox_to_anchor=(.5, -.005), frameon=False, fontsize=7, handlelength=2.4); ax.set_aspect(1.2); ax.set_xlim(-109.25, -102.9); ax.set_ylim(31.2, 37.15); ax.axis("off"); f.savefig(f"{OUT}/map.pdf"); f.savefig(f"{OUT}/map.png", dpi=200)

# ---------------------------------------------------------- architecture
f, ax = plt.subplots(figsize=(7.16, 4.55)); ax.set_xlim(0, 100); ax.set_ylim(0, 63.5); ax.axis("off")
def box(x, y, w, h, t="", fc="white", ec=GREY, fs=7, bold=False, col=INK, lw=.8, va="center", r=.6): ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec, lw=lw)); t and ax.text(x + w / 2, y + (h / 2 if va == "center" else h - 1.3), t, ha="center", va="center" if va == "center" else "top", fontsize=fs, color=col, fontweight="bold" if bold else "normal", linespacing=1.25)
box(0, 52.5, 100, 10.6, fc=PALE, ec=BLUE); ax.text(1.2, 61.3, "Cloud tier (hosted at UNM)", fontsize=7.5, fontweight="bold", color=BLUE, va="center")
for i, t in enumerate(["order intake,\nMaaS front end", "scheduler on\nfresh twins", "command\nlifecycle", "federated\naggregation", "audit of edge\ninference", "supply-chain\ntwin"]): box(1.2 + i * 16.4, 53.6, 15.4, 6, t)
box(0, 45.2, 57, 5, "Underlay 1: terrestrial research network, Albuquerque GigaPoP", fc="#DCE8F5", ec=BLUE, fs=7.5); box(59, 45.2, 41, 5, "Underlay 2: non-terrestrial (LEO)", fc="#FBE9DB", ec=ORANGE, fs=7.5)
W = 24.1; dev = dict(unm="2 printers, robot, CMM,\ncamera, power, climate", nmsu="3 printers, mill, furnace,\nrobot, vehicle, CMM,\ncamera, power, climate", nmt="2 printers, robot, CMM,\ncamera, power, climate", ntu="polymer and metal printers,\nmill, furnace, robot, vehicle,\nCMM, sensors")
for i, s in enumerate(("ntu", "unm", "nmt", "nmsu")):
    x = i * (W + 1.2); box(x, 0, W, 42.8, fc="#FBFBFB", ec="#A8A8A8"); ax.text(x + W / 2, 41.2, f"{s.upper()}, {cfg['sites'][s]['city']}", ha="center", va="center", fontsize=7.5, fontweight="bold")
    box(x + 1, 32.4, W - 2, 7.4, "Gateway\npath agent, slice queues,\nVXLAN in WireGuard", fc="#DCE8F5", ec=BLUE); box(x + 1, 25.6, W - 2, 5.6, "OpenFlow switch and\ncontroller (zero trust)", fc="#DCE8F5", ec=BLUE)
    box(x + 1, 11.2, W - 2, 13.2, "Edge node\ntwins, command journal,\nlayer inspection,\nenergy supervision,\nbroker, ledger validator", fc="#E6F0E6", ec="#3B7A3B"); box(x + 1, .9, W - 2, 9.1, dev[s], fc="#F4F0E4", ec="#8A7A3A")
    ax.plot([x + 1.8, x + 1.8], [39.8, 45.2], color=BLUE, lw=1.6); ax.annotate("", (x + W - 1.8, 45.2), (x + W - 1.8, 39.8), arrowprops=dict(arrowstyle="-", color=ORANGE, lw=1.1, ls=(0, (3, 1.5)))); [ax.plot([x + 12, x + 12], [a, b], color=GREY, lw=.9) for a, b in ((31.2, 32.4), (24.4, 25.6), (10, 11.2))]
for i, (a, c) in enumerate(((28, BLUE), (79, ORANGE))): ax.plot([a, a], [50.2, 52.5], color=c, lw=1.4 if i == 0 else 1, ls="-" if i == 0 else (0, (3, 1.5)))
f.savefig(f"{OUT}/architecture.pdf"); f.savefig(f"{OUT}/architecture.png", dpi=170)

# -------------------------------------------------- compared interconnects
f, ax = plt.subplots(1, 4, figsize=(3.5, 1.3), gridspec_kw=dict(wspace=.1)); P = dict(UNM=(.52, .55), NTU=(.1, .92), NMT=(.92, .82), NMSU=(.52, .05)); LAB = dict(UNM=(.6, .43, "left"), NTU=(.1, 1.04, "center"), NMT=(.9, .94, "center"), NMSU=(.52, -.18, "center"))
E6 = [("UNM", "NTU"), ("UNM", "NMT"), ("UNM", "NMSU"), ("NTU", "NMT"), ("NTU", "NMSU"), ("NMT", "NMSU")]
def topo_(a, t, solid=(), dash=(), faint=()):
    a.set_xlim(-.1, 1.12); a.set_ylim(-.2, 1.2); a.axis("off"); a.set_title(t, fontsize=7, pad=2)
    for E, c, lw in ((faint, "#C9CED4", .7), (solid, BLUE, 1.2)): [a.plot([P[x][0], P[y][0]], [P[x][1], P[y][1]], color=c, lw=lw, zorder=2) for x, y in E]
    for x, y in dash: a.plot([P[x][0] + .05, P[y][0] + .05], [P[x][1] - .05, P[y][1] - .05], color=ORANGE, lw=.8, ls=(0, (3, 2)), zorder=1)
    for n, (x, y) in P.items(): a.plot(x, y, "o", ms=4.5, color=INK, zorder=4); q = LAB[n]; a.text(q[0], q[1], n, ha=q[2], va="center" if n != "NTU" else "bottom", fontsize=5.5, zorder=5)
topo_(ax[0], "(a) Hub", E6[:3]); topo_(ax[1], "(b) Mesh", E6); topo_(ax[2], "(c) OSPF", E6, E6); topo_(ax[3], "(d) Fabric", faint=E6)
ax[3].plot([P["NTU"][0], P["NMSU"][0]], [P["NTU"][1], P["NMSU"][1]], color=ORANGE, lw=1.4, ls=(0, (3, 1.5)), zorder=3); ax[3].plot(*zip(P["NTU"], P["UNM"], P["NMSU"]), color=BLUE, lw=1.4, zorder=3)
ax[3].text(.2, .36, "control", fontsize=5.5, color=ORANGE, ha="right"); ax[3].text(.6, .24, "media", fontsize=5.5, color=BLUE)
f.savefig(f"{OUT}/topologies.pdf"); f.savefig(f"{OUT}/topologies.png", dpi=300)
