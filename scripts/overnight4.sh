#!/bin/sh
# Fourth queue, after overnight3: a third C2 replicate of every configuration in one batch, then
# re-evaluate all C2 finals together (interleaved) so cross-batch load differences cancel.
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
while [ ! -f runs/overnight3.done ]; do sleep 60; done
$SW run --problem c2 --arm swarm --budget 25 --seed 2 --name e8-c2-swarm > runs/e8-c2-swarm.log 2>&1 &
$SW run --problem c2 --arm flat --budget 25 --seed 2 --name e8-c2-flat > runs/e8-c2-flat.log 2>&1 &
$SW run --problem c2 --arm bon --budget 25 --seed 2 --name e8-c2-bon > runs/e8-c2-bon.log 2>&1 &
$SW run --problem c2 --arm islands --budget 25 --seed 2 --name e8-c2-islands > runs/e8-c2-islands.log 2>&1 &
$SW run --problem c2 --arm swarm --no-migrant --budget 25 --seed 2 --name e8-c2-nomig > runs/e8-c2-nomig.log 2>&1 &
wait
ALL="runs/e1-c2-swarm runs/e5-c2-swarm runs/e8-c2-swarm runs/e1-c2-flat runs/e6-c2-flat runs/e8-c2-flat
     runs/e1-c2-bon runs/e6-c2-bon runs/e8-c2-bon runs/e5-c2-islands runs/e8-c2-islands
     runs/e5-c2-nomig runs/e8-c2-nomig"
$SW compare $ALL --at 2.5 --at 6.25 --at 12.5 --at 25 > runs/c2-all.compare.txt 2>&1
.venv/bin/python scripts/reeval_interleaved.py 3 $ALL > runs/c2-all.reeval.txt 2>&1
echo "overnight4 done $(date)" > runs/overnight4.done
