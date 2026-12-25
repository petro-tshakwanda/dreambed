#!/usr/bin/env bash
# Runs the experiments of the paper in sequence (about four hours). Usage: run_all.sh [experiment ...]
#   REPS=2              fewer repetitions than in the paper
#   REPS_E1=3           the same for E1 alone
#   DREAMBED_RESULTS=   write somewhere else than results/
cd "$(dirname "$0")/.." && export PYTHONPATH=. ; PY=${PYTHON:-python3}; R=${DREAMBED_RESULTS:-results}; mkdir -p "$R"; bad=0
for e in ${@:-e0_calibration e1_interconnect e2_slicing e3_production e4_security e5_ledger e6_learning e7_commands e8_models e9_voids e1_trace}; do
  echo "== $e $(date +%T)"; n=${REPS:-}; [ $e = e1_interconnect ] && n=${REPS_E1:-$n}; $PY experiments/$e.py $n > "$R/$e.log" 2>&1 || { echo "   $e FAILED, see $R/$e.log"; bad=1; }; $PY -m dreambed.cli down >/dev/null 2>&1
done
echo "== done $(date +%T)"; exit $bad
