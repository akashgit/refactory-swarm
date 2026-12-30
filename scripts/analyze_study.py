"""The pre-registered analysis in docs/study1.md.

Runs are named st-<problem>-<arm>-s<seed>. Outcome: the final answer's hidden test score, from a
re-scoring file when given (REEVAL_GRADER=test output, rows {run, mean}) and otherwise from the run's
summary, as gap closure g = (test - seed test) / (BEST - seed test). For each contrast arm vs flat:
per-problem d_p = (mean g arm - mean g flat) / s_p, with s_p the pooled within-arm sd over all arms
on that problem. D = mean over problems of d_p, stratified permutation test (labels shuffled within
problem, two-sided), 95% bootstrap interval, Holm correction across contrasts.

usage: python scripts/analyze_study.py RUNS_ROOT [REEVAL_TEST.json ...]
"""

from __future__ import annotations

import asyncio
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from swarm.problem import get_problem
from swarm.problems.kit import gap_closure

REF = "flat"
CONTRASTS = ("single", "islands", "flat-think", "flat-adaptive")
N_PERM, N_BOOT = 20_000, 5_000
CUTS = (0.1, 0.2, 0.4, 0.8)


def load(root: Path, reeval_files: list[str]):
    reeval = {}
    for f in reeval_files:
        for row in json.loads(Path(f).read_text()):
            reeval[row["run"]] = row["mean"]
    runs = defaultdict(lambda: defaultdict(list))  # problem -> arm -> [run record]
    problems = {}
    for d in sorted(root.glob("st-*")):
        m = re.match(r"st-(.+)-(flat|single|islands|flat-think|flat-adaptive)-s(\d+)$", d.name)
        if not m or not (d / "summary.json").exists():
            continue
        prob_name, arm = m.group(1), m.group(2)
        s = json.loads((d / "summary.json").read_text())
        if prob_name not in problems:
            cfg = json.loads((d / "config.json").read_text())
            problems[prob_name] = get_problem(cfg["problem"])
        test = reeval.get(d.name)
        if test is None and s["final"]:
            test = s["final"].get("test")
        assess = None
        for line in (d / "events.jsonl").open():
            if '"ev": "assess"' in line:
                assess = json.loads(line).get("ratings")
                break
        stages = defaultdict(int)
        for isl in s["islands"]:
            for k, v in isl.get("stages", {}).get("started", {}).items():
                stages[k] += v
        runs[prob_name][arm].append({"run": d.name, "test": test, "summary": s, "assess": assess,
                                     "stages": dict(stages)})
    return runs, problems


def seed_test(prob, reps: int = 3) -> float:
    scores = []
    for _ in range(reps):
        r = asyncio.run(prob.test(prob.seed))
        scores.append(r.score if r is not None and r.valid else 0.0)
    return statistics.mean(scores)


def holm(ps: dict[str, float]) -> dict[str, float]:
    order = sorted(ps, key=ps.get)
    adj, running = {}, 0.0
    for i, k in enumerate(order):
        running = max(running, min(1.0, (len(order) - i) * ps[k]))
        adj[k] = running
    return adj


def pooled_sd(groups: list[np.ndarray]) -> float:
    num = sum(((g - g.mean()) ** 2).sum() for g in groups if len(g) > 1)
    den = sum(len(g) - 1 for g in groups if len(g) > 1)
    return float(np.sqrt(num / den)) if den > 0 and num > 0 else float("nan")


