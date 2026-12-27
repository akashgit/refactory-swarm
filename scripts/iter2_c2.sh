#!/bin/sh
# Iteration 2, C2 (runs on the remote CPU cluster CPU workspace, not the Mac): branch `next` (windowed mode
# bandit) with n=3 each of lessons-only swarm, isolated islands and single, all in one batch at $25.
# Then re-evaluate these finals interleaved with night 1's C2 finals (copied to runs/night1/), on
# the same machine, so old-code and new-code finals are scored under identical conditions.
#
# usage (on the workspace): nohup setsid sh scripts/iter2_c2.sh > runs/i2-c2.queue.log 2>&1 &
# Vertex credentials: GOOGLE_APPLICATION_CREDENTIALS (default: RAM-only copy in /dev/shm).
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
mkdir -p runs
# Disjoint CPU blocks: 2 per slot + 2 for the controller (even-aligned, SMT siblings adjacent), so
# every program in every arm gets the same share: 6-slot arms 14 CPUs, single 4. Total 96.
blk() { python3 scripts/cpuset.py "$1" "$2"; }
off=0
for s in 0 1 2; do
  taskset -c "$(blk $off 14)" $SW run --problem c2 --arm swarm --no-migrant --budget 25 --seed $s --name i2-c2-nomig-s$s > runs/i2-c2-nomig-s$s.log 2>&1 &
  off=$((off + 14))
  taskset -c "$(blk $off 14)" $SW run --problem c2 --arm islands --budget 25 --seed $s --name i2-c2-islands-s$s > runs/i2-c2-islands-s$s.log 2>&1 &
  off=$((off + 14))
  taskset -c "$(blk $off 4)" $SW run --problem c2 --arm single --budget 25 --seed $s --name i2-c2-single-s$s > runs/i2-c2-single-s$s.log 2>&1 &
  off=$((off + 4))
done
wait
NEW=$(ls -d runs/i2-c2-*-s? | tr '\n' ' ')
OLD=$(ls -d runs/night1/e*-c2-* 2>/dev/null | grep -v '\.log$' | tr '\n' ' ')
$SW compare $NEW --at 2.5 --at 6.25 --at 12.5 --at 25 > runs/i2-c2.compare.txt 2>&1
taskset -c "$(blk 0 2)" .venv/bin/python scripts/reeval_interleaved.py 3 $NEW $OLD > runs/i2-c2.reeval.txt 2>&1
mv runs/c2.reeval_all.json runs/i2-c2.reeval.json 2>/dev/null
echo "iter2_c2 done $(date)" > runs/i2-c2.done
