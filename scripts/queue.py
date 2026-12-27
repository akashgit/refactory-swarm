"""Run swarm jobs on a many-core node, each pinned to its own CPUs, starting jobs as CPUs free up.

Jobs start in file order (put the longest first). Each gets `ncpu` CPUs from this process's
affinity set via taskset, so concurrent runs cannot slow each other's programs.

Jobs file, one per line:  NCPU NAME swarm-run-arguments...   (blank lines and # comments skipped)
Each runs as `.venv/bin/swarm run ARGS --name NAME > runs/NAME.log`.

usage: python3 scripts/queue.py JOBS_FILE
"""

import os
import subprocess
import sys
import time

jobs = []
for line in open(sys.argv[1]):
    line = line.split("#")[0].strip()
    if line:
        ncpu, name, *args = line.split()
        jobs.append((int(ncpu), name, args))

free = sorted(os.sched_getaffinity(0))
running: dict[subprocess.Popen, tuple[str, list[int]]] = {}
env = dict(os.environ)
env.setdefault("GOOGLE_APPLICATION_CREDENTIALS", "$GOOGLE_APPLICATION_CREDENTIALS")


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


while jobs or running:
    for proc in [p for p in running if p.poll() is not None]:
        name, cpus = running.pop(proc)
        free = sorted(free + cpus)
        log(f"done  {name} rc={proc.returncode}")
    while jobs and jobs[0][0] <= len(free):
        ncpu, name, args = jobs.pop(0)
        cpus, free = free[:ncpu], free[ncpu:]
        cmd = ["taskset", "-c", ",".join(map(str, cpus)), ".venv/bin/swarm", "run", *args,
               "--name", name]
        proc = subprocess.Popen(cmd, stdout=open(f"runs/{name}.log", "w"),
                                stderr=subprocess.STDOUT, env=env)
        running[proc] = (name, cpus)
        log(f"start {name} on {len(cpus)} CPUs ({len(free)} free, {len(jobs)} queued)")
    time.sleep(10)
log("all done")
