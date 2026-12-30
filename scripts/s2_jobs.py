"""Write a run_queue jobs file for Study 2 (docs/study2.md): pilot, screen stages or the study.

Run names are <PREFIX>-<problem>-<arm>-s<seed>. Arms:
  team    flat layout, 4 agents   (4 CPUs)
  single  one agent               (2 CPUs)
  bon     best-of-n, 4 agents     (4 CPUs; independent first attempts for the screen)
Order: for each seed, for each problem, the arms in the order given (put single first: longest).

usage: python3 scripts/s2_jobs.py --prefix s2 --problems benchmarks/a.py,benchmarks/b.py
           --arms single,team --seeds 200-207 --budget 3 [--model claude-sonnet-5-5] [--mock]
           [--effort build=low] [--max-wall 21600]
"""

import argparse
from pathlib import Path

ARMS = {
    "team": (4, "--layout flat --agents 4"),
    "single": (2, "--layout single"),
    "bon": (4, "--layout best-of-n --agents 4"),
}

ap = argparse.ArgumentParser()
ap.add_argument("--prefix", required=True)
ap.add_argument("--problems", required=True)
ap.add_argument("--arms", required=True)
ap.add_argument("--seeds", required=True, help="e.g. 200-207 or 1,2,3")
ap.add_argument("--budget", type=float, required=True)
ap.add_argument("--model", default="claude-sonnet-5-5")
ap.add_argument("--mock", action="store_true")
ap.add_argument("--effort", default="build=low",
                help="comma-separated stage=level for every arm (docs/study2.md: build=low)")
ap.add_argument("--max-wall", type=int, default=21600, help="safety stop per run, seconds")
opt = ap.parse_args()

if "-" in opt.seeds:
    lo, hi = map(int, opt.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
else:
    seeds = [int(s) for s in opt.seeds.split(",")]
problems = opt.problems.split(",")
arms = opt.arms.split(",")
for a in arms:
    if a not in ARMS:
        raise SystemExit(f"unknown arm {a}")
for p in problems:
    if not Path(p).exists():
        raise SystemExit(f"no such problem file {p}")
for s in seeds:
    for p in problems:
        for a in arms:
            ncpu, flags = ARMS[a]
            name = f"{opt.prefix}-{Path(p).stem}-{a}-s{s}"
            extra = "".join(f" --effort {e}" for e in opt.effort.split(",") if e)
            extra += " --mock" if opt.mock else ""
            print(f"{ncpu} {name} --problem {p} --model {opt.model} --budget {opt.budget:g} "
                  f"{flags} --seed {s} --max-wall {opt.max_wall}{extra}")
