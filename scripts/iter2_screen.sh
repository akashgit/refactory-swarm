#!/bin/sh
# Iteration 2, headroom screen (remote CPU cluster CPU workspace): single and best-of-N at $10 on each new
# minimisation problem. A problem is worth comparing arms on only if `single` stays clearly below
# the reference and iteration beats independent samples (single > bon); otherwise it ranks arms by
# startup cost, as Heilbronn and circle packing did on night 1.
#
# Shares the workspace with iter2_c2.sh (CPU blocks 0-95): the singles start at once on blocks
# 96-107; the 6-slot bon runs start when the C2 6-slot runs have finished and freed blocks 0-83.
#
# usage (on the workspace): nohup setsid sh scripts/iter2_screen.sh > runs/i2-screen.queue.log 2>&1 &
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
mkdir -p runs
blk() { python3 scripts/cpuset.py "$1" "$2"; }
off=96
for p in c1 c3 erdos; do
  taskset -c "$(blk $off 4)" $SW run --problem $p --arm single --budget 10 --name i2-screen-$p-single > runs/i2-screen-$p-single.log 2>&1 &
  off=$((off + 4))
done
while pgrep -f "problem c2 --arm (swarm|islands)" > /dev/null; do sleep 60; done
off=0
for p in c1 c3 erdos; do
  taskset -c "$(blk $off 14)" $SW run --problem $p --arm bon --budget 10 --name i2-screen-$p-bon > runs/i2-screen-$p-bon.log 2>&1 &
  off=$((off + 14))
done
wait
$SW compare runs/i2-screen-*-single runs/i2-screen-*-bon --at 2.5 --at 5 --at 10 > runs/i2-screen.compare.txt 2>&1
echo "iter2_screen done $(date)" > runs/i2-screen.done
