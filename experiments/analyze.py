"""Rebuilds every number, table and figure of the paper from results/*.jsonl.

DREAMBED_RESULTS selects another results folder, DREAMBED_PAPER another output folder (default: paper/).
Writes paper/numbers.tex (LaTeX macros), paper/tables/*.tex, paper/figures/*.pdf and results/summary.json."""
import collections, json, os, sys
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); RES = os.path.abspath(os.environ.get("DREAMBED_RESULTS", f"{ROOT}/results")); PAP = os.path.abspath(os.environ.get("DREAMBED_PAPER", f"{ROOT}/paper")); FIG, TAB = f"{PAP}/figures", f"{PAP}/tables"; os.makedirs(FIG, exist_ok=True); os.makedirs(TAB, exist_ok=True)
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"], "font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7, "legend.frameon": False,
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": .02, "lines.linewidth": 1.3, "axes.linewidth": .7})
BLUE, ORANGE, GREEN, GREY = "#1F5FA8", "#C4570C", "#3B7A3B", "#7A7A7A"
M, S = {}, {}; rng = np.random.default_rng(0)
def rd(n): f = f"{RES}/{n}.jsonl"; return [json.loads(l) for l in open(f)] if os.path.exists(f) else []
def ci(x, f=np.median, B=4000): x = np.asarray(x, float); b = f(x[rng.integers(0, len(x), (B, len(x)))], axis=1); return float(f(x)), float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))
def mac(k, v): M[k] = v
def g(x, d=1): return f"{x:.{d}f}"
def save(f, n): f.savefig(f"{FIG}/{n}.pdf"); f.savefig(f"{FIG}/{n}.png", dpi=200); plt.close(f)
def tab(n, s): open(f"{TAB}/{n}.tex", "w").write(s)
def by(rows, *k): d = collections.OrderedDict(); [d.setdefault(tuple(r.get(x) for x in k), []).append(r) for r in rows]; return d
def wilson(k, n, z=1.96): p = k / n; c = (p + z * z / 2 / n) / (1 + z * z / n); w = z * np.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / (1 + z * z / n); return max(0, c - w), min(1, c + w)


def e0():
    R = rd("e0"); d = by(R, "kind", "set"); off = [np.mean([r["rtt"] for r in v]) - k[1] for k, v in d.items() if k[0] == "delay"]; rate = [abs(np.mean([r["got"] for r in v]) / k[1] - 1) for k, v in d.items() if k[0] == "rate"]; los = [(k[1], np.mean([r["got"] for r in v])) for k, v in d.items() if k[0] == "loss"]
    mac("CalDelay", g(max(off), 2)); mac("CalDelayMin", g(min(off), 2)); mac("CalRate", g(max(rate) * 100, 1)); mac("CalLoss", g(max(abs(a - b) for a, b in los) * 100, 1)); mac("CalN", str(len(R))); S["e0"] = dict(offset=off, rate=rate, loss=los)


