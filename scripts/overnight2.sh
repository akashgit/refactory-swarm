#!/bin/sh
# Second overnight queue, after scripts/overnight.sh's parallel batches finish.
#   e5: C2 ablation of the global layer, on a fresh replicate: swarm vs isolated islands (framings,
#       no epoch layer) vs swarm without elite migration (lessons only). Same budget as e1.
#   e6: C2 replicate of the flat and best-of-N baselines.
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
for r in e4-circle_packing-swarm e4-circle_packing-flat e4-circle_packing-bon; do
  while [ ! -f "runs/$r/summary.json" ]; do sleep 60; done
done
q="--at 2.5 --at 6.25 --at 12.5 --at 25"

$SW run --problem c2 --arm swarm --budget 25 --seed 1 --name e5-c2-swarm > runs/e5-c2-swarm.log 2>&1 &
$SW run --problem c2 --arm islands --budget 25 --seed 1 --name e5-c2-islands > runs/e5-c2-islands.log 2>&1 &
$SW run --problem c2 --arm swarm --no-migrant --budget 25 --seed 1 --name e5-c2-nomig > runs/e5-c2-nomig.log 2>&1 &
wait
$SW compare runs/e1-c2-swarm runs/e5-c2-swarm runs/e5-c2-islands runs/e5-c2-nomig $q > runs/e5-c2.compare.txt 2>&1

$SW run --problem c2 --arm flat --budget 25 --seed 1 --name e6-c2-flat > runs/e6-c2-flat.log 2>&1 &
$SW run --problem c2 --arm bon --budget 25 --seed 1 --name e6-c2-bon > runs/e6-c2-bon.log 2>&1 &
wait
$SW compare runs/e1-c2-swarm runs/e5-c2-swarm runs/e1-c2-flat runs/e6-c2-flat runs/e1-c2-bon \
    runs/e6-c2-bon runs/e5-c2-islands runs/e5-c2-nomig $q > runs/e6-c2.compare.txt 2>&1
echo "overnight2 done $(date)" > runs/overnight2.done
