#!/usr/bin/env bash
# Repeats the experiments of the paper and compares the results with the published ones. The published results stay untouched.
#   sudo scripts/reproduce.sh --quick          fewer repetitions, about 2 hours
#   sudo scripts/reproduce.sh --full           as in the paper, about 4 hours
# Options:  --name NAME          folder runs/NAME (default: quick or full plus the date)
#           --cores 0,2          restrict the run to some logical processors (the paper used two)
#           --only "e2_slicing"  only these experiments; with an existing --name they are added to that run
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")/.."; ROOT=$PWD; mode=""; name=""; cores=""; only=""
while [ $# -gt 0 ]; do case "$1" in --quick) mode=quick;; --full) mode=full;; --name) name=$2; shift;; --cores) cores=$2; shift;; --only) only=$2; shift;; *) sed -n 2,8p "$0"; exit 1;; esac; shift; done
[ -n "$mode" ] || { sed -n 2,8p "$0"; exit 1; }
case "$name" in *[!A-Za-z0-9._-]*) echo "NAME may hold letters, digits, dot, dash and underscore"; exit 1;; esac
[ -x .venv/bin/dreambed ] || { echo "run  sudo scripts/setup_host.sh  first"; exit 1; }
export PYTHON=$ROOT/.venv/bin/python PATH=$ROOT/.venv/bin:$PATH; out=$ROOT/runs/${name:-$mode-$(date +%Y%m%d-%H%M)}; mkdir -p "$out/data"
if [ -z "$only" ] && ls "$out"/data/*.jsonl >/dev/null 2>&1; then echo "$out already holds results; choose another --name"; exit 1; fi
own(){ [ -n "${SUDO_USER:-}" ] && chown -R "$SUDO_USER": "$ROOT/runs" "$ROOT/models" 2>/dev/null; }
trap 'echo; echo "interrupted, cleaning up"; dreambed down >/dev/null 2>&1; own; exit 130' INT TERM
bash scripts/preflight.sh || exit 1
{ echo "date: $(date -Is)"; echo "mode: $mode  cores: ${cores:-all}"; echo "commit: $(git -c safe.directory="$ROOT" rev-parse --short HEAD 2>/dev/null)"; echo "kernel: $(uname -r)"; lscpu | grep -E "^(Model name|CPU\(s\))"; free -h | sed -n 2p; $PYTHON --version; .venv/bin/pip freeze 2>/dev/null | grep -iE "^(numpy|scipy|os-ken|asyncua|paho)"; ovs-vsctl --version | head -1; } > "$out/machine.txt"
echo; echo "Training the inspection model"; dreambed train || exit 1
echo; echo "Smoke test: start four campuses, make one part, stop"
if ! (dreambed up && dreambed order | tee "$out/smoke.txt" && grep -q DONE "$out/smoke.txt"); then echo "Smoke test failed. Logs: /run/dreambed/log  (then: sudo -E env PATH=\$PATH dreambed down)"; own; exit 1; fi
dreambed down
echo; echo "Experiments ($mode). Results: $out/data. The computer will not suspend meanwhile."
[ $mode = quick ] && export REPS=2 REPS_E1=3; export DREAMBED_RESULTS=$out/data
run=(bash experiments/run_all.sh $only); [ -n "$cores" ] && run=(taskset -c "$cores" "${run[@]}")
command -v systemd-inhibit >/dev/null && [ -d /run/systemd/system ] && run=(systemd-inhibit --what=sleep:idle:handle-lid-switch --why="DREAMBED experiments" "${run[@]}")
"${run[@]}"; rc=$?
echo; $PYTHON experiments/compare.py results "$out/data" "$out"; own
[ $rc = 0 ] || echo "Some experiments failed; their rows are missing from the comparison."
echo "Report: $out/COMPARISON.md   Figures side by side: $out/comparison.html"
