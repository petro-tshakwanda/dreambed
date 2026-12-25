"""Compares a local run with the published results.

usage: compare.py <published results> <your results> <output folder>
Writes COMPARISON.md, comparison.csv and comparison.html (figures side by side). Needs no root."""
import csv, html, json, math, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (group, text, macro, unit, kind, tolerance). kind "set": fixed by timers, links or seeds, should agree within the tolerance.
# "host": depends on the processor; "chance": varies from run to run in the published data too. Both are reported without a verdict. Tolerance: (relative, absolute), the larger one counts.
Q = [("E0 calibration", "Largest delay offset", "CalDelay", "ms", "set", (0, .3)), ("E0 calibration", "Largest rate error", "CalRate", "%", "set", (0, 2)),
 *[("E1 interconnect", f"Outage after a cut, {n}", f"Out{m}Cut", "s", "set", (.35, .15 if m != "Dream" else .25)) for m, n in (("Ospf", "OSPF default"), ("Bfd", "OSPF + BFD"), ("Tuned", "OSPF + BFD, tuned"), ("Dream", "DREAM fabric"))],
 *[("E1 interconnect", f"Outage after a double fault, {n}", f"Out{m}Double", "s", "set", (.4, .25)) for m, n in (("Bfd", "OSPF + BFD"), ("Tuned", "OSPF + BFD, tuned"), ("Dream", "DREAM fabric"))],
 *[("E1 interconnect", f"Slowest trial, {w}, {n}", f"OutMax{m}{f}", "s", "chance", None) for f, w in (("Cut", "cut"), ("Double", "double fault")) for m, n in (("Bfd", "OSPF + BFD"), ("Tuned", "OSPF + BFD, tuned"), ("Dream", "DREAM fabric"))],
 *[("E1 interconnect", f"Loss in a brownout, {n}", f"Loss{m}Brownout", "%", "set", (.35, 1.5)) for m, n in (("Mesh", "static mesh"), ("Tuned", "OSPF + BFD, tuned"), ("Dream", "DREAM fabric"))],
 *[("E1 interconnect", f"P99 delay on a slow path, {n}", f"Late{m}Slow", "ms", "set", (.25, 5)) for m, n in (("Tuned", "OSPF + BFD, tuned"), ("Dream", "DREAM fabric"))],
 *[("E2 slices", f"P99 control delay, {n}", f"CtlTail{m}", "ms", "host", None) for m, n in (("Idle", "no load"), ("Fifo", "loaded, one queue"), ("Htb", "loaded, slices"))], ("E2 slices", "Media throughput with slices", "MediaHtb", "Mbit/s", "set", (.1, 0)),
 ("E3 production", "Time for one order", "MkOne", "s", "chance", None), ("E3 production", "Time for 32 orders", "MkThirtyTwo", "s", "set", (.35, 0)), ("E3 production", "Overhead of distribution per order", "Overhead", "s", "host", None),
 ("E3 production", "Largest twin age during the cut, static mesh", "AoiMesh", "s", "set", (.1, 0)), ("E3 production", "Largest twin age during the cut, DREAM fabric", "AoiDream", "s", "set", (0, 1.5)),
 ("E4 security", "Flood packets passed", "AtkFlood", "%", "set", (0, 3)), ("E4 security", "False alarms in 24 clean jobs", "CleanAlarms", "", "chance", None),
 *[("E5 ledger", f"{t}, {n}", f"Led{m}{k}", u, "host", None) for m, n in (("Central", "central orderer"), ("Bft", "validator per campus")) for t, k, u in (("Latency, light load", "LatLow", "ms"), ("Throughput, heavy load", "TpsHigh", "tx/s"))], ("E5 ledger", "Commits after UNM is cut off, central", "FlCentralUnm", "tx/s", "set", (0, 0)), ("E5 ledger", "Commits after UNM is cut off, campuses", "FlBftUnm", "tx/s", "host", None),
 *[("E6 learning", t, k, "F1", "set", (0, .03)) for t, k in (("Each campus alone", "FlLocal"), ("Synchronous, pseudo labels", "FlSyncSemi"), ("Asynchronous, pseudo labels", "FlAsyncSemi"), ("Asynchronous, labels only", "FlAsyncSup"), ("NTU cut off, at 40 s, asynchronous", "FlMidCutAsyncSemi"))],
 ("E6 learning", "NTU cut off, at 40 s, synchronous", "FlMidCutSyncSemi", "F1", "chance", None), ("E7 commands", "Lifecycle violations", "CmdBad", "", "set", (0, 0)), ("E8 models", "Late control intervals, DQN", "RlLateDqn", "%", "set", (0, 4)), ("E8 models", "Late control intervals, fixed shares", "RlLateStatic", "%", "set", (0, 2)), ("E8 models", "Delivery time, own orders only", "ScHome", "h", "set", (.02, 0)), ("E8 models", "Delivery time, fresh twins", "ScTwinFresh", "h", "set", (.02, 0)),
 ("E9 voids", "8 mm voids found, narrow training", "VoidNarrow", "%", "chance", None), ("E9 voids", "8 mm voids found, wide training", "VoidWide", "%", "set", (0, 5))]
