"""Run swarm jobs on a many-core node, each pinned to its own CPUs, starting jobs as CPUs free up.

Jobs start in file order (put the longest first). Each gets `ncpu` CPUs from this process's
affinity set via taskset, so concurrent runs cannot slow each other's programs. CPUs pinned by
`swarm run` processes that were already running when the queue started are left alone until those
processes exit.

Jobs file, one per line:  NCPU NAME swarm-run-arguments...   (blank lines and # comments skipped)
Each runs as `.venv/bin/swarm run ARGS --name NAME > runs/NAME.log`.

usage: python3 scripts/run_queue.py JOBS_FILE [--heartbeat PATH] [--max-runs N] [--retries N]
                                              [--max-failures N] [--spend-slack F]

  --heartbeat PATH   rewrite PATH every ~10 s: UTC time, done/total, running, queued, failed, spent
  --max-runs N       at most N jobs at once (default: no limit beyond CPUs)
  --retries N        rerun a job that exits non-zero up to N times with the same name (default 0);
                     the failed attempt's directory and log move to runs/failed/
  --max-failures N   abort if more than N jobs fail after their retries (default: never)
  --spend-slack F    abort if the spend of finished jobs exceeds F x their budgets (default 1.1)

On abort, running jobs get SIGTERM and the exit status is 2. Exit status is 0 only if every job
finished with status 0.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("jobs_file")
ap.add_argument("--heartbeat")
ap.add_argument("--max-runs", type=int, default=10**9)
ap.add_argument("--retries", type=int, default=0)
ap.add_argument("--max-failures", type=int, default=10**9)
ap.add_argument("--spend-slack", type=float, default=1.1)
opt = ap.parse_args()

jobs = []
for line in open(opt.jobs_file):
    line = line.split("#")[0].strip()
    if line:
        ncpu, name, *args = line.split()
        jobs.append((int(ncpu), name, args))
total = len(jobs)
names = [j[1] for j in jobs]
if len(set(names)) != len(names):
    sys.exit("duplicate job names in " + opt.jobs_file)


def budget_of(args: list[str]) -> float:
    return float(args[args.index("--budget") + 1]) if "--budget" in args else 0.0


def alive(pid: int) -> bool:
    try:
        return "\nState:\tZ" not in open(f"/proc/{pid}/status").read()
    except OSError:
        return False


def foreign_runs() -> dict[int, set[int]]:
    """CPU sets of `swarm run` processes not started by this queue."""
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            argv = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
            if b"run" in argv and any(a.endswith(b"bin/swarm") for a in argv):
                out[int(pid)] = os.sched_getaffinity(int(pid))
        except OSError:
            pass
    return out


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


foreign = foreign_runs()
busy = set().union(*foreign.values()) if foreign else set()
free = sorted(set(os.sched_getaffinity(0)) - busy)
running: dict[subprocess.Popen, tuple[int, str, list[str], list[int]]] = {}
attempts: dict[str, int] = {}
done_ok, failed = [], []
spent = budgeted = 0.0
env = dict(os.environ)
aborting = None


def heartbeat() -> None:
    if opt.heartbeat:
        tmp = opt.heartbeat + ".tmp"
        Path(tmp).write_text(
            f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} done {len(done_ok)}/{total} "
            f"running {len(running)} queued {len(jobs)} failed {len(failed)} spent {spent:.2f}\n")
        os.replace(tmp, opt.heartbeat)


def stop_all(sig=signal.SIGTERM) -> None:
    for proc in running:
        if proc.poll() is None:
            proc.send_signal(sig)


def on_signal(signum, frame):  # the pipeline was asked to stop: stop our runs too
    stop_all()
    sys.exit(128 + signum)


signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGHUP, on_signal)

if foreign:
    print(f"waiting on {len(foreign)} earlier runs holding {len(busy)} CPUs", flush=True)
last_beat = 0.0
while jobs or running:
    for pid in [p for p in foreign if not alive(p)]:
        cpus = foreign.pop(pid)
        mine = set().union(*foreign.values()) if foreign else set()
        free = sorted(set(free) | (cpus - mine))
        log(f"earlier run {pid} ended, {len(free)} free")
    for proc in [p for p in running if p.poll() is not None]:
        ncpu, name, args, cpus = running.pop(proc)
        free = sorted(free + cpus)
        rc = proc.returncode
        summary = Path("runs") / name / "summary.json"
        if rc == 0 and summary.exists():
            s = json.loads(summary.read_text())["budget"]["spent"]
            spent += s
            budgeted += budget_of(args)
            done_ok.append(name)
            log(f"done  {name} rc=0 spent {s:.3f}")
            if budgeted and spent > opt.spend_slack * budgeted:
                aborting = f"spend {spent:.2f} exceeds {opt.spend_slack} x budgets {budgeted:.2f}"
        else:
            attempts[name] = attempts.get(name, 0) + 1
            log(f"done  {name} rc={rc} (attempt {attempts[name]})")
            Path("runs/failed").mkdir(parents=True, exist_ok=True)
            for src in (Path("runs") / name, Path("runs") / f"{name}.log"):
                if src.exists():
                    shutil.move(str(src), f"runs/failed/{src.name}.{attempts[name]}")
            if attempts[name] <= opt.retries and not aborting:
                jobs.insert(0, (ncpu, name, args))
                log(f"retry {name}")
            else:
                failed.append(name)
                if len(failed) > opt.max_failures:
                    aborting = f"{len(failed)} jobs failed: {', '.join(failed)}"
    if aborting:
        log(f"ABORT: {aborting}")
        stop_all()
        deadline = time.time() + 60
        while any(p.poll() is None for p in running) and time.time() < deadline:
            time.sleep(1)
        stop_all(signal.SIGKILL)
        heartbeat()
        sys.exit(2)
    while jobs and jobs[0][0] <= len(free) and len(running) < opt.max_runs:
        ncpu, name, args = jobs.pop(0)
        cpus, free = free[:ncpu], free[ncpu:]
        cmd = ["taskset", "-c", ",".join(map(str, cpus)), ".venv/bin/swarm", "run", *args,
               "--name", name]
        proc = subprocess.Popen(cmd, stdout=open(f"runs/{name}.log", "w"),
                                stderr=subprocess.STDOUT, env=env)
        running[proc] = (ncpu, name, args, cpus)
        log(f"start {name} on {len(cpus)} CPUs ({len(free)} free, {len(jobs)} queued)")
    if time.time() - last_beat >= 10:
        heartbeat()
        last_beat = time.time()
    time.sleep(2)
heartbeat()
log(f"all done: {len(done_ok)} ok, {len(failed)} failed, spent {spent:.2f}")
sys.exit(1 if failed else 0)
