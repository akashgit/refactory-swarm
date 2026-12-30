#!/bin/bash
# Self-completing experiment pipeline for the remote CPU workspace (docs/study2.md). From the repo root:
#
#   PIPELINE_CRED=<RAM-only credential file, deleted on exit> \
#   PIPELINE_ANALYZE="<command whose output becomes runs/TAG.analysis.txt>" \
#   setsid -f bash scripts/pipeline.sh TAG JOBS_FILE > runs/TAG.pipeline.log 2>&1 < /dev/null
#
# Steps: preflight -> run_queue -> re-score every final with the hidden test grader -> analysis.
# On ANY exit (success, error, TERM/INT/HUP) the trap deletes the credential and writes
# runs/TAG.status: "ok ..." or "failed step=<step> rc=<n> ...". A watcher only needs that file plus
# runs/TAG.heartbeat, which a helper process rewrites every 30 s while this script is alive:
#   <UTC time> step=<step> progress_age=<s since run_queue last wrote> <run_queue progress line>
#
# Options (environment):
#   PIPELINE_QUEUE_OPTS  run_queue options (default "--retries 1 --max-failures 3")
#   PIPELINE_REPS, PIPELINE_PARTS  re-score repetitions and parallel parts (default 3, 4)
#   PIPELINE_SKIP_RUNS=1 skip the queue (redo re-scoring and analysis on existing runs)
#   PIPELINE_FAIL_AT=<step>  test hook: fail on purpose at the start of that step
set -euo pipefail
TAG=$1
JOBS=$2
REPS=${PIPELINE_REPS:-3}
PARTS=${PIPELINE_PARTS:-4}
QUEUE_OPTS=${PIPELINE_QUEUE_OPTS:-"--retries 1 --max-failures 3"}
ANALYZE=${PIPELINE_ANALYZE:-}
STEP=start
BEAT=""
SELF=$$

log() { echo "$(date -u +%FT%TZ) pipeline[$TAG]: $*"; }
step() {
  STEP=$1
  echo "$STEP" > "runs/$TAG.step"
  log "step $STEP"
  if [ "${PIPELINE_FAIL_AT:-}" = "$STEP" ]; then log "failing on purpose (PIPELINE_FAIL_AT)"; exit 9; fi
}
finish() {
  rc=$?
  trap - EXIT TERM INT HUP
  if [ -n "${PIPELINE_CRED:-}" ]; then
    rm -f "$PIPELINE_CRED"
    if [ -e "$PIPELINE_CRED" ]; then log "WARNING: credential still present"; else log "credential deleted"; fi
  fi
  if [ -n "$BEAT" ]; then kill "$BEAT" 2>/dev/null || true; fi
  if [ "$rc" -eq 0 ]; then msg="ok${NOTE:+ $NOTE}"; else msg="failed step=$STEP rc=$rc"; fi
  echo "$msg $(date -u +%FT%TZ)" > "runs/$TAG.status"
  log "$msg"
  exit "$rc"
}
trap finish EXIT
trap 'log "signal received"; exit 143' TERM INT HUP
NOTE=""
rm -f "runs/$TAG.status" "runs/$TAG.progress"

# Heartbeat helper: stops by itself when this script's process is gone (so kill -9 shows as stale).
(
  while kill -0 "$SELF" 2>/dev/null; do
    now=$(date +%s)
    if [ -f "runs/$TAG.progress" ]; then
      age=$(( now - $(stat -c %Y "runs/$TAG.progress") ))
      prog=$(cat "runs/$TAG.progress")
    else
      age=-1; prog=""
    fi
    echo "$(date -u +%FT%TZ) step=$(cat "runs/$TAG.step" 2>/dev/null) progress_age=$age $prog" \
      > "runs/$TAG.heartbeat.tmp" && mv "runs/$TAG.heartbeat.tmp" "runs/$TAG.heartbeat"
    sleep 30
  done
) &
BEAT=$!

step preflight
ncpu=$(python3 -c 'import os; print(len(os.sched_getaffinity(0)))')
log "cpus available: $ncpu"
[ "$ncpu" -ge 16 ] || { log "too few CPUs"; exit 3; }
free_kb=$(df -Pk runs | awk 'NR==2 {print $4}')
[ "$free_kb" -gt 5000000 ] || { log "less than 5 GB free"; exit 3; }
if [ -n "${PIPELINE_CRED:-}" ]; then [ -s "$PIPELINE_CRED" ] || { log "credential missing"; exit 3; }; fi
# Model-written code must run isolated (swarm.sandbox): fail here, not silently unisolated.
export SWARM_ISOLATE=1
.venv/bin/python -c 'from swarm import sandbox; assert sandbox.isolation_enabled()' \
  || { log "sandbox isolation unavailable"; exit 3; }
log "sandbox isolation on"
njobs=$(grep -cv '^[[:space:]]*\(#\|$\)' "$JOBS")
log "$njobs jobs in $JOBS"
if [ -z "${PIPELINE_SKIP_RUNS:-}" ]; then
  for name in $(awk '!/^[[:space:]]*#/ && NF {print $2}' "$JOBS"); do
    [ ! -e "runs/$name" ] || { log "runs/$name already exists"; exit 3; }
  done
fi
for p in $(awk '{for (i = 1; i < NF; i++) if ($i == "--problem") print $(i + 1)}' "$JOBS" | sort -u); do
  .venv/bin/swarm check "$p" > "runs/$TAG.check.$(basename "$p" .py).txt" 2>&1 \
    || { log "swarm check failed for $p"; exit 3; }
done
grep -v '^[[:space:]]*\(#\|$\)' "$JOBS" | while read -r _ name args; do
  # shellcheck disable=SC2086
  .venv/bin/swarm run $args --name "$name" --dry-run > /dev/null \
    || { log "dry-run failed for $name"; exit 3; }
done
log "preflight passed"

step queue
if [ -z "${PIPELINE_SKIP_RUNS:-}" ]; then
  set +e
  # shellcheck disable=SC2086
  python3 scripts/run_queue.py "$JOBS" --heartbeat "runs/$TAG.progress" $QUEUE_OPTS
  qrc=$?
  set -e
  if [ "$qrc" -eq 1 ]; then
    NOTE="some-jobs-failed"; log "some jobs failed after retries; continuing"
  elif [ "$qrc" -ne 0 ]; then
    log "run_queue exited $qrc"; exit "$qrc"
  fi
fi

step rescore
.venv/bin/python scripts/rescore_batch.py "$JOBS" "$TAG" --reps "$REPS" --parts "$PARTS" --grader test

step analysis
if [ -n "$ANALYZE" ]; then
  bash -c "$ANALYZE" > "runs/$TAG.analysis.txt" 2>&1
fi

step done