NAMES = {"hub": "Hub and spoke", "mesh": "Static mesh", "ospf": "OSPF, default", "ospf-bfd": "OSPF + BFD", "ospf-tuned": "OSPF + BFD, tuned", "dream": "DREAM fabric"}; FN = {"cut": "Link cut", "gigapop": "GigaPoP lost", "double": "Two faults", "brownout": "Brownout", "slow": "Slow path"}
def e1():
    R = rd("e1")
    for f_ in sorted(os.listdir(f"{RES}")):               # a later run of single designs replaces their rows
        if f_.startswith("e1-") and f_.endswith(".jsonl"): x = rd(f_[:-6]); R = [r for r in R if r["mode"] not in {y["mode"] for y in x}] + x
    ok = [r for r in R if all(r[k]["pre"][0] is not None and r[k]["pre"][0] < 15 for k in ("fwd", "rev"))]; print("e1: trials not started on the terrestrial path, rejected:", len(R) - len(ok)); d = by(ok, "mode", "fault"); o = {}
    if not d: return
    for (m, f), v in d.items():
        w = [max((r[x]["outage"] if r[x]["outage"] is not None else np.inf) for x in ("fwd", "rev")) for r in v]; loss = [np.mean([r[x]["loss"] for x in ("fwd", "rev")]) for r in v]; p99 = [max(r[x]["late"][1] or np.nan for x in ("fwd", "rev")) for r in v]; p50 = [np.mean([r[x]["late"][0] or np.nan for x in ("fwd", "rev")]) for r in v]
        o[m, f] = dict(n=len(v), out=float(np.median(w)), omax=float(max(w)), loss=ci(loss), p99=float(np.nanmedian(p99)) if np.isfinite(p99).any() else None, p50=float(np.nanmedian(p50)) if np.isfinite(p50).any() else None)
    S["e1"] = {f"{a}|{b}": v for (a, b), v in o.items()}; t = "\\begin{tabular}{@{}l" + "r" * 3 + "rr" * 2 + "@{}}\\toprule\n& \\multicolumn{3}{c}{Outage (s)} & \\multicolumn{2}{c}{Brownout} & \\multicolumn{2}{c}{Slow path}\\\\\\cmidrule(lr){2-4}\\cmidrule(lr){5-6}\\cmidrule(l){7-8}\nInterconnect & Cut & GigaPoP & Double & Loss (\\%) & P99 (ms) & Loss (\\%) & P99 (ms)\\\\\\midrule\n"
    oc = lambda x: "none ends" if x is None else "$>$12" if not np.isfinite(x["out"]) and x["n"] else g(x["out"], 1 if x["out"] > 5 else 2)
    for m in NAMES:
        ref = m if m != "ospf" else "ospf"; c = [oc(o[m, f]) if (m, f) in o else "--" for f in ("cut", "gigapop", "double")]; q = [(g(100 * o[m, f]["loss"][0]), g(o[m, f]["p99"], 0) if o[m, f]["p99"] else "--") if (m, f) in o else ("--", "--") for f in ("brownout", "slow")]; row = [NAMES[m]] + c + list(q[0]) + list(q[1]); t += " & ".join(("\\textbf{%s}" % x if m == "dream" and i == 0 else x) for i, x in enumerate(row)) + "\\\\\n"
    tab("e1", t + "\\bottomrule\\end{tabular}")
    for m, a in (("dream", "Dream"), ("ospf-bfd", "Bfd"), ("ospf-tuned", "Tuned"), ("ospf", "Ospf"), ("mesh", "Mesh")):
        for f in FN:
            if (m, f) in o: x = o[m, f]; mac(f"Out{a}{f.title()}", g(x["out"], 2) if np.isfinite(x["out"]) else "never"); mac(f"OutMax{a}{f.title()}", g(x["omax"], 2) if np.isfinite(x["omax"]) else "never"); mac(f"Loss{a}{f.title()}", g(100 * x["loss"][0])); mac(f"LossLo{a}{f.title()}", g(100 * x["loss"][1])); mac(f"LossHi{a}{f.title()}", g(100 * x["loss"][2])); x["p99"] and mac(f"Late{a}{f.title()}", g(x["p99"], 0)); x["p50"] and mac(f"Mid{a}{f.title()}", g(x["p50"], 0))

    T = rd("e1_trace")
    if T:
        f, ax = plt.subplots(2, 1, figsize=(3.4, 2.5), sharex=True, gridspec_kw=dict(hspace=.28))
        for a, r in zip(ax, T):
            t = np.array([(x, np.nan if y is None else y) for x, y in r["trace"]]); t = t[(t[:, 0] > -4) & (t[:, 0] < 30)]; col = BLUE if r["mode"] == "dream" else ORANGE; l = np.isnan(t[:, 1]); a.axvspan(0, 20, color="#EEEEEE", zorder=0); a.plot(t[~l, 0], t[~l, 1], ".", ms=1.3, color=col, rasterized=True); a.plot(t[l, 0], np.full(l.sum(), 37), "|", ms=5, mew=.6, color="#222222"); q = (t[:, 0] >= 0) & (t[:, 0] < 20); mac("Trace" + ("Dream" if r["mode"] == "dream" else "Tuned"), g(100 * l[q].mean()))
            a.set_ylim(0, 41); a.set_xlim(-4, 30); a.set_title(NAMES[r["mode"]] + f": {100 * l[q].mean():.1f}% lost in 20 s", loc="left", fontsize=8); a.set_yticks([0, 10, 20, 30])
        ax[1].set_xlabel("Time since the brownout began (s)"); f.supylabel("One-way delay (ms)", fontsize=8, x=.0); save(f, "brownout")


