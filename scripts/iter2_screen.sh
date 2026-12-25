#!/bin/sh
# Iteration 2, headroom screen (remote CPU cluster CPU workspace): single and best-of-N at $10 on each new
# minimisation problem. A problem is worth comparing arms on only if `single` stays clearly below
# the reference and iteration beats independent samples (single > bon); otherwise it ranks arms by
# startup cost, as Heilbronn and circle packing did on night 1.
#
# usage (on the workspace): nohup setsid sh scripts/iter2_screen.sh > runs/i2-screen.queue.log 2>&1 &
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
mkdir -p runs
for p in c1 c3 erdos; do
  for arm in single bon; do
    $SW run --problem $p --arm $arm --budget 10 --name i2-screen-$p-$arm > runs/i2-screen-$p-$arm.log 2>&1 &
  done
done
wait
$SW compare runs/i2-screen-* --at 2.5 --at 5 --at 10 > runs/i2-screen.compare.txt 2>&1
echo "iter2_screen done $(date)" > runs/i2-screen.done
