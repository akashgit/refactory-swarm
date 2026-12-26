#!/bin/sh
# Night 2 (2026-12-25/26), C2 on remote CPU cluster, $300: the design questions iteration 2 left open.
#   flat      seeds 6-8  -> flat n=6: do islands/global layer add anything over one shared pool?
#   flatcum   seeds 6-8  -> flat with the night-1 cumulative mode bandit (--mode-window 0): is the
#                           windowed bandit what improved iteration 2, or was it the machine?
#   nomig     seeds 6-8  -> lessons-only swarm n=6: lessons migration vs isolated islands
#   single    seeds 6-8  -> single n=9: the comparator for every arm
# One seed of every arm per wave (balanced against shared-node load). Then re-evaluate all 47 C2
# finals (night 1 + iterations 2 and 3) once, interleaved, on three pinned CPU pairs in parallel,
# merge, and write the analysis.
#
# usage (on the workspace, from ~/rs-i3 whose runs/ links to ~/rs-next/runs):
#   setsid -f sh scripts/iter3_c2.sh > runs/i3-c2.queue.log 2>&1
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
blk() { python3 scripts/cpuset.py "$1" "$2"; }
wave() {  # seed flat_off flatcum_off nomig_off single_off
  taskset -c "$(blk $2 14)" $SW run --problem c2 --arm flat --budget 25 --seed $1 --name i3-c2-flat-s$1 > runs/i3-c2-flat-s$1.log 2>&1 &
  taskset -c "$(blk $3 14)" $SW run --problem c2 --arm flat --mode-window 0 --budget 25 --seed $1 --name i3-c2-flatcum-s$1 > runs/i3-c2-flatcum-s$1.log 2>&1 &
  taskset -c "$(blk $4 14)" $SW run --problem c2 --arm swarm --no-migrant --budget 25 --seed $1 --name i3-c2-nomig-s$1 > runs/i3-c2-nomig-s$1.log 2>&1 &
  taskset -c "$(blk $5 4)" $SW run --problem c2 --arm single --budget 25 --seed $1 --name i3-c2-single-s$1 > runs/i3-c2-single-s$1.log 2>&1 &
}
wave 6 14 28 42 56
wave 7 60 74 88 102
sleep 30
while pgrep -f "problem c2 --arm (flat|swarm) .*--seed [67] " > /dev/null; do sleep 60; done
wave 8 14 28 42 106
wait
while [ ! -f runs/i2b-c2.done ]; do sleep 60; done
ALL="$(ls -d runs/night1/e*-c2-* runs/i2-c2-*-s? runs/i2b-c2-*-s? runs/i3-c2-*-s? | grep -v '\.log$' | tr '\n' ' ')"
$SW compare $ALL --at 2.5 --at 6.25 --at 12.5 --at 25 > runs/c2-final.compare.txt 2>&1
for k in 0 1 2; do
  REEVAL_OUT=runs/c2-final.reeval.r$k.json taskset -c "$(blk $((2 * k)) 2)" \
    .venv/bin/python scripts/reeval_interleaved.py 1 $ALL > runs/c2-final.reeval.r$k.txt 2>&1 &
done
wait
python3 scripts/merge_reeval.py runs/c2-final.reeval.json runs/c2-final.reeval.r0.json runs/c2-final.reeval.r1.json runs/c2-final.reeval.r2.json
python3 scripts/analyze_iter2.py runs/c2-final.reeval.json runs > runs/c2-final.analysis.txt 2>&1
echo "iter3_c2 done $(date)" > runs/i3-c2.done