def e1b():
    d = by(rd("e1_flood") or rd("two-core-vm/e1_flood"), "flood", "fault")
    for (fl, fa), v in d.items(): x = [max(np.inf if r[k] is None else r[k] for k in ("fwd", "rev")) for r in v]; mac(f"Flood{fl.title()}{fa.title()}", g(np.median(x), 2)); mac(f"FloodMax{fl.title()}{fa.title()}", g(max(x), 2)); mac("FloodN", str(len(x)))


def e5b():
    for (b, m, c), v in by(rd("e5_batch") or rd("two-core-vm/e5_batch"), "batch_ms", "mode", "clients").items():
        if c in (4, 256): n = f"{'Batch' if b else 'NoBatch'}{m.title()}{'Low' if c == 4 else 'High'}"; mac(n + "Tps", g(np.median([r["tps"] for r in v]), 0)); mac(n + "Lat", g(np.median([r["lat"][0] for r in v]), 0)); mac(n + "Fail", str(sum(r["fail"] for r in v)))


def e2():
    d = by(rd("e2"), "case")
    if not d: return
    t = "\\begin{tabular}{@{}lrrrrr@{}}\\toprule\n& \\multicolumn{2}{c}{Control (ms)} & \\multicolumn{2}{c}{Telemetry (ms)} & Media\\\\\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\nUplink & P50 & P99 & P50 & P99 & (Mbit/s)\\\\\\midrule\n"
    for k, n, a in (("idle", "No load", "Idle"), ("fifo", "Loaded, one queue", "Fifo"), ("htb", "Loaded, slices", "Htb")):
        v = d[k,]; q = {(s, p): np.median([r[s][p] for r in v]) for s in ("control", "telemetry") for p in ("p50", "p99")}; md = np.mean([r["media"] for r in v]) if k != "idle" else None; t += f"{n} & " + " & ".join(g(q[s, p]) for s in ("control", "telemetry") for p in ("p50", "p99")) + f" & {g(md) if md else '--'}\\\\\n"
        mac(f"Ctl{a}", g(q["control", "p50"])); mac(f"CtlTail{a}", g(q["control", "p99"])); md and mac(f"Media{a}", g(md)); mac(f"CtlLoss{a}", g(100 * np.mean([r["control"]["loss"] for r in v]), 2)); S[f"e2{k}"] = {f"{a}{b}": float(x) for (a, b), x in q.items()}
    tab("e2", t + "\\bottomrule\\end{tabular}"); mac("CtlGain", g(float(M["CtlTailFifo"]) / float(M["CtlTailHtb"])))


