#!/bin/sh
# Iteration 2, C2 second batch (remote CPU cluster): completes the arm set under identical conditions on
# branch `next` and doubles n for the islands-vs-single question. Seeds 3-5 of flat, bon, islands
# and single at $25 ($300). Every wave holds one seed of every arm, so batch effects (shared-node
# load) are balanced across arms. CPU offsets avoid the first batch's singles (28-31, 60-63, 92-95)
# and the pair its re-evaluation uses (0-1). Then re-evaluate every iteration-2 C2 final together
# with night 1's (interleaved, 3 reps, pinned to one CPU pair) after the first batch's own
# re-evaluation has finished.
#
# usage (on the workspace): setsid -f sh scripts/iter2_c2b.sh > runs/i2b-c2.queue.log 2>&1
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
blk() { python3 scripts/cpuset.py "$1" "$2"; }
wave() {  # seed flat_off bon_off islands_off single_off
  taskset -c "$(blk $2 14)" $SW run --problem c2 --arm flat --budget 25 --seed $1 --name i2b-c2-flat-s$1 > runs/i2b-c2-flat-s$1.log 2>&1 &
  taskset -c "$(blk $3 14)" $SW run --problem c2 --arm bon --budget 25 --seed $1 --name i2b-c2-bon-s$1 > runs/i2b-c2-bon-s$1.log 2>&1 &
  taskset -c "$(blk $4 14)" $SW run --problem c2 --arm islands --budget 25 --seed $1 --name i2b-c2-islands-s$1 > runs/i2b-c2-islands-s$1.log 2>&1 &
  taskset -c "$(blk $5 4)" $SW run --problem c2 --arm single --budget 25 --seed $1 --name i2b-c2-single-s$1 > runs/i2b-c2-single-s$1.log 2>&1 &
}
wave 3 32 46 64 2
wave 4 78 96 110 6
sleep 30
while pgrep -f "problem c2 --arm (flat|bon|islands) .*--seed [34] " > /dev/null; do sleep 60; done
wave 5 32 46 64 10
wait
while [ ! -f runs/i2-c2.done ]; do sleep 60; done
ALL="$(ls -d runs/i2-c2-*-s? runs/i2b-c2-*-s? | tr '\n' ' ')"
OLD="$(ls -d runs/night1/e*-c2-* | grep -v '\.log$' | tr '\n' ' ')"
$SW compare $ALL --at 2.5 --at 6.25 --at 12.5 --at 25 > runs/i2-c2-all.compare.txt 2>&1
taskset -c "$(blk 0 2)" .venv/bin/python scripts/reeval_interleaved.py 3 $ALL $OLD > runs/i2-c2-all.reeval.txt 2>&1
mv runs/c2.reeval_all.json runs/i2-c2-all.reeval.json 2>/dev/null
echo "iter2_c2b done $(date)" > runs/i2b-c2.done
