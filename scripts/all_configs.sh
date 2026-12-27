#!/bin/sh
# Every configuration in examples/ on one problem (C2, Haiku 5.5, $0.80 each): single, flat,
# flat-adaptive, flat-fixed, islands, swarm, swarm-lessons, swarm-adaptive, best-of-n, seeds 10-13,
# through scripts/run_queue.py (each run on its own CPUs; singles first, they take ~4x longer). Then an
# interleaved re-evaluation (3 reps in parallel on pinned CPU pairs) and scripts/analyze_configs.py.
#
# usage (many-core machine, repo root, model credentials in the environment):
#   setsid -f sh scripts/all_configs.sh > runs/cfg.queue.log 2>&1
cd "$(dirname "$0")/.."
SEEDS="${SEEDS:-10 11 12 13}"
J=runs/cfg.jobs
mkdir -p runs
: > $J
for s in $SEEDS; do echo "4 cfg-single-s$s --config examples/single.toml --seed $s" >> $J; done
for s in $SEEDS; do for f in examples/*.toml; do n=$(basename $f .toml); [ $n = single ] && continue
  echo "14 cfg-$n-s$s --config $f --seed $s" >> $J; done; done
python3 scripts/run_queue.py $J
ALL="$(ls -d runs/cfg-*-s* | grep -v '\.log$' | tr '\n' ' ')"
for k in 0 1 2; do
  REEVAL_OUT=runs/cfg.reeval.r$k.json taskset -c "$(python3 scripts/cpuset.py $((2 * k)) 2)" \
    .venv/bin/python scripts/reeval_interleaved.py 1 $ALL > runs/cfg.reeval.r$k.txt 2>&1 &
done
wait
python3 scripts/merge_reeval.py runs/cfg.reeval.json runs/cfg.reeval.r0.json runs/cfg.reeval.r1.json runs/cfg.reeval.r2.json
python3 scripts/analyze_configs.py runs runs/cfg.reeval.json > runs/cfg.analysis.txt 2>&1
echo "all_configs done $(date)" > runs/cfg.done