def e3():
    R = rd("e3")
    if not R: return
    b = by([r for r in R if r["kind"] == "batch"], "n"); n = [k[0] for k in b]; mk = [[r["makespan"] for r in v] for v in b.values()]; done = sum(r["done"] for v in b.values() for r in v); tot = sum(r["n"] for v in b.values() for r in v); tr = sum(r["tries"] for v in b.values() for r in v); mac("JobsDone", str(done)); mac("JobsTotal", str(tot)); mac("JobsReprint", str(tr - tot))
    st = collections.defaultdict(list)
    for v in b.values():
        for r in v:
            for s in r["stages"]: st[s["stage"]].append(s["s"])
    for s, a in (("transfer", "Transfer"), ("register", "Register"), ("audit", "Audit"), ("certify", "Certify"), ("slice", "SliceStage")): x = st[s]; mac(f"St{a}", g(1000 * np.median(x), 0)); mac(f"StTail{a}", g(1000 * np.percentile(x, 95), 0))
    ov = []
    for r in b[1,]: s = {x["stage"]: x["s"] for x in r["stages"]}; ov.append(sum(s.get(k, 0) for k in ("slice", "register", "schedule", "transfer", "audit", "certify")))
    mac("Overhead", g(np.median(ov), 2)); mac("SingleJob", g(np.median(mk[0])))
    for k, m in zip(n, mk): mac("Mk" + {1: "One", 4: "Four", 8: "Eight", 16: "Sixteen", 32: "ThirtyTwo"}[k], g(np.median(m)))
    mac("Tput", g(32 / np.median(mk[-1]) * 60, 1)); f, (a, c) = plt.subplots(1, 2, figsize=(7.1, 2.0), gridspec_kw=dict(width_ratios=[1, 2.1], wspace=.22))
    a.plot(n, [np.median(m) for m in mk], "-", color=BLUE); [a.plot([k] * len(m), m, "o", ms=3, color=BLUE, mfc="white", mew=.8) for k, m in zip(n, mk)]; a.set_xscale("log", base=2); a.set_xticks(n, n); a.set_ylim(0); a.set_xlabel("Orders placed at once"); a.set_ylabel("Time to finish all (s)"); a.set_title("a", loc="left", fontweight="bold", x=-.2)
    for m, col, nm in (("mesh", ORANGE, "static mesh"), ("dream", BLUE, "DREAM fabric")):
        v = [r for r in R if r["kind"] == "cut" and r["mode"] == m]
        for i, r in enumerate(v): t = np.array([x[0] for x in r["aoi"]]) - r["t_fault"]; c.plot(t, [x[1] for x in r["aoi"]], color=col, lw=1.1, alpha=.85, ls="-" if m == "dream" else (0, (5, 1.5)), label=nm if i == 0 else None)
        q = [max(x[1] for x in r["aoi"] if r["t_fault"] + 1 < x[0] < r["t_repair"]) for r in v]; mac("Aoi" + m.title(), g(np.median(q))); mac("CutMk" + m.title(), g(np.median([r["makespan"] for r in v]))); mac("CutDone" + m.title(), f"{sum(r['done'] for r in v)}"); mac("CutTotal" + m.title(), f"{12 * len(v)}"); mac("CutNtu" + m.title(), str(sum(s == "ntu" for r in v for s in r["sites"])))
    c.axvspan(0, 35, color="#EEEEEE", zorder=0); c.text(17.5, 37.5, "terrestrial link of NTU cut", ha="center", fontsize=7, color="#444444"); c.set_ylim(0, 40); c.set_xlim(-8, 60); c.set_xlabel("Time since the cut (s)"); c.set_ylabel("Age of NTU's twins (s)"); c.legend(loc="center right"); c.set_title("b", loc="left", fontweight="bold", x=-.09); save(f, "production")


