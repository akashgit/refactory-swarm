#!/bin/sh
# Iteration 2, headroom screen for the binary merit factor (OpenAI release family 076, after the
# model's cutoff): single and best-of-N at $10 at N = 307 and N = 4099. CPU blocks avoid the C2
# singles (offsets 28-31, 60-63, 92-95) and the c1/c3/erdos screen singles (96-107).
#
# usage (on the workspace): setsid -f sh scripts/iter2_screen_merit.sh > runs/i2-merit.queue.log 2>&1
cd "$(dirname "$0")/.."
SW=.venv/bin/swarm
export GOOGLE_APPLICATION_CREDENTIALS="${GOOGLE_APPLICATION_CREDENTIALS:-$GOOGLE_APPLICATION_CREDENTIALS}"
blk() { python3 scripts/cpuset.py "$1" "$2"; }
taskset -c "$(blk 108 4)" $SW run --problem merit307 --arm single --budget 10 --name i2-screen-merit307-single > runs/i2-screen-merit307-single.log 2>&1 &
taskset -c "$(blk 112 4)" $SW run --problem merit4099 --arm single --budget 10 --name i2-screen-merit4099-single > runs/i2-screen-merit4099-single.log 2>&1 &
taskset -c "$(blk 0 14)" $SW run --problem merit307 --arm bon --budget 10 --name i2-screen-merit307-bon > runs/i2-screen-merit307-bon.log 2>&1 &
taskset -c "$(blk 14 14)" $SW run --problem merit4099 --arm bon --budget 10 --name i2-screen-merit4099-bon > runs/i2-screen-merit4099-bon.log 2>&1 &
wait
$SW compare runs/i2-screen-merit307-single runs/i2-screen-merit307-bon --at 2.5 --at 5 --at 10 > runs/i2-merit307.compare.txt 2>&1
$SW compare runs/i2-screen-merit4099-single runs/i2-screen-merit4099-bon --at 2.5 --at 5 --at 10 > runs/i2-merit4099.compare.txt 2>&1
echo "iter2_screen_merit done $(date)" > runs/i2-merit.done
