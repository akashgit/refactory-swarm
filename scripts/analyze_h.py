"""Iteration-3 analysis: flat vs single per problem (Haiku runs h-main-<problem>-<arm>-s<seed>).

Primary metric: re-evaluated final score (mean over the interleaved repetitions). Tests are exact
one-sided permutation tests on run means, direction fixed in advance (flat > single); a pooled
test permutes labels within each problem (stratified, Monte Carlo) on per-problem standardised
differences. Also: matched-spend best-so-far from each run's in-run trajectory, and wall clock.

usage: python3 scripts/analyze_h.py runs/h-main.reeval.json [runs_root]
"""

import itertools
import json
import random
import re
import statistics
import sys
from pathlib import Path

ARMS = ["single", "flat", "bon"]


def perm_p(a: list[float], b: list[float]) -> float:
    """Exact P(mean(A) - mean(B) >= observed) over all splits of the pooled runs."""
    pooled, k = a + b, len(a)
    obs = statistics.mean(a) - statistics.mean(b)
    hits = total = 0
    for idx in itertools.combinations(range(len(pooled)), k):
        s = set(idx)
        x = [pooled[i] for i in s]
        y = [pooled[i] for i in range(len(pooled)) if i not in s]
        total += 1
        hits += statistics.mean(x) - statistics.mean(y) >= obs - 1e-12
    return hits / total


def best_at(traj: list, spend: float) -> float:
    best = float("nan")
    for spent, score, _ in traj:
        if spent <= spend + 1e-9:
            best = score
    return best


def main() -> None:
    rows = json.loads(Path(sys.argv[1]).read_text())
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("runs")
    data: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        m = re.match(r"h-main-(.+)-(single|flat|bon)-s(\d+)$", r["run"])
        if not m:
            continue
        s = json.loads((root / r["run"] / "summary.json").read_text())
        data.setdefault(m.group(1), {}).setdefault(m.group(2), []).append(
            {"run": r["run"], "score": r["mean"], "local": s["best_local"], "wall": s["wall_s"],
             "cap": s["budget"]["usd_cap"], "spent": s["budget"]["spent"],
             "cands": s["budget"]["candidates"], "traj": s["trajectory"]})

    pooled_terms = []
    for prob in sorted(data):
        print(f"\n=== {prob} ===")
        print(f"{'arm':7} {'n':>2} {'mean':>8} {'sd':>7} {'local':>8} {'cands':>5} {'$':>5} "
              f"{'wall h':>6}  re-evaluated finals")
        for arm in ARMS:
            g = data[prob].get(arm)
            if not g:
                continue
            xs = [x["score"] for x in g]
            print(f"{arm:7} {len(g):2d} {statistics.mean(xs):8.4f} "
                  f"{statistics.stdev(xs) if len(xs) > 1 else 0:7.4f} "
                  f"{statistics.mean(x['local'] for x in g):8.4f} "
                  f"{statistics.mean(x['cands'] for x in g):5.0f} "
                  f"{statistics.mean(x['spent'] for x in g):5.2f} "
                  f"{statistics.mean(x['wall'] for x in g) / 3600:6.2f}  "
                  + ", ".join(f"{v:.4f}" for v in sorted(xs, reverse=True)))
        f, s = data[prob].get("flat", []), data[prob].get("single", [])
        if len(f) >= 2 and len(s) >= 2:
            F, S = [x["score"] for x in f], [x["score"] for x in s]
            diff = statistics.mean(F) - statistics.mean(S)
            wins = sum((a > b) + 0.5 * (a == b) for a in F for b in S) / (len(F) * len(S))
            print(f"flat - single = {diff:+.4f}; P(flat > single) one-sided p = {perm_p(F, S):.3f}; "
                  f"reverse p = {perm_p(S, F):.3f}; P(a flat run beats a single run) = {wins:.2f}")
            sd = statistics.pstdev(F + S) or 1.0
            pooled_terms.append((F, S, sd))
            cap = f[0]["cap"]
            print("matched spend (in-run best, mean over runs):  "
                  + "  ".join(f"${cap * q:.2f}: flat {statistics.mean(best_at(x['traj'], cap * q) for x in f):.4f}"
                              f" single {statistics.mean(best_at(x['traj'], cap * q) for x in s):.4f}"
                              for q in (0.125, 0.25, 0.5, 1.0)))

    if len(pooled_terms) > 1:
        def stat(terms):
            return statistics.mean((statistics.mean(F) - statistics.mean(S)) / sd for F, S, sd in terms)
        obs = stat(pooled_terms)
        rng, hits, n = random.Random(0), 0, 20000
        for _ in range(n):
            perm = []
            for F, S, sd in pooled_terms:
                xs = F + S
                rng.shuffle(xs)
                perm.append((xs[:len(F)], xs[len(F):], sd))
            hits += stat(perm) >= obs - 1e-12
        print(f"\npooled over {len(pooled_terms)} problems: mean standardised flat - single = "
              f"{obs:+.3f}, stratified permutation one-sided p = {hits / n:.4f}")


if __name__ == "__main__":
    main()