def e4():
    R = [r for r in rd("e4") if "success" in r]
    if not R: return
    d = by(R, "attack", "cond"); names = list(collections.OrderedDict.fromkeys(r["attack"] for r in R)); t = "\\begin{tabular}{@{}lccl@{}}\\toprule\n& \\multicolumn{2}{c}{Attack succeeds} & Detection\\\\\\cmidrule(lr){2-3}\nAttack & Flat & DREAM & (DREAM)\\\\\\midrule\n"; ok = n_ = 0; S["e4"] = {}
    short = {"lateral movement from a compromised printer": "Lateral movement, seized printer", "rogue host scanning": "Rogue host scans the cell", "forged telemetry": "Forged telemetry", "replayed telemetry": "Replayed telemetry", "command with a customer credential": "Command, wrong role", "command with a revoked operator credential": "Command, revoked credential", "flood from a compromised sensor": "Flood from a seized sensor", "tampered G-code": "Tampered G-code", "trojaned firmware (internal void)": "Trojaned firmware (void)", "edge that falsifies quality results": "Edge falsifies inspection"}
    how = {"forged telemetry": "blocked by broker ACL", "command with a customer credential": "refused on arrival", "command with a revoked operator credential": "refused on arrival", "tampered G-code": "hash differs from ledger", "edge that falsifies quality results": "failed audit"}
    for a in names:
        F, D = d[a, "flat"], d[a, "dream"]; fl = [r["success"] for r in F]; dr = [r["success"] for r in D]; n_ += len(D); part = a.startswith("flood"); ok += sum(x < .5 for x in dr) if part else sum(x == 0 for x in dr); fm = (lambda x: f"{100 * np.mean(x):.1f}\\% of packets") if part else (lambda x: f"{sum(v > 0 for v in x)}/{len(x)}")
        T = [r["detected"] for r in D if r["detected"]]; q = how.get(a) or (f"median {np.median(T):.2f} s" + (" after start, camera" if "firmware" in a else ", quarantine") + (f" ({len(T)}/{len(D)})") if T else "none"); t += f"{short[a]} & {fm(fl)} & {fm(dr)} & {q}\\\\\n"; S["e4"][a] = dict(flat=float(np.mean(fl)), dream=float(np.mean(dr)), n=len(D), det=len(T), t=T and float(np.median(T)))
    tab("e4", t.replace("tampered", "tampered") + "\\bottomrule\\end{tabular}"); mac("AtkTrials", str(n_)); mac("AtkStopped", str(ok)); mac("AtkFlood", g(100 * S["e4"]["flood from a compromised sensor"]["dream"], 1)); s = S["e4"]
    for k, a in (("lateral movement from a compromised printer", "Lateral"), ("replayed telemetry", "Replay"), ("trojaned firmware (internal void)", "Trojan"), ("flood from a compromised sensor", "FloodT"), ("rogue host scanning", "Rogue")): s[k]["t"] and mac("Det" + a, g(s[k]["t"], 2))
    c = [r for r in rd("e4") if r["attack"].startswith("none")][0]; mac("CleanJobs", str(c["done"])); mac("CleanAlarms", str(len(c["alarms"]))); mac("CleanTries", str(c["tries"])); x = [r for r in rd("e4") if r["attack"] == "export"][0]; mac("GraphNodes", f"{x['nodes']}"); mac("GraphEdges", f"{x['edges']}")


