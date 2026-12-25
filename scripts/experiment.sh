#!/bin/sh
# Run the four arms on one problem at one budget, then compare.
# usage: sh scripts/experiment.sh <problem> <budget_usd> [tag] [extra swarm-run args...]
set -e
problem="$1"; budget="$2"; tag="${3:-e1}"
shift 3 2>/dev/null || shift $#
cd "$(dirname "$0")/.."
for arm in swarm flat single bon; do
  uv run swarm run --problem "$problem" --arm "$arm" --budget "$budget" \
     --name "$tag-$problem-$arm" "$@" > "runs/$tag-$problem-$arm.log" 2>&1 &
done
wait
uv run swarm compare runs/$tag-$problem-swarm runs/$tag-$problem-flat runs/$tag-$problem-single runs/$tag-$problem-bon
