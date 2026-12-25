#!/bin/sh
# Overnight queue. Batches of parallel arms (swarm/flat/bon) run one after another to limit CPU
# contention; the arms inside a batch run concurrently so they share machine conditions. The
# single-agent arm is wall-clock slow (one task at a time), so it runs in the background with a
# wall cap and is not waited on; compare tables are regenerated at the end once singles finish.
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm

wait_for() {  # wait until each named run has a summary.json
  for r in "$@"; do
    while [ ! -f "runs/$r/summary.json" ]; do sleep 60; done
  done
}

compare() {  # compare <tag> <problem> <budget>
  q=$(python3 -c "b=float('$3'); print(' '.join(f'--at {b*f:g}' for f in (0.1,0.25,0.5,1)))")
  $SW compare "runs/$1-$2-swarm" "runs/$1-$2-flat" "runs/$1-$2-single" "runs/$1-$2-bon" $q \
      > "runs/$1-$2.compare.txt" 2>&1
}

batch() {  # batch <tag> <problem> <budget> [extra args...]
  tag="$1"; problem="$2"; budget="$3"; shift 3
  $SW run --problem "$problem" --arm single --budget "$budget" --name "$tag-$problem-single" \
      --max-wall 14400 "$@" > "runs/$tag-$problem-single.log" 2>&1 &
  pids=""
  for arm in swarm flat bon; do
    $SW run --problem "$problem" --arm "$arm" --budget "$budget" --name "$tag-$problem-$arm" \
        "$@" > "runs/$tag-$problem-$arm.log" 2>&1 &
    pids="$pids $!"
  done
  wait $pids
  compare "$tag" "$problem" "$budget"
}

# C2 (e1) is already running; wait for its parallel arms.
wait_for e1-c2-swarm e1-c2-flat e1-c2-bon
compare e1 c2 25
# The hard Java items are verified separately; runs/java_hard.ready marks them usable. Fall back
# to the original java_build split if they are not ready within 2 hours.
n=0; while [ ! -f runs/java_hard.ready ] && [ $n -lt 120 ]; do sleep 60; n=$((n+1)); done
if [ -f runs/java_hard.ready ]; then JP=java_build_hard; else JP=java_build; fi
batch e3 $JP 20
batch e2 heilbronn 10 --target 0.9999
batch e4 circle_packing 10 --target 0.9999
wait  # remaining background single-agent arms (children of this shell)
compare e3 $JP 20; compare e2 heilbronn 10; compare e4 circle_packing 10
echo "overnight queue done $(date)" > runs/overnight.done
