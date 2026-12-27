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
PAIRS = [("flat", "single"), ("flat", "bon"), ("single", "bon")]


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

    pooled_terms: dict[tuple[str, str], list] = {}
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
        for a, b in PAIRS:
            ga, gb = data[prob].get(a, []), data[prob].get(b, [])
            if len(ga) < 2 or len(gb) < 2:
                continue
            A, B = [x["score"] for x in ga], [x["score"] for x in gb]
            diff = statistics.mean(A) - statistics.mean(B)
            wins = sum((x > y) + 0.5 * (x == y) for x in A for y in B) / (len(A) * len(B))
            print(f"{a} - {b} = {diff:+.4f}; one-sided p ({a} > {b}) = {perm_p(A, B):.3f}, "
                  f"reverse p = {perm_p(B, A):.3f}; P(a {a} run beats a {b} run) = {wins:.2f}")
            pooled_terms.setdefault((a, b), []).append((A, B, statistics.pstdev(A + B) or 1.0))
        cap = next(iter(data[prob].values()))[0]["cap"]
        print("matched spend (in-run best, mean over runs):")
        for q in (0.125, 0.25, 0.5, 1.0):
            print(f"  ${cap * q:.2f}: " + "  ".join(
                f"{arm} {statistics.mean(best_at(x['traj'], cap * q) for x in data[prob][arm]):.4f}"
                for arm in ARMS if data[prob].get(arm)))

    def stat(terms):
        return statistics.mean((statistics.mean(A) - statistics.mean(B)) / sd for A, B, sd in terms)

    for (a, b), terms in pooled_terms.items():
        if len(terms) < 2:
            continue
        obs = stat(terms)
        rng, hits, n = random.Random(0), 0, 20000
        for _ in range(n):
            perm = []
            for A, B, sd in terms:
                xs = A + B
                rng.shuffle(xs)
                perm.append((xs[:len(A)], xs[len(A):], sd))
            hits += stat(perm) >= obs - 1e-12
        print(f"\npooled over {len(terms)} problems: mean standardised {a} - {b} = {obs:+.3f}, "
              f"stratified permutation one-sided p ({a} > {b}) = {hits / n:.4f}")

if __name__ == "__main__":
    main()
