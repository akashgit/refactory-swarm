#!/bin/sh
# Iteration 3 main experiment (2026-12-27), Haiku 5.5 on remote CPU cluster: flat vs single vs bon at
# matched dollars on the problems that passed the screen. Go criterion (fixed in advance): flat
# beats single on at least one problem besides Opus-C2 (and the verdict is stronger if it also
# beats bon, which beat flat on C2 in the n=1 Haiku screen).
#
# usage (on the workspace, from ~/rs-next), one PROBLEM:BUDGET per problem:
#   SEEDS="0 1 2 3 4 5" setsid -f sh scripts/h_main.sh c2:0.80 c1:0.80 heilbronn:0.40 > runs/h-main.queue.log 2>&1
# Jobs go through scripts/run_queue.py (singles first: they take ~3x longer; flat and bon interleaved
# by seed). Then every final is re-evaluated 3 times, one repetition per pinned CPU pair in
# parallel, merged and analysed.
cd "$(dirname "$0")/.."
SEEDS="${SEEDS:-0 1 2 3 4 5}"
M="--model claude-haiku-5-5"
J=runs/h-main.jobs
: > $J
for s in $SEEDS; do for pb in "$@"; do p=${pb%%:*}; b=${pb#*:}
  echo "4 h-main-$p-single-s$s --problem $p --arm single $M --budget $b --seed $s" >> $J; done; done
for s in $SEEDS; do for pb in "$@"; do p=${pb%%:*}; b=${pb#*:}
  echo "14 h-main-$p-flat-s$s --problem $p --arm flat $M --budget $b --seed $s" >> $J
  echo "14 h-main-$p-bon-s$s --problem $p --arm bon $M --budget $b --seed $s" >> $J; done; done
python3 scripts/run_queue.py $J
ALL="$(ls -d runs/h-main-*-s* | grep -v '\.log$' | tr '\n' ' ')"
for k in 0 1 2; do
  REEVAL_OUT=runs/h-main.reeval.r$k.json taskset -c "$(python3 scripts/cpuset.py $((2 * k)) 2)" \
    .venv/bin/python scripts/reeval_interleaved.py 1 $ALL > runs/h-main.reeval.r$k.txt 2>&1 &
done
wait
python3 scripts/merge_reeval.py runs/h-main.reeval.json runs/h-main.reeval.r0.json runs/h-main.reeval.r1.json runs/h-main.reeval.r2.json
python3 scripts/analyze_h.py runs/h-main.reeval.json runs > runs/h-main.analysis.txt 2>&1
echo "h_main done $(date)" > runs/h-main.done
