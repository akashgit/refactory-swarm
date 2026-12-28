"""Compare configurations on one problem: re-evaluated final score per run, grouped by config.

Run names <prefix>-<config>-s<seed> (default prefix cfg, scripts/all_configs.sh). Earlier Haiku
runs at the same budget on the same problem (h-main-<problem>-<arm>-s<seed>) are pooled into
single / flat / best-of-n when their re-evaluation file is given too. Tests: exact permutation tests on run means, each config against flat and single, both
directions. Also each config's stage mix (share of started tasks) and, for adaptive runs, the
assessed stage ratings.

usage: python3 scripts/analyze_configs.py [--prefix cfg] [--problem c2] RUNS_ROOT REEVAL.json [...]
"""

import itertools
import json
import math
import random
import re
import statistics
import sys
from pathlib import Path

STAGES = ("research", "strategize", "build", "review")


def perm_p(a, b, max_exact=200_000, samples=200_000):
    """P(mean(A) - mean(B) >= observed) over splits of the pooled runs: exact when there are at
    most max_exact splits, otherwise a seeded Monte Carlo estimate from `samples` random splits.
    Since sum(A) + sum(B) is fixed, comparing sum(A) is equivalent to comparing the difference."""
    pooled, k = a + b, len(a)
    obs = sum(a) - 1e-12
    if math.comb(len(pooled), k) <= max_exact:
        splits = itertools.combinations(pooled, k)
        hits = total = 0
        for x in splits:
            total += 1
            hits += sum(x) >= obs
        return hits / total
    rng = random.Random(0)
    hits = sum(sum(rng.sample(pooled, k)) >= obs for _ in range(samples))
    return (hits + 1) / (samples + 1)


PREFIX, PROBLEM = "cfg", "c2"


def config_of(run: str) -> str | None:
    m = re.match(rf"{PREFIX}-(.+)-s\d+$", run)
    if m:
        return m.group(1)
    m = re.match(rf"h-main-{PROBLEM}-(single|flat|bon)-s\d+$", run)
    if m:
        return {"bon": "best-of-n"}.get(m.group(1), m.group(1))
    return None


def main() -> None:
    global PREFIX, PROBLEM
    args = sys.argv[1:]
    while args and args[0].startswith("--"):
        opt, val, args = args[0], args[1], args[2:]
        if opt == "--prefix":
            PREFIX = val
        elif opt == "--problem":
            PROBLEM = val
    root = Path(args[0])
    groups: dict[str, list[dict]] = {}
    for f in args[1:]:
        for r in json.loads(Path(f).read_text()):
            cfg = config_of(r["run"])
            d = root / r["run"]
            if cfg is None or not (d / "summary.json").exists():
                continue
            s = json.loads((d / "summary.json").read_text())
            started = {k: 0 for k in STAGES}
            for isl in s["islands"]:
                for k, v in isl.get("stages", {}).get("started", {}).items():
                    started[k] = started.get(k, 0) + v
            assess = None
            for line in (d / "events.jsonl").open():
                if '"ev": "assess"' in line:
                    assess = json.loads(line)["ratings"]
                    break
            groups.setdefault(cfg, []).append({
                "run": r["run"], "score": r["mean"], "local": s["best_local"],
                "wall": s["wall_s"], "spent": s["budget"]["spent"],
                "cands": s["budget"]["candidates"], "started": started, "assess": assess,
                "pooled": r["run"].startswith("h-main")})

    order = sorted(groups, key=lambda c: -statistics.mean(x["score"] for x in groups[c]))
    print(f"{'config':15} {'n':>2} {'mean':>7} {'sd':>7} {'wall h':>6} {'$':>5} {'cands':>5}  "
          f"stage mix (research/strategize/build/review % of tasks)   finals")
    for c in order:
        g = groups[c]
        xs = [x["score"] for x in g]
        tot = {k: sum(x["started"][k] for x in g) for k in STAGES}
        n_tasks = sum(tot.values()) or 1
        mix = "/".join(f"{100 * tot[k] / n_tasks:.0f}" for k in STAGES)
        pooled = sum(x["pooled"] for x in g)
        print(f"{c:15} {len(g):2d} {statistics.mean(xs):7.4f} "
              f"{statistics.stdev(xs) if len(xs) > 1 else 0:7.4f} "
              f"{statistics.mean(x['wall'] for x in g) / 3600:6.2f} "
              f"{statistics.mean(x['spent'] for x in g):5.2f} "
              f"{statistics.mean(x['cands'] for x in g):5.0f}  {mix:>13}"
              f"{' (stage counts: new runs only)' if pooled else '':30}  "
              + ", ".join(f"{v:.4f}" for v in sorted(xs, reverse=True))
              + (f"   [{pooled} pooled from h-main]" if pooled else ""))
    for ref in ("flat", "single"):
        if ref not in groups or len(groups[ref]) < 2:
            continue
        R = [x["score"] for x in groups[ref]]
        print(f"\nagainst {ref} (n={len(R)}): diff, one-sided p ({ref} better), p (other better)")
        for c in order:
            if c == ref or len(groups[c]) < 2:
                continue
            X = [x["score"] for x in groups[c]]
            print(f"  {c:15} {statistics.mean(X) - statistics.mean(R):+.4f}   "
                  f"p({ref} > {c}) = {perm_p(R, X):.3f}   p({c} > {ref}) = {perm_p(X, R):.3f}")
    ratings = [(x["run"], x["assess"]) for c in order for x in groups[c] if x["assess"]]
    if ratings:
        print("\nadaptive runs, assessed need per stage (0-3):")
        for run, r in ratings:
            print(f"  {run:28} " + "  ".join(f"{k} {r[k]}" for k in STAGES))


if __name__ == "__main__":
    main()