# (statement of the paper, macros it needs, test)
C = [("Clean cut: OSPF + BFD recovers as fast as the fabric (both below 0.6 s)", ("OutBfdCut", "OutDreamCut"), lambda a, b: a < .6 and b < .6), ("OSPF with default timers needs more than 10 s", ("OutOspfCut",), lambda a: a > 10),
 ("Brownout: the fabric loses less than half as much as tuned OSPF + BFD", ("LossDreamBrownout", "LossTunedBrownout"), lambda a, b: a < b / 2), ("Slow path: the fabric's P99 delay is less than half", ("LateDreamSlow", "LateTunedSlow"), lambda a, b: a < b / 2),
 ("Slices cut the P99 control delay to less than half", ("CtlTailHtb", "CtlTailFifo"), lambda a, b: a < b / 2), ("All orders are completed", ("JobsDone", "JobsTotal"), lambda a, b: a == b), ("Twins stay fresh through a cut only with the fabric", ("AoiDream", "AoiMesh"), lambda a, b: a < 5 and b > 20), ("The batch finishes sooner with the fabric when a link is cut", ("CutMkDream", "CutMkMesh"), lambda a, b: a < b),
 ("No attack reaches its goal with the defences on", ("AtkStopped", "AtkTrials"), lambda a, b: a == b), ("False alarms are rare (at most 2 in 24 clean jobs)", ("CleanAlarms",), lambda a: a <= 2), ("Agreement among campuses costs latency", ("LedBftLatLow", "LedCentralLatLow"), lambda a, b: a > b), ("Without UNM the central ledger stops and the campus ledger goes on", ("FlCentralUnm", "FlBftUnm"), lambda a, b: a == 0 and b > 0),
 ("Pseudo labels help both methods", ("FlSyncSemi", "FlSyncSup", "FlAsyncSemi", "FlAsyncSup"), lambda a, b, c, d: a > b and c > d), ("Federated training beats a campus alone", ("FlSyncSemi", "FlAsyncSemi", "FlLocal"), lambda a, b, c: min(a, b) > c), ("During the cut the asynchronous method is ahead", ("FlMidCutAsyncSemi", "FlMidCutSyncSemi"), lambda a, b: a > b), ("Undisturbed, the synchronous method is slightly better (a small effect, may flip with few runs)", ("FlSyncSemi", "FlAsyncSemi"), lambda a, b: a > b),
 ("The command lifecycle prevents double and late motion", ("CmdBad",), lambda a: a == 0), ("Narrow training misses 8 mm voids, wide training finds them", ("VoidNarrow", "VoidWide"), lambda a, b: a < 20 and b > 90), ("Fresh twins shorten delivery", ("ScTwinFresh", "ScHome"), lambda a, b: a < b)]
FIGS = [("brownout", "Brownout, packet by packet"), ("production", "Production"), ("ledger", "Ledger"), ("learning", "Learning"), ("voids", "Voids")]


def analyse(res, out):
    e = {**os.environ, "DREAMBED_RESULTS": os.path.abspath(res), "DREAMBED_PAPER": os.path.abspath(out)}; p = subprocess.run([sys.executable, "-W", "ignore", f"{ROOT}/experiments/analyze.py"], env=e, capture_output=True, text=True)
    if p.returncode: sys.exit(f"analysis of {res} failed:\n{p.stdout}{p.stderr}")
    return json.load(open(f"{out}/numbers.json"))["numbers"]


def num(x):
    if x is None: return None
    if x == "never": return math.inf
    try: v = float(x); return None if math.isnan(v) else v
    except ValueError: return None