def e5():
    """Load is compared only on a host where every design served its clients. On a fast host the central orderer outruns the followers at the
    other campuses (their clients time out), so figure and comparison then come from the two-core machine, if its data are at hand."""
    R = rd("e5"); L0 = by([r for r in R if r["kind"] == "load"], "mode", "clients")
    if not L0: return
    for (m, c), v in L0.items():
        if m == "bft" and c in (4, 256): mac(f"HereBftTps{'Low' if c == 4 else 'High'}", g(np.median([r["tps"] for r in v]), 0)); mac(f"HereBftLat{'Low' if c == 4 else 'High'}", g(np.median([r["lat"][0] for r in v]), 0))
    for x, z in (("UNM isolated", "Unm"), ("NTU isolated", "Ntu"), ("UNM node crash", "Crash")):
        w = [r for r in R if r["kind"] == "fault" and r["mode"] == "bft" and r["fault"] == x]; mac(f"HereBft{z}", g(np.median([r["tps_after"] for r in w]), 0)); mac(f"HereRes{z}", g(max(max(y for y in r["resume"].values()) for r in w), 1))
    for r_ in ("silent", "nil"): mac(f"HereByz{r_.title()}", g(np.median([r["tps"] for r in R if r["kind"] == "byz" and r["behaviour"] == r_]), 0))
    failed = sum(r["fail"] for (m, c), v in L0.items() if m == "central" for r in v); mac("HereCentralFail", str(failed))
    if failed and os.path.exists(f"{RES}/two-core-vm/e5.jsonl"): print(f"e5: {failed} requests to the central orderer failed here; comparison taken from two-core-vm"); R = rd("two-core-vm/e5")
    L = by([r for r in R if r["kind"] == "load"], "mode", "clients")
    if not L: return
    f, (a, b) = plt.subplots(1, 2, figsize=(7.1, 2.0), gridspec_kw=dict(width_ratios=[1, 2.0], wspace=.3))
    for m, col, nm, mk in (("central", ORANGE, "central orderer", "s"), ("bft", BLUE, "one validator per campus", "o")):
        k = [c for (x, c) in L if x == m]; x = [np.median([r["tps"] for r in L[m, c]]) for c in k]; y = [np.median([r["lat"][0] for r in L[m, c]]) for c in k]; a.plot(x, y, "-" + mk, color=col, ms=4, label=nm); [mac(f"Led{m.title()}{'Lat' if q else 'Tps'}{w}", g((y if q else x)[i], 0)) for w, i in (("Low", 0), ("High", -1)) for q in (0, 1)]; mac(f"Led{m.title()}Fail", str(sum(r["fail"] for (z, _), v in L.items() if z == m for r in v)))
    a.set_yscale("log"); a.set_yticks([20, 50, 100, 200, 500, 1000], ["20", "50", "100", "200", "500", "1000"]); a.minorticks_off(); a.set_xlabel("Committed transactions per second"); a.set_ylabel("Median latency (ms)"); a.set_ylim(20, 4000); a.legend(loc="upper left", bbox_to_anchor=(-.02, 1.04)); a.set_xlim(0); a.set_title("a", loc="left", fontweight="bold", x=-.2)
    F = by([r for r in R if r["kind"] == "fault"], "mode", "fault")
    for m, col, nm in (("central", ORANGE, "central orderer"), ("bft", BLUE, "one validator per campus")):
        v = F[m, "UNM isolated"]; h = np.array([np.histogram(r["timeline"], np.arange(-6, 14.5, .5))[0] / .5 for r in v]); t = np.arange(-5.75, 14.25, .5); b.step(t, np.median(h, 0), where="mid", color=col, ls="-" if m == "bft" else (0, (5, 1.5)), label=nm); b.fill_between(t, h.min(0), h.max(0), step="mid", color=col, alpha=.15, lw=0)
        for x, z in (("UNM isolated", "Unm"), ("NTU isolated", "Ntu"), ("UNM node crash", "Crash")): w = F[m, x]; mac(f"Fl{m.title()}{z}", g(np.median([r["tps_after"] for r in w]), 0)); q = [max(y for y in r["resume"].values()) if all(y is not None for y in r["resume"].values()) else np.inf for r in w]; mac(f"Res{m.title()}{z}", g(np.median(q), 1) if np.isfinite(np.median(q)) else "never"); mac(f"ResMax{m.title()}{z}", g(max(q), 1) if np.isfinite(max(q)) else "never")
    b.axvline(0, color="#444444", lw=.8); b.text(.2, b.get_ylim()[1] * .98, "UNM cut off", fontsize=7, va="top"); b.set_xlim(-5, 13); b.set_ylim(0); b.set_xlabel("Time since the fault (s)"); b.set_ylabel("Commits per second,\nthree remaining campuses"); b.legend(loc="upper right"); b.set_title("b", loc="left", fontweight="bold", x=-.1); save(f, "ledger")
    for (y,), v in by([r for r in R if r["kind"] == "byz"], "behaviour").items(): mac("Byz" + y.title(), g(np.median([r["tps"] for r in v]), 0)); mac("ByzLat" + y.title(), g(np.median([r["lat"][0] for r in v]), 0)); mac("ByzAgree" + y.title(), f"{sum(r['agree'] is not False for r in v)}/{len(v)}")


