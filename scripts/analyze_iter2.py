"""Iteration-2 C2 analysis: group re-evaluated finals by (code, arm), test arm differences, and
report wall clock.

Run names: i2-c2-, i2b-c2- and i3-c2-<arm>-s<seed> are branch `next` on remote CPU cluster (flatcum =
flat with the cumulative night-1 mode bandit);
e<k>-c2-<arm> are night 1 (old code, Mac), re-evaluated on the same machine as the rest.
Tests are exact one-sided permutation tests on run means (every relabelling enumerated).

usage: python3 scripts/analyze_iter2.py runs/i2-c2-all.reeval.json [runs_root]
"""

import itertools
import json
import re
import statistics
import sys
from pathlib import Path


def label(run: str) -> tuple[str, str]:
    m = re.match(r"i(?:2b?|3)-c2-([a-z]+)-s\d+$", run)
    if m:
        return "next", m.group(1)
    m = re.match(r"e\d+-c2-([a-z]+)$", run)
    if m:
        return "night1", m.group(1)
    return "other", run


def perm_p(a: list[float], b: list[float]) -> float:
    """P(mean(A) - mean(B) >= observed) over all splits of the pooled runs."""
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


def main() -> None:
    rows = json.loads(Path(sys.argv[1]).read_text())
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("runs")
    groups: dict[tuple[str, str], list[tuple[str, float, float | None]]] = {}
    for r in rows:
        code, arm = label(r["run"])
        wall = None
        for d in (root / r["run"], root / "night1" / r["run"]):
            if (d / "summary.json").exists():
                wall = json.loads((d / "summary.json").read_text()).get("wall_s")
                break
        groups.setdefault((code, arm), []).append((r["run"], r["mean"], wall))

    print(f"{'code':7} {'arm':8} {'n':>2} {'mean':>8} {'sd':>7} {'wall h':>6}  runs")
    order = ["single", "islands", "nomig", "swarm", "flat", "flatcum", "bon"]
    for code in ("next", "night1"):
        for arm in order:
            g = groups.get((code, arm))
            if not g:
                continue
            xs = [m for _, m, _ in g]
            walls = [w for _, _, w in g if w]
            print(f"{code:7} {arm:8} {len(xs):>2} {statistics.mean(xs):8.4f} "
                  f"{statistics.stdev(xs) if len(xs) > 1 else 0:7.4f} "
                  f"{statistics.mean(walls) / 3600 if walls else float('nan'):6.2f}  "
                  + ", ".join(f"{m:.4f}" for m in sorted(xs, reverse=True)))

    def xs(code: str, arm: str) -> list[float]:
        return [m for _, m, _ in groups.get((code, arm), [])]

    print("\nexact one-sided permutation tests on run means (A > B):")
    pairs = [(("next", a), ("next", b)) for a, b in itertools.permutations(order, 2)]
    pairs += [(("next", a), ("night1", a)) for a in order]
    for (ca, a), (cb, b) in pairs:
        A, B = xs(ca, a), xs(cb, b)
        if len(A) < 2 or len(B) < 2 or statistics.mean(A) <= statistics.mean(B):
            continue
        print(f"  {ca}/{a} > {cb}/{b}: diff {statistics.mean(A) - statistics.mean(B):+.4f} "
              f"(n={len(A)} vs {len(B)}), p = {perm_p(A, B):.3f}")


main()
