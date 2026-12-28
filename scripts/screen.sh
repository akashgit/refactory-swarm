#!/bin/sh
# Headroom screen for candidate benchmark problems (run on the remote CPU workspace, repo root).
# Per problem: one best-of-n run ($0.30: independent first attempts) and two flat runs ($0.80,
# seeds 0 and 1: does a run keep climbing, and how far apart are two runs). Claude Haiku 5.5.
# Then scripts/analyze_screen.py decides which problems qualify.
#
#   setsid -f sh scripts/screen.sh benchmarks/commonmark.py benchmarks/toml.py ... > runs/scr.queue.log 2>&1
#
# NCPU per run: 4 for deterministic graders, 8 for graders that depend on run time
# (set SCREEN_TIMED="algotune heurigym ale" to name them by substring). SCREEN_TAG names the
# jobs/analysis/done files (default scr) so a second batch can run alongside the first.
set -eu
tag=${SCREEN_TAG:-scr}
: > runs/$tag.jobs
for prob in "$@"; do
  name=$(basename "$prob" .py)
  ncpu=4
  for t in ${SCREEN_TIMED:-}; do case "$name" in *"$t"*) ncpu=8 ;; esac; done
  common="--problem $prob --model claude-haiku-5-5 --agents 6"
  echo "$ncpu scr-$name-flat-s0 $common --layout flat --budget 0.8 --seed 0" >> runs/$tag.jobs
  echo "$ncpu scr-$name-flat-s1 $common --layout flat --budget 0.8 --seed 1" >> runs/$tag.jobs
  echo "$ncpu scr-$name-bon-s0 $common --layout best-of-n --budget 0.3 --seed 0" >> runs/$tag.jobs
done
python3 scripts/run_queue.py runs/$tag.jobs
.venv/bin/python scripts/analyze_screen.py runs > runs/$tag.analysis.txt 2>&1 || true
date > runs/$tag.done