def e6():
    R = rd("e6"); D = by([r for r in R if r["kind"] == "fl"], "cut", "mode", "data")
    if not D: return
    loc = [r["f1"] for r in R if r["kind"] == "local"]; mac("FlLocal", g(np.mean(loc), 2)); T = np.arange(0, 60.1, 1.); f, ax = plt.subplots(1, 2, figsize=(7.1, 2.0), sharey=True, gridspec_kw=dict(wspace=.06))
    for i, cut in enumerate((0, 1)):
        for mode, data, col, ls, nm in (("async", "semi", BLUE, "-", "asynchronous, with pseudo labels"), ("sync", "semi", ORANGE, (0, (5, 1.5)), "synchronous, with pseudo labels"), ("async", "sup", BLUE, ":", "asynchronous, labels only"), ("sync", "sup", ORANGE, ":", "synchronous, labels only")):
            v = D.get((cut, mode, data))
            if not v: continue
            c = np.array([[max([(t, y) for t, y in r["curve"] if t <= x], key=lambda z: z[0])[1] for x in T] for r in v]); ax[i].plot(T, np.median(c, 0), color=col, ls=ls, label=nm if i == 0 else None); data == "semi" and ax[i].fill_between(T, c.min(0), c.max(0), color=col, alpha=.13, lw=0); nmz = f"{'Cut' if cut else ''}{mode.title()}{data.title()}"; mac("Fl" + nmz, g(np.mean([r["curve"][-1][1] for r in v]), 3)); mac("FlUp" + nmz, g(np.mean([r["updates"] for r in v]), 0)); mac("FlMid" + nmz, g(np.median(c[:, 40]), 3)); S["fl" + nmz] = [r["curve"][-1][1] for r in v]
        ax[i].axhline(np.mean(loc), color=GREY, lw=.9); ax[i].set_xlabel("Wall-clock time (s)"); ax[i].set_xlim(0, 60)
    ax[0].text(59, np.mean(loc) - .012, "each campus alone, 60 rounds (mean)", ha="right", va="top", fontsize=7, color="#555555"); ax[1].axvspan(15, 40, color="#EEEEEE", zorder=0); ax[1].text(27.5, .42, "NTU cut off", ha="center", fontsize=7, color="#444444"); ax[0].set_ylabel("Macro F1, all printer types"); ax[0].legend(loc="lower right", bbox_to_anchor=(1.0, -.03)); ax[0].set_title("a", loc="left", fontweight="bold", x=-.11); ax[1].set_title("b", loc="left", fontweight="bold", x=-.03); save(f, "learning")


def e7():
    R = rd("e7"); d = by(R, "fault", "lifecycle")
    if not R: return
    t = "\\begin{tabular}{@{}lcccccc@{}}\\toprule\n& \\multicolumn{3}{c}{At-least-once} & \\multicolumn{3}{c}{Lifecycle}\\\\\\cmidrule(lr){2-4}\\cmidrule(l){5-7}\nCampus cut off & Once & Twice & Late & Once & Expired & Late\\\\\\midrule\n"; nm = {"none": "never", "reply lost, 4 s": "after start, 4 s", "before dispatch, 4 s": "before dispatch, 4 s", "before dispatch, 20 s": "before dispatch, 20 s"}; h = 0
    for f in nm: o, l = d[f, "off"], d[f, "on"]; t += f"{nm[f]} & {sum(r['actions'] == 1 and not r['stale'] for r in o)} & {sum(r['actions'] >= 2 for r in o)} & {sum(r['stale'] > 0 for r in o)} & {sum(r['actions'] == 1 and not r['stale'] for r in l)} & {sum(r['outcome'] == 'EXPIRED' and r['actions'] == 0 for r in l)} & {sum(r['stale'] > 0 for r in l)}\\\\\n"
    tab("e7", t + "\\bottomrule\\end{tabular}"); on = [r for r in R if r["lifecycle"] == "on"]; bad = sum(r["actions"] > 1 or r["stale"] > 0 or not r["truthful"] for r in on); mac("CmdN", str(len(on))); mac("CmdBad", str(bad)); mac("CmdUpper", g(100 * (1 - .05 ** (1 / len(on))) if bad == 0 else 100 * wilson(bad, len(on))[1])); mac("CmdReps", str(len(d["none", "on"]))); S["e7"] = {f"{a}|{b}": [(r["actions"], r["stale"], r["outcome"]) for r in v] for (a, b), v in d.items()}


def e8():
    R = rd("e8")
    if not R: return
    for (p,), v in by([r for r in R if r["kind"] == "slicing"], "policy").items(): x = [r["reward"] for r in v]; mac("Rl" + p.title(), g(-np.mean(x), 3)); mac("RlLate" + p.title(), g(100 * np.mean([r["late"] for r in v]))); mac("RlMedia" + p.title(), g(np.mean([r["media"] for r in v]))); S["rl" + p] = x
    for (p, a), v in by([r for r in R if r["kind"] == "supply"], "policy", "age").items(): n = "Home" if p == "home" else "Twin" + {0: "Fresh", .5: "Half", 2: "Two", 8: "Eight", 24: "Day"}[a]; m = ci([r["mean"] for r in v], np.mean); mac("Sc" + n, g(m[0])); mac("ScTail" + n, g(np.mean([r["p95"] for r in v]))); S["sc" + n] = m
    v = [r for r in R if r["kind"] == "verify"]; S["verify"] = v
    for r, n in zip(v, ("Small", "Mid", "Large", "Huge")): mac("Ver" + n, g(r["infer_ms"] / r["verify_ms"], 1)); mac("VerMs" + n, g(r["verify_ms"], 1)); mac("InfMs" + n, g(r["infer_ms"], 1))
    mac("VerCaught", g(100 * min(r["caught"] for r in v), 0))


