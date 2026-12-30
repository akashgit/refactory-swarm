#!/bin/sh
# The pre-registered study (docs/study1.md), run on the remote CPU workspace from the repo root.
#
#   STUDY_SEEDS="100 ... 115" setsid -f sh scripts/study.sh > runs/st.queue.log 2>&1
#   (STUDY_SKIP_RUNS=1 redoes only the re-scoring and analysis)
#
# 1. All runs through run_queue, singles first (longest), other arms interleaved by seed. CPUs per
#    run: 3 (deterministic grader) or 8 (grader depends on run time: STUDY_TIMED, by substring);
#    single-agent runs 2 or 3, since one agent grades one candidate at a time.
# 2. Finals of timed problems re-scored with the hidden test grader: 3 interleaved repetitions,
#    each split over 2 processes on its own CPU pair; merged into runs/st.reeval.test.json.
# 3. scripts/analyze_study.py -> runs/st.analysis.txt; then runs/st.done.
set -eu
PROBLEMS=${STUDY_PROBLEMS:-"benchmarks/srbench.py benchmarks/algotune_ode_stiff_vanderpol.py"}
SEEDS=${STUDY_SEEDS:-"100 101 102 103 104 105 106 107"}
TIMED=${STUDY_TIMED:-"algotune"}
M="--model claude-haiku-5-5 --budget 0.8"
: > runs/st.jobs
flags() {
  case $1 in
    single) echo "--layout single" ;;
    flat) echo "--layout flat --agents 6" ;;
    islands) echo "--layout islands --agents 6 --groups 3" ;;
    flat-adaptive) echo "--layout flat --agents 6 --stages adaptive" ;;
    flat-think) echo "--layout flat --agents 6 --stages fixed --shares research=0.15,strategize=0.2,build=0.4,review=0.25" ;;
  esac
}
job() {  # arm seed problem
  name=$(basename "$3" .py); timed=0
  for t in $TIMED; do case "$name" in *"$t"*) timed=1 ;; esac; done
  # One agent grades one candidate at a time, so single runs need few CPUs.
  if [ "$1" = single ]; then ncpu=$((2 + timed)); else ncpu=$((3 + 5 * timed)); fi
  echo "$ncpu st-$name-$1-s$2 --problem $3 $M $(flags $1) --seed $2" >> runs/st.jobs
}
for s in $SEEDS; do for prob in $PROBLEMS; do job single $s $prob; done; done   # longest first
for s in $SEEDS; do
  for arm in flat islands flat-adaptive flat-think; do
    for prob in $PROBLEMS; do job $arm $s $prob; done
  done
done
[ -n "${STUDY_SKIP_RUNS:-}" ] || python3 scripts/run_queue.py runs/st.jobs

# Re-score finals of timed problems with the hidden test grader.
timed_runs=""
for t in $TIMED; do timed_runs="$timed_runs $(ls -d runs/st-*$t*-s* 2>/dev/null | grep -v '\.log$' || true)"; done
if [ -n "$(echo $timed_runs | tr -d ' ')" ]; then
  list=$(echo $timed_runs | tr ' ' '\n' | python3 -c "import random,sys; r=[l for l in sys.stdin.read().split() if l]; random.Random(0).shuffle(r); print(' '.join(r))")
  n=$(echo $list | wc -w); half=$(( (n + 1) / 2 ))
  first=$(echo $list | tr ' ' '\n' | head -n $half | tr '\n' ' ')
  second=$(echo $list | tr ' ' '\n' | tail -n +$((half + 1)) | tr '\n' ' ')
  # CPU pairs from this process's allowed set (a container's CPUs need not start at 0).
  set -- $(python3 -c "import os; print(' '.join(map(str, sorted(os.sched_getaffinity(0))[:12])))")
  i=0
  for rep in 0 1 2; do
    for part in a b; do
      if [ $part = a ]; then L=$first; else L=$second; fi
      eval "c1=\${$((2*i+1))} c2=\${$((2*i+2))}"
      REEVAL_GRADER=test REEVAL_OUT=runs/st.reeval.r$rep$part.json taskset -c $c1,$c2 \
        .venv/bin/python scripts/reeval_interleaved.py 1 $L > runs/st.reeval.r$rep$part.txt 2>&1 &
      i=$((i + 1))
    done
  done
  wait
  python3 scripts/merge_reeval.py runs/st.reeval.test.json runs/st.reeval.r*[ab].json > runs/st.reeval.test.txt
  .venv/bin/python scripts/analyze_study.py runs runs/st.reeval.test.json > runs/st.analysis.txt 2>&1 || true
else
  .venv/bin/python scripts/analyze_study.py runs > runs/st.analysis.txt 2>&1 || true
fi
date > runs/st.done
