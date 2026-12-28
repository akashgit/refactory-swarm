"""Headroom screen: which candidate problems can separate configurations?

Reads runs named scr-<problem>-<flat|bon>-s<seed> (scripts/screen.sh). For each problem, scores
are put on a common scale, gap closure g = (score - seed) / (BEST - seed): 0 = the seed program,
1 = the reference (best known / expert / ground truth).

  first attempts: each independent build in the best-of-n run (its best valid candidate)
  finals:         the two flat runs' final answers (visible score, and hidden test if any)
  climb:          mean flat final g minus median first-attempt g
  spread:         |g(flat s0) - g(flat s1)|

A problem qualifies if the median first attempt closes at most 70% of the gap and flat runs climb
at least 0.10 beyond it.

usage: python scripts/analyze_screen.py RUNS_ROOT
"""

import asyncio
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from swarm.problem import get_problem
from swarm.problems.kit import gap_closure

FIRST_MAX, CLIMB_MIN = 0.70, 0.10


def builds(run: Path) -> list[float | None]:
    """Best valid score of each build task, in start order (None if it produced nothing valid)."""
    order, best = [], {}
    for line in (run / "events.jsonl").open():
        e = json.loads(line)
        if e["ev"] == "task_start" and e.get("kind") == "build":
            order.append(e["task"])
            best.setdefault(e["task"], None)
        elif e["ev"] == "candidate" and e.get("valid") and e.get("task") in best:
            b = best[e["task"]]
            best[e["task"]] = e["score"] if b is None else max(b, e["score"])
    return [best[t] for t in order]


def main() -> None:
    root = Path(sys.argv[1])
    runs = defaultdict(dict)
    for d in sorted(root.glob("scr-*")):
        m = re.match(r"scr-(.+)-(flat|bon)-s(\d+)$", d.name)
        if m and (d / "summary.json").exists():
            runs[m.group(1)][(m.group(2), int(m.group(3)))] = d
    print(f"{'problem':22} {'BEST':>7} {'seed':>7} {'1st med':>7} {'1st max':>7} {'valid':>5} "
          f"{'final s0/s1 (visible)':>22} {'test s0/s1':>15} {'g 1st':>6} {'g fin':>6} {'g test':>6} "
          f"{'climb':>6} {'sprd':>5} {'$':>5} {'wall h':>6}  verdict")
    for name, rs in sorted(runs.items()):
        any_run = next(iter(rs.values()))
        cfg = json.loads((any_run / "config.json").read_text())
        prob = get_problem(cfg["problem"])
        best = getattr(prob, "best", None)
        summ = {k: json.loads((d / "summary.json").read_text()) for k, d in rs.items()}
        seed_v = next(iter(summ.values()))["seed_score"]
        t = asyncio.run(prob.test(prob.seed))
        seed_t = t.score if t is not None and t.valid else None
        if best is None or best == seed_v:
            print(f"{name:22} no usable BEST; skipped")
            continue
        scale = getattr(prob, "scale", "linear")
        g = lambda x, s=seed_v: gap_closure(x, s, best, scale)
        first = builds(rs[("bon", 0)]) if ("bon", 0) in rs else []
        valid_first = [x for x in first if x is not None]
        flats = [summ[k] for k in sorted(summ) if k[0] == "flat"]
        fin_v = [s["final"]["score"] for s in flats if s["final"]]
        fin_t = [s["final"]["test"] for s in flats if s["final"] and s["final"].get("test") is not None]
        med = statistics.median(valid_first) if valid_first else seed_v
        g1 = g(med)
        gf = statistics.mean(map(g, fin_v)) if fin_v else float("nan")
        gt = (statistics.mean(g(x, seed_t) for x in fin_t)
              if fin_t and seed_t is not None and best != seed_t else float("nan"))
        climb = gf - g1
        spread = abs(g(fin_v[0]) - g(fin_v[1])) if len(fin_v) == 2 else float("nan")
        cost = sum(s["budget"]["spent"] for s in summ.values())
        wall = statistics.mean(s["wall_s"] for s in flats) / 3600 if flats else 0
        reasons = []
        if g1 > FIRST_MAX:
            reasons.append(f"first attempt closes {g1:.0%} of the gap")
        if not climb >= CLIMB_MIN:
            reasons.append(f"climb {climb:+.2f}")
        verdict = "QUALIFIES" if not reasons else "fails: " + "; ".join(reasons)
        fv = "/".join(f"{x:.4f}" for x in fin_v)
        ft = "/".join(f"{x:.4f}" for x in fin_t) or "-"
        print(f"{name:22} {best:7.4g} {seed_v:7.4f} {med:7.4f} {max(valid_first, default=0):7.4f} "
              f"{len(valid_first):2d}/{len(first):<2d} {fv:>22} {ft:>15} {g1:6.2f} {gf:6.2f} {gt:6.2f} "
              f"{climb:+6.2f} {spread:5.2f} {cost:5.2f} {wall:6.2f}  {verdict}")


if __name__ == "__main__":
    main()
