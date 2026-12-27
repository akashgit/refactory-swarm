#!/bin/sh
# Iteration 3 screen (2026-12-27), Haiku 5.5 on remote CPU cluster, about $7: which problems have headroom
# for a weaker model, and a first look at flat vs single on each.
#   6 problems x {single, flat, bon}, $0.40 each (~50 single candidates).
# Pass: the first builds are far from the best found, and single beats bon (iteration matters).
# Wave 1: all singles (4 CPUs each) and flats (14 each) plus two bons; the other bons start in the
# flats' CPU blocks once those finish.
#
# usage (on the workspace, from ~/rs-next):
#   setsid -f sh scripts/h_screen.sh > runs/h-screen.queue.log 2>&1
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
M="--model claude-haiku-5-5 --budget 0.40 --seed 0"
blk() { python3 scripts/cpuset.py "$1" "$2"; }
go() {  # problem arm offset count
  taskset -c "$(blk $3 $4)" $SW run --problem $1 --arm $2 $M --name h-screen-$1-$2 > runs/h-screen-$1-$2.log 2>&1 &
}
i=0
for p in c2 c1 c3 erdos circle_packing heilbronn; do
  go $p single $((4 * i)) 4
  go $p flat $((24 + 14 * i)) 14
  i=$((i + 1))
done
go c2 bon 108 14
go circle_packing bon 122 14
sleep 30
while pgrep -f "[a]rm flat .*h-screen" > /dev/null; do sleep 60; done
i=0
for p in c1 c3 erdos heilbronn; do
  go $p bon $((24 + 14 * i)) 14
  i=$((i + 1))
done
wait
echo "h_screen done $(date)" > runs/h-screen.done