def main(pub, mine, out):
    os.makedirs(out, exist_ok=True); A, B = analyse(pub, f"{out}/published"), analyse(mine, f"{out}/yours"); rows, cl = [], []
    for g, t, k, u, kind, tol in Q:
        a, b = num(A.get(k)), num(B.get(k)); v = "not run" if b is None else "depends on the computer" if kind == "host" else "varies by chance" if kind == "chance" else "agrees" if a == b or (math.isfinite(a) and math.isfinite(b) and abs(a - b) <= max(tol[0] * abs(a), tol[1]) + 1e-9) else "differs"; rows.append((g, t, A.get(k, "-"), B.get(k, "-"), u, v))
    for t, ks, f in C:
        x, y = [num(A.get(k)) for k in ks], [num(B.get(k)) for k in ks]; cl.append((t, "yes" if None not in x and f(*x) else "NO", "not run" if None in y else "yes" if f(*y) else "NO", ", ".join(B.get(k, "-") for k in ks)))
    done = [c for c in cl if c[2] != "not run"]; good = sum(c[2] == "yes" for c in done); chk = [r for r in rows if r[5] in ("agrees", "differs")]; ag = sum(r[5] == "agrees" for r in chk)
    head = f"{good} of {len(done)} statements of the paper hold in your run. {ag} of {len(chk)} values that should not depend on the computer agree within the tolerance."; mc = open(f"{out}/machine.txt").read() if os.path.exists(f"{out}/machine.txt") else ""
    md = f"# Comparison with the published results\n\n**{head}**\n\n" + (f"```\n{mc}```\n\n" if mc else "") + "## Statements\n\n| Statement | Published | Your run | Your values |\n|---|---|---|---|\n" + "".join(f"| {a} | {b} | {'**' + c + '**' if c == 'NO' else c} | {d} |\n" for a, b, c, d in cl)
    md += "\n## Values\n\n| Experiment | Quantity | Published | Your run | Unit | Verdict |\n|---|---|---|---|---|---|\n" + "".join(f"| {g} | {t} | {a} | {b} | {u} | {'**' + v + '**' if v == 'differs' else v} |\n" for g, t, a, b, u, v in rows)
    md += "\nTolerances are set in `experiments/compare.py`. With few repetitions (`--quick`) single deviations are expected; repeat that experiment with more before drawing a conclusion.\n"; open(f"{out}/COMPARISON.md", "w").write(md)
    with open(f"{out}/comparison.csv", "w", newline="") as f: w = csv.writer(f); w.writerow(["experiment", "quantity", "published", "yours", "unit", "verdict"]); w.writerows(rows)
    E = html.escape; pic = lambda d, n: f'<img src="{d}/figures/{n}.png" alt="">' if os.path.exists(f"{out}/{d}/figures/{n}.png") else "<p>not run</p>"
    open(f"{out}/comparison.html", "w").write("<!doctype html><meta charset=utf-8><title>DREAMBED comparison</title><style>body{font:16px/1.5 system-ui;margin:30px auto;max-width:1500px;padding:0 20px}.g{display:grid;grid-template-columns:1fr 1fr;gap:20px}img{max-width:100%}td,th{text-align:left;padding:4px 14px 4px 0;border-bottom:1px solid #ddd}.differs,.NO{color:#a33b00;font-weight:600}</style>"
        f"<h1>Comparison with the published results</h1><p><b>{E(head)}</b></p><div class=g><h2>Published</h2><h2>Your run</h2></div>" + "".join(f"<h3>{t}</h3><div class=g><div>{pic('published', n)}</div><div>{pic('yours', n)}</div></div>" for n, t in FIGS)
        + "<h2>Statements</h2><table><tr><th>Statement<th>Published<th>Your run<th>Your values</tr>" + "".join(f"<tr><td>{E(a)}<td>{b}<td class='{c}'>{c}<td>{E(d)}</tr>" for a, b, c, d in cl) + "</table><h2>Values</h2><table><tr><th>Experiment<th>Quantity<th>Published<th>Your run<th>Unit<th>Verdict</tr>" + "".join(f"<tr><td>{g}<td>{E(t)}<td>{a}<td>{b}<td>{u}<td class='{v}'>{v}</tr>" for g, t, a, b, u, v in rows) + "</table>")
    print(head); [print("  does not hold:", c[0], "|", c[3]) for c in done if c[2] == "NO"]; [print(f"  differs: {r[0]}, {r[1]}: published {r[2]}, yours {r[3]} {r[4]}") for r in rows if r[5] == "differs"]


if __name__ == "__main__":
    if len(sys.argv) != 4: sys.exit(__doc__)
    main(*sys.argv[1:])
