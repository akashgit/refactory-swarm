#!/bin/sh
# Is adaptive stage allocation better than the rules? flat vs flat-adaptive, Haiku 5.5, $0.80:
# C2 seeds 14-19 (names cfg-*, pooled with scripts/all_configs.sh) and C1 seeds 0-5 (cfgc1-*).
# Then re-evaluate them, plus the earlier C1 finals whose re-scoring the stdlib-shadowing bug broke
# (pass their directory in H_MAIN_C1, default runs/), and analyse both problems.
#
# usage (many-core machine, repo root, model credentials in the environment):
#   H_MAIN_C1=~/old/runs setsid -f sh scripts/adaptive_check.sh > runs/adp.queue.log 2>&1
cd "$(dirname "$0")/.."
OLD="${H_MAIN_C1:-runs}"
J=runs/adp.jobs
: > $J
for s in 14 15 16 17 18 19; do for c in flat flat-adaptive; do
  echo "14 cfg-$c-s$s --config examples/$c.toml --seed $s" >> $J; done; done
for s in 0 1 2 3 4 5; do for c in flat flat-adaptive; do
  echo "14 cfgc1-$c-s$s --config examples/$c.toml --problem c1 --seed $s" >> $J; done; done
python3 scripts/run_queue.py $J
NEW="$(for s in 14 15 16 17 18 19; do ls -d runs/cfg-flat-s$s runs/cfg-flat-adaptive-s$s; done | tr '\n' ' ')"
C1="$(ls -d runs/cfgc1-*-s? $OLD/h-main-c1-*-s? | grep -v '\.log$' | tr '\n' ' ')"
for k in 0 1 2; do
  REEVAL_OUT=runs/adp.reeval.c2.r$k.json taskset -c "$(python3 scripts/cpuset.py $((4 * k)) 2)" \
    .venv/bin/python scripts/reeval_interleaved.py 1 $NEW > runs/adp.reeval.c2.r$k.txt 2>&1 &
  REEVAL_OUT=runs/adp.reeval.c1.r$k.json taskset -c "$(python3 scripts/cpuset.py $((4 * k + 2)) 2)" \
    .venv/bin/python scripts/reeval_interleaved.py 1 $C1 > runs/adp.reeval.c1.r$k.txt 2>&1 &
done
wait
for p in c1 c2; do
  python3 scripts/merge_reeval.py runs/adp.reeval.$p.json runs/adp.reeval.$p.r0.json runs/adp.reeval.$p.r1.json runs/adp.reeval.$p.r2.json > /dev/null
done
echo "adaptive_check done $(date)" > runs/adp.done
