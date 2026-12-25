"""Print a disjoint CPU block for `taskset -c`: the START-th to START+COUNT-1-th CPU of this
process's affinity set (sorted). Gives each concurrent run its own cores on a shared many-core
node, so one run's programs cannot slow another's.

usage: python3 scripts/cpuset.py START COUNT
"""

import os
import sys

start, count = int(sys.argv[1]), int(sys.argv[2])
cpus = sorted(os.sched_getaffinity(0))
if start + count > len(cpus):
    raise SystemExit(f"need CPUs {start}..{start + count - 1}, have {len(cpus)}")
print(",".join(map(str, cpus[start:start + count])))
