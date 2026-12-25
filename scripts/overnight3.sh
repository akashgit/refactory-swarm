#!/bin/sh
# Third queue, after overnight2: Java with a non-saturating local grader (java_build_mixed:
# 12 train trees including 6 hard ones; 9 validation, 9 test). $20 per arm, parallel arms only.
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
while [ ! -f runs/overnight2.done ]; do sleep 60; done
for arm in swarm flat bon; do
  $SW run --problem java_build_mixed --arm $arm --budget 20 --name e7-java_build_mixed-$arm \
      > runs/e7-java_build_mixed-$arm.log 2>&1 &
done
wait
$SW compare runs/e7-java_build_mixed-swarm runs/e7-java_build_mixed-flat runs/e7-java_build_mixed-bon \
    --at 2 --at 5 --at 10 --at 20 > runs/e7-java_build_mixed.compare.txt 2>&1
.venv/bin/python scripts/holdout_all.py runs/e7-java_build_mixed-swarm runs/e7-java_build_mixed-flat \
    runs/e7-java_build_mixed-bon > runs/e7-java_build_mixed.holdout_all.txt 2>&1
echo "overnight3 done $(date)" > runs/overnight3.done
