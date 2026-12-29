"""Study 2 headroom screen (STUDY2.md), with Claude Sonnet 5.5. Rules fixed before any screen data.

Stage 1 (runs s2a-<problem>-bon-s1, best-of-n): each build is an independent first attempt (its
  best valid candidate). Passes if the median first-attempt gap closure g <= 0.70 (valid attempts)
  and at least 50% of first attempts are valid.
Stage 2 (runs s2b-<problem>-{team,single}-s1 at the study budget; for srbench the pilot runs
  s2p-srbench-{team,single}-s1 count when the pilot kept B = $5): passes if
  - the mean of the two finals' visible g >= median first-attempt g + 0.10, and
  - re-scored finals vary by at most 1% of the gap: max over runs of (sd over the 3 hidden-test
    re-scorings) / |BEST - seed test| <= 0.01.
Selection: at most one problem per family (largest climb), at most 6 problems (largest climbs).

usage: python scripts/analyze_screen2.py RUNS_ROOT STAGE2_REEVAL.json [PILOT_REEVAL.json]
"""

import asyncio
import json
import statistics
import sys
from pathlib import Path

from swarm.problem import get_problem
from swarm.problems.kit import gap_closure

FIRST_MAX, VALID_MIN, CLIMB_MIN, REPEAT_MAX, MAX_PROBLEMS = 0.70, 0.50, 0.10, 0.01, 6
FAMILY = {
    "srbench": "equation discovery", "compress_text": "compression",
    "graph_coloring": "graph search", "job_shop": "scheduling",
    "vm_sort": "exact-cost performance", "fmnist_numpy": "learning",
    "lander": "continuous control", "merge_puzzle": "discrete planning", "msa": "bioinformatics",
}


def first_attempts(run: Path) -> list[float | None]:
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
    reeval = {}
    for f in sys.argv[2:]:
        reeval.update({r["run"]: r for r in json.loads(Path(f).read_text())})
    rows = []
    for bon in sorted(root.glob("s2a-*-bon-s1")):
        name = bon.name[len("s2a-"):-len("-bon-s1")]
        cfg = json.loads((bon / "config.json").read_text())
        prob = get_problem(cfg["problem"])
        scale = getattr(prob, "scale", "linear")
        seed_v = json.loads((bon / "summary.json").read_text())["seed_score"]
        t = asyncio.run(prob.test(prob.seed))
        seed_t = t.score if t is not None and t.valid else None
        g = lambda x: gap_closure(x, seed_v, prob.best, scale)  # noqa: E731
        fa = first_attempts(bon)
        valid = [x for x in fa if x is not None]
        vfrac = len(valid) / len(fa) if fa else 0.0
        g1 = g(statistics.median(valid)) if valid else float("nan")
        reasons = []
        if not (g1 <= FIRST_MAX):
            reasons.append(f"first attempt g {g1:.2f} > {FIRST_MAX}")
        if vfrac < VALID_MIN:
            reasons.append(f"only {vfrac:.0%} of first attempts valid")
        stage2 = [root / f"s2b-{name}-{a}-s1" for a in ("team", "single")]
        if name == "srbench" and not all((d / "summary.json").exists() for d in stage2):
            stage2 = [root / f"s2p-{name}-{a}-s1" for a in ("team", "single")]
        fin, rep, have2 = [], [], all((d / "summary.json").exists() for d in stage2)
        if have2:
            for d in stage2:
                s = json.loads((d / "summary.json").read_text())
                fin.append(g(s["final"]["score"]) if s["final"] else 0.0)
                r = reeval.get(d.name)
                if r is not None and seed_t is not None and prob.best != seed_t:
                    rep.append(r["sd"] / abs(prob.best - seed_t))
            gf = statistics.mean(fin)
            climb = gf - g1
            if not (climb >= CLIMB_MIN):
                reasons.append(f"climb {climb:+.2f} < {CLIMB_MIN}")
            if not rep or max(rep) > REPEAT_MAX:
                reasons.append(f"re-score variation {max(rep, default=float('nan')):.3f} > {REPEAT_MAX}")
        else:
            gf = climb = float("nan")
            if not reasons:
                reasons.append("stage 2 not run")
        rows.append((name, FAMILY.get(name, name), g1, vfrac, len(fa), fin, gf, climb, rep, reasons))

    print(f"{'problem':16} {'family':24} {'1st g':>6} {'valid':>9} {'finals g (team, single)':>24} "
          f"{'climb':>6} {'rescore':>7}  verdict")
    for name, fam, g1, vfrac, n, fin, gf, climb, rep, reasons in rows:
        fs = ", ".join(f"{x:.2f}" for x in fin) or "-"
        rp = f"{max(rep):.3f}" if rep else "-"
        print(f"{name:16} {fam:24} {g1:6.2f} {vfrac:5.0%} n{n:<2} {fs:>24} {climb:+6.2f} {rp:>7}  "
              + ("passes" if not reasons else "fails: " + "; ".join(reasons)))
    passing = sorted((r for r in rows if not r[-1]), key=lambda r: -r[7])
    chosen, fams = [], set()
    for r in passing:
        if r[1] not in fams and len(chosen) < MAX_PROBLEMS:
            chosen.append(r[0])
            fams.add(r[1])
    print(f"\nQUALIFYING ({len(chosen)}): {', '.join(chosen) or 'none'}")
    if len(chosen) < 5:
        print("Fewer than 5 problems qualify: per STUDY2.md, stop and report; no study runs.")


if __name__ == "__main__":
    main()
