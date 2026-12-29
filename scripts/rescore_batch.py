"""Re-score every final answer of a batch with a problem grader, under identical conditions.

Each repetition visits all finals in its own shuffled order, split into parts; every
(repetition, part) runs as one process pinned to its own pair of CPUs from this process's
affinity set (a container's CPUs need not start at 0). Results are merged into
runs/<TAG>.reeval.<GRADER>.json (rows {run, mean, sd, scores, valid}), and the batch fails
(exit 3) unless every final got exactly REPS scores.

usage: python3 scripts/rescore_batch.py JOBS_FILE TAG [--reps 3] [--parts 4] [--grader test]
"""

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("jobs_file")
ap.add_argument("tag")
ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--parts", type=int, default=4)
ap.add_argument("--grader", default="test")
opt = ap.parse_args()

names = [line.split()[1] for line in open(opt.jobs_file)
         if line.split("#")[0].strip()]
dirs = [f"runs/{n}" for n in names if any(Path("runs", n).glob("final_*"))]
missing = [n for n in names if f"runs/{n}" not in dirs]
print(f"{len(dirs)} finals to re-score; {len(missing)} runs without a final: {missing}", flush=True)
if not dirs:
    Path(f"runs/{opt.tag}.reeval.{opt.grader}.json").write_text("[]")
    sys.exit(0)

cpus = sorted(os.sched_getaffinity(0))
parts = max(1, min(opt.parts, len(cpus) // (2 * opt.reps), len(dirs)))
procs = []
k = 0
for rep in range(opt.reps):
    order = dirs[:]
    random.Random(rep).shuffle(order)
    for part in range(parts):
        chunk = order[part::parts]
        pair = cpus[2 * k: 2 * k + 2]
        k += 1
        out = f"runs/{opt.tag}.reeval.r{rep}p{part}.json"
        env = {**os.environ, "REEVAL_GRADER": opt.grader, "REEVAL_OUT": out}
        cmd = ["taskset", "-c", ",".join(map(str, pair)), ".venv/bin/python",
               "scripts/reeval_interleaved.py", "1", *chunk]
        log = open(out.replace(".json", ".txt"), "w")
        procs.append((subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env), out))
print(f"{len(procs)} re-score processes ({opt.reps} reps x {parts} parts), grader={opt.grader}",
      flush=True)
rcs = [p.wait() for p, _ in procs]
if any(rcs):
    sys.exit(f"re-score processes failed with exit codes {rcs}; see runs/{opt.tag}.reeval.r*.txt")

scores: dict[str, list[float]] = {}
valid: dict[str, list[bool]] = {}
for _, out in procs:
    for row in json.loads(Path(out).read_text()):
        scores.setdefault(row["run"], []).extend(row["scores"])
        valid.setdefault(row["run"], []).extend(row.get("valid", [True] * len(row["scores"])))
rows = [{"run": r, "mean": statistics.mean(s), "sd": statistics.stdev(s) if len(s) > 1 else 0.0,
         "scores": s, "valid": valid[r]} for r, s in sorted(scores.items())]
Path(f"runs/{opt.tag}.reeval.{opt.grader}.json").write_text(json.dumps(rows, indent=1))
incomplete = [Path(d).name for d in dirs
              if len(scores.get(Path(d).name, [])) != opt.reps]
n_invalid = sum(not all(v) for v in valid.values())
print(f"merged {len(rows)} runs; {n_invalid} with an invalid score; max sd "
      f"{max((r['sd'] for r in rows), default=0):.3g}", flush=True)
if incomplete:
    sys.exit(f"{len(incomplete)} finals lack {opt.reps} scores (problem without a "
             f"{opt.grader} grader?): {incomplete}")
