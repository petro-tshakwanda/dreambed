#!/usr/bin/env bash
# Runs every experiment of the paper in sequence (about three and a half hours on two cores). Results: results/*.jsonl
cd "$(dirname "$0")/.." && export PYTHONPATH=. ; PY=${PYTHON:-python3}
for e in ${@:-e0_calibration e1_interconnect e2_slicing e3_production e4_security e5_ledger e6_learning e7_commands e8_models e9_voids e1_trace}; do
  echo "== $e $(date +%T)"; $PY experiments/$e.py > results/$e.log 2>&1 || echo "   $e failed, see results/$e.log"; $PY -m dreambed.cli down >/dev/null 2>&1
done
echo "== done $(date +%T)"