def e9():
    R = rd("e9")
    if not R: return
    f, a = plt.subplots(figsize=(3.4, 1.9))
    for n, col, l, mk in (("narrow", ORANGE, "trained on voids up to 6 mm", "s"), ("wide", BLUE, "trained on voids up to 14 mm", "o")): v = [r for r in R if r["train"] == n and r["kind"] == "void"]; a.plot([r["width"] for r in v], [100 * r["detected"] for r in v], "-" + mk, color=col, ms=3.5, label=l); e = next(r["detected"] for r in v if r["width"] == 8); mac("Void" + n.title(), g(100 * e)); mac("VoidFp" + n.title(), g(100 * v[0]["detected"])); mac("VoidF" + n.title(), g(next(r["macro_f1"] for r in R if r["train"] == n and r["kind"] == "model"), 3))
    a.set_xlabel("Width of the internal void (mm)"); a.set_ylabel("Layers flagged (%)"); a.set_ylim(-3, 106); a.legend(loc="lower center", bbox_to_anchor=(.45, 1.0), ncols=1); save(f, "voids")


for f in (e0, e1, e1b, e5b, e2, e3, e4, e5, e6, e7, e8, e9):
    try: f()
    except Exception as e:
        if "--strict" in sys.argv: raise
        print(f"{f.__name__}: {type(e).__name__} {e}")

def graphical():
    """Graphical abstract, which OJ-COMS requires."""
    from PIL import Image
    im = Image.open(f"{FIG}/map.png"); f, ax = plt.subplots(1, 3, figsize=(7.2, 2.9), gridspec_kw=dict(width_ratios=[1.25, 1, 1], wspace=.42)); ax[0].imshow(im); ax[0].axis("off"); ax[0].set_title("Four campuses, one testbed", fontsize=9)
    b = ax[1].bar([0, 1], [float(M["LossTunedBrownout"]), float(M["LossDreamBrownout"])], color=[ORANGE, BLUE], width=.62); ax[1].set_xticks([0, 1], ["OSPF + BFD", "slice-aware\nfabric"]); ax[1].set_ylabel("Packets lost (%)"); ax[1].set_title("A link loses 10% of packets", fontsize=9)
    c = ax[2].bar([0, 1], [float(M["FlCentralUnm"]), float(M["FlBftUnm"])], color=[ORANGE, BLUE], width=.62); ax[2].set_xticks([0, 1], ["central\norderer", "validator per\ncampus"]); ax[2].set_ylabel("Commits per second"); ax[2].set_title("The central campus is cut off", fontsize=9)
    [a.bar_label(q, fontsize=8, fmt="%.3g") for a, q in ((ax[1], b), (ax[2], c))]; f.savefig(f"{PAP}/graphical_abstract.png", dpi=300); plt.close(f)


if os.path.exists(f"{FIG}/map.png") and {"LossTunedBrownout", "FlBftUnm"} <= set(M): graphical()
json.dump(S, open(f"{PAP if 'DREAMBED_PAPER' in os.environ else RES}/summary.json", "w"), indent=1, default=str)
D = dict(zip("0123456789", "Zero One Two Three Four Five Six Seven Eight Nine".split()))
open(f"{PAP}/numbers.tex", "w").write("% generated by experiments/analyze.py\n" + "".join(f"\\newcommand{{\\n{''.join(D.get(c, c) for c in k)}}}{{{v}}}\n" for k, v in M.items())); print(len(M), "macros")
json.dump(dict(numbers=M, details=S), open(f"{PAP}/numbers.json", "w"), indent=1, default=str)
