#!/bin/bash
# Watch a remote scripts/pipeline.sh run from a laptop. Prints ONE line and exits on the first event
# worth acting on, so it can run as a background job that wakes you (or an agent) up:
#   STATUS <contents of runs/TAG.status> | <last heartbeat>     the pipeline finished (ok or failed)
#   STALE <age>s | <heartbeat>     heartbeat older than STALE_S: the pipeline died (e.g. kill -9)
#   HUNG <age>s | <heartbeat>      run_queue progress older than STALE_S during the queue step
#   UNREACHABLE                    ssh failed for 30 minutes
#   CHECKIN | <heartbeat>          nothing happened for CHECKIN_S seconds (re-arm to keep watching)
# Keep the laptop awake while it runs:  caffeinate -is bash scripts/watch.sh HOST REPO TAG
#
# usage: bash scripts/watch.sh SSH_HOST REMOTE_REPO_DIR TAG [CHECKIN_S=7200] [STALE_S=1200]
host=$1; repo=$2; tag=$3; checkin=${4:-7200}; stale=${5:-1200}
start=$(date +%s); last_ok=$start
while :; do
  out=$(timeout 60 ssh -n -o ConnectTimeout=20 -o BatchMode=yes "$host" \
    "builtin cd $repo 2>/dev/null || cd $repo || exit 1
     echo \"S:\$(cat runs/$tag.status 2>/dev/null)\"
     echo \"H:\$(cat runs/$tag.heartbeat 2>/dev/null)\"
     if [ -f runs/$tag.heartbeat ]; then echo \"A:\$(( \$(date +%s) - \$(stat -c %Y runs/$tag.heartbeat) ))\"; else echo A:-1; fi" \
    2>/dev/null)
  now=$(date +%s)
  if [ -n "$out" ]; then
    last_ok=$now
    status=$(printf '%s\n' "$out" | sed -n 's/^S://p')
    beat=$(printf '%s\n' "$out" | sed -n 's/^H://p')
    age=$(printf '%s\n' "$out" | sed -n 's/^A://p')
    if [ -n "$status" ]; then echo "STATUS $status | $beat"; exit 0; fi
    if [ "$age" -gt "$stale" ] 2>/dev/null; then echo "STALE ${age}s | $beat"; exit 1; fi
    if [ "$age" = "-1" ] && [ $((now - start)) -gt "$stale" ]; then echo "STALE no heartbeat"; exit 1; fi
    pa=$(printf '%s\n' "$beat" | sed -n 's/.*progress_age=\(-\{0,1\}[0-9]*\).*/\1/p')
    case "$beat" in *step=queue*)
      if [ -n "$pa" ] && [ "$pa" -gt "$stale" ]; then echo "HUNG ${pa}s | $beat"; exit 1; fi ;;
    esac
  elif [ $((now - last_ok)) -gt 1800 ]; then
    echo "UNREACHABLE for 30 min"; exit 1
  fi
  if [ $((now - start)) -gt "$checkin" ]; then echo "CHECKIN | $beat"; exit 0; fi
  sleep 120
done