def main() -> None:
    root, reeval_files = Path(sys.argv[1]), sys.argv[2:]
    runs, problems = load(root, reeval_files)
    rng = np.random.default_rng(0)
    G: dict[str, dict[str, np.ndarray]] = {}
    print("## Gap closure g on the hidden test split (mean ± sd, n)\n")
    arms_all = (REF,) + CONTRASTS
    print(f"{'problem':22} {'BEST':>6} {'seed t':>7} " + " ".join(f"{a:>18}" for a in arms_all))
    for p, by_arm in sorted(runs.items()):
        prob = problems[p]
        best = prob.best
        st = seed_test(prob)
        G[p] = {}
        cells = []
        for a in arms_all:
            xs = [(r["test"] if r["test"] is not None else st) for r in by_arm.get(a, [])]
            g = np.array([gap_closure(x, st, best, getattr(prob, "scale", "linear")) for x in xs])
            G[p][a] = g
            cells.append(f"{g.mean():.3f}±{g.std(ddof=1) if len(g) > 1 else 0:.3f} n{len(g)}"
                         if len(g) else "-")
        print(f"{p:22} {best:6.3g} {st:7.4f} " + " ".join(f"{c:>18}" for c in cells))

    print("\n## Contrasts against flat (pre-registered)\n")
    raw_p, rows = {}, {}
    for arm in CONTRASTS:
        probs = [p for p in G if len(G[p].get(arm, [])) > 1 and len(G[p].get(REF, [])) > 1]
        if not probs:
            continue
        s = {p: pooled_sd([g for g in G[p].values() if len(g)]) for p in probs}
        d = {p: (G[p][arm].mean() - G[p][REF].mean()) / s[p] for p in probs}
        D = float(np.mean(list(d.values())))
        # stratified permutation: shuffle arm/flat labels within each problem
        hits = 0
        packs = [(np.concatenate([G[p][arm], G[p][REF]]), len(G[p][arm]), s[p]) for p in probs]
        for _ in range(N_PERM):
            tot = 0.0
            for pooled, k, sp in packs:
                perm = rng.permutation(pooled)
                tot += (perm[:k].mean() - perm[k:].mean()) / sp
            hits += abs(tot / len(packs)) >= abs(D) - 1e-12
        pval = (hits + 1) / (N_PERM + 1)
        # bootstrap: resample runs within each (problem, arm)
        boots = []
        for _ in range(N_BOOT):
            ds = []
            for p in probs:
                res = {a: rng.choice(g, len(g)) for a, g in G[p].items() if len(g)}
                sp = pooled_sd(list(res.values()))
                ds.append((res[arm].mean() - res[REF].mean()) / sp if sp == sp and sp > 0 else 0.0)
            boots.append(np.mean(ds))
        lo, hi = np.percentile(boots, [2.5, 97.5])
        raw_p[arm] = pval
        rows[arm] = (D, lo, hi, d, probs)
    adj = holm(raw_p)
    for arm, (D, lo, hi, d, probs) in rows.items():
        k = len(probs)
        n = min(len(G[p][arm]) for p in probs)
        mde = 2.8 * np.sqrt(2 / (n * k))
        verdict = ("ESTABLISHED" if adj[arm] < 0.05 and (lo > 0 or hi < 0)
                   else f"not detected (could detect |D| >= {mde:.2f})")
        print(f"{arm:14} vs flat: D = {D:+.3f} sd  95% CI [{lo:+.3f}, {hi:+.3f}]  "
              f"p = {raw_p[arm]:.4f}  Holm p = {adj[arm]:.4f}  K={k}  ->  {verdict}")
        print("    per problem d_p: " + ", ".join(f"{p} {d[p]:+.2f}" for p in probs))
        print("    per problem raw diff in g: "
              + ", ".join(f"{p} {G[p][arm].mean() - G[p][REF].mean():+.3f}" for p in probs))

    print("\n## Secondary (descriptive)\n")
    for p, by_arm in sorted(runs.items()):
        print(f"### {p}")
        for a in arms_all:
            rs = by_arm.get(a, [])
            if not rs:
                continue
            traj = []
            for cut in CUTS:
                vals = []
                for r in rs:
                    best_at = None
                    for spent, best, _ in r["summary"]["trajectory"]:
                        if spent <= cut + 1e-9:
                            best_at = best
                    if best_at is not None:
                        vals.append(best_at)
                traj.append(f"${cut:g}:{statistics.mean(vals):.4f}" if vals else f"${cut:g}:-")
            lin = statistics.mean(r["summary"]["effective_lineages_top10"] for r in rs)
            wall = statistics.mean(r["summary"]["wall_s"] for r in rs) / 3600
            tot = defaultdict(int)
            for r in rs:
                for k, v in r["stages"].items():
                    tot[k] += v
            n_t = sum(tot.values()) or 1
            mix = "/".join(f"{100 * tot.get(k, 0) / n_t:.0f}" for k in ("research", "strategize", "build", "review"))
            print(f"  {a:14} best-so-far (visible) {' '.join(traj)}  lineages {lin:.1f}  "
                  f"wall {wall:.2f} h  stage mix r/s/b/v {mix}")
        ratings = [r["assess"] for r in by_arm.get("flat-adaptive", []) if r["assess"]]
        if ratings:
            keys = ("research", "strategize", "build", "review")
            print("  adaptive ratings (mean): " + "  ".join(
                f"{k} {statistics.mean(x[k] for x in ratings):.1f}" for k in keys))


if __name__ == "__main__":
    main()
