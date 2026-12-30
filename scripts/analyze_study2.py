"""The pre-registered analysis of Study 2 (docs/study2.md): one agent (`single`) vs a team (`team`).

Runs are named <PREFIX>-<problem>-<single|team>-s<seed>. Outcome: the final answer's hidden test
score from the batch re-scoring file (rows {run, mean, scores, valid}), as gap closure
g = gap_closure(test, seed test, BEST, SCALE). A run with no final, whose final is invalid on
the test split, or whose re-scorings are not all identical, counts as the seed (g = 0).

Primary: d_p = (mean g single - mean g team) / s_p (s_p pooled within-arm sd on problem p);
D = mean over problems of d_p; stratified permutation test (labels shuffled within problem,
two-sided, 20,000 permutations); 95% bootstrap interval (5,000 resamples of runs within each
problem and arm). Established if p < 0.05 and the interval excludes 0; general if d_p has the
sign of D on at least 75% of problems.

usage: python scripts/analyze_study2.py RUNS_ROOT PREFIX REEVAL_TEST.json [STUDY1_PREFIX]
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

ARMS = ("single", "team")
N_PERM, N_BOOT = 20_000, 5_000


def load(root: Path, prefix: str, reeval: dict[str, dict]):
    runs = defaultdict(lambda: defaultdict(list))
    problems = {}
    pat = re.compile(rf"{re.escape(prefix)}-(.+)-(single|team)-s(\d+)$")
    for d in sorted(root.glob(f"{prefix}-*")):
        m = pat.match(d.name)
        if not m or not (d / "summary.json").exists():
            continue
        p, arm = m.group(1), m.group(2)
        s = json.loads((d / "summary.json").read_text())
        if p not in problems:
            problems[p] = get_problem(json.loads((d / "config.json").read_text())["problem"])
        row = reeval.get(d.name)
        test = None
        # Graders are deterministic: a final whose re-scorings differ used a clock or entropy
        # source the static checks missed, and counts as the seed (docs/study2.md).
        if row is not None and all(row.get("valid", [True])) and (
                len(set(row.get("scores") or [row["mean"]])) == 1):
            test = row["mean"]
        builds = 0
        cands = []  # (t, score) of valid candidates
        for line in (d / "events.jsonl").open():
            e = json.loads(line)
            if e["ev"] == "build_end":
                builds += 1
            elif e["ev"] == "candidate" and e.get("valid"):
                cands.append((e["t"], e["score"]))
        runs[p][arm].append({"run": d.name, "test": test, "summary": s, "builds": builds,
                             "cands": cands, "in_run_test": (s.get("final") or {}).get("test"),
                             "reeval": row})
    return runs, problems


def seed_test(prob) -> float:
    vals = []
    for _ in range(3):
        r = asyncio.run(prob.test(prob.seed))
        vals.append(r.score if r is not None and r.valid else 0.0)
    if max(vals) - min(vals) > 1e-9:
        print(f"WARNING: seed test scores vary: {vals}")
    return statistics.mean(vals)


def pooled_sd(groups) -> float:
    num = sum(((g - g.mean()) ** 2).sum() for g in groups if len(g) > 1)
    den = sum(len(g) - 1 for g in groups if len(g) > 1)
    return float(np.sqrt(num / den)) if den > 0 and num > 0 else float("nan")


def best_by(cands, limit_t) -> float | None:
    vals = [s for t, s in cands if t <= limit_t]
    return max(vals) if vals else None


def contrast(G: dict[str, dict[str, np.ndarray]], rng) -> dict | None:
    probs = [p for p in G if all(len(G[p][a]) > 1 for a in ARMS)]
    if not probs:
        return None
    sp = {p: pooled_sd([G[p][a] for a in ARMS]) for p in probs}
    probs = [p for p in probs if sp[p] == sp[p] and sp[p] > 0]
    if not probs:
        return None
    d = {p: (G[p]["single"].mean() - G[p]["team"].mean()) / sp[p] for p in probs}
    D = float(np.mean(list(d.values())))
    packs = [(np.concatenate([G[p]["single"], G[p]["team"]]), len(G[p]["single"]), sp[p])
             for p in probs]
    hits = 0
    for _ in range(N_PERM):
        tot = 0.0
        for pooled, k, s in packs:
            perm = rng.permutation(pooled)
            tot += (perm[:k].mean() - perm[k:].mean()) / s
        hits += abs(tot / len(packs)) >= abs(D) - 1e-12
    pval = (hits + 1) / (N_PERM + 1)
    boots = []
    for _ in range(N_BOOT):
        ds = []
        for p in probs:
            res = {a: rng.choice(G[p][a], len(G[p][a])) for a in ARMS}
            s = pooled_sd(list(res.values()))
            ds.append((res["single"].mean() - res["team"].mean()) / s if s == s and s > 0 else 0.0)
        boots.append(np.mean(ds))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"probs": probs, "d": d, "D": D, "p": pval, "lo": lo, "hi": hi}


def report(c: dict, G, label: str) -> None:
    probs, d, D = c["probs"], c["d"], c["D"]
    k = len(probs)
    n = min(len(G[p][a]) for p in probs for a in ARMS)
    mde = 2.8 * np.sqrt(2 / (n * k))
    established = c["p"] < 0.05 and (c["lo"] > 0 or c["hi"] < 0)
    agree = sum(np.sign(d[p]) == np.sign(D) for p in probs)
    general = agree >= 0.75 * k
    verdict = ("ESTABLISHED: " + ("single better" if D > 0 else "team better")
               + (" (general)" if general else " (problem-dependent)")
               if established else f"not detected (could detect |D| >= {mde:.2f} sd at 80% power)")
    print(f"{label}: D = {D:+.3f} sd (single - team)  95% CI [{c['lo']:+.3f}, {c['hi']:+.3f}]  "
          f"p = {c['p']:.4f}  K={k}  n>={n}  ->  {verdict}")
    print(f"    sign agreement: {agree}/{k} problems")
    print("    per problem d_p: " + ", ".join(f"{p} {d[p]:+.2f}" for p in probs))
    print("    per problem raw diff in g: "
          + ", ".join(f"{p} {G[p]['single'].mean() - G[p]['team'].mean():+.3f}" for p in probs))
    if k >= 3:
        from scipy import stats
        t = stats.ttest_1samp(list(d.values()), 0.0)
        print(f"    secondary, problem-level t-test on d_p: t = {t.statistic:+.2f}, p = {t.pvalue:.4f}")


def main() -> None:
    root, prefix, reeval_file = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    reeval = {r["run"]: r for r in json.loads(Path(reeval_file).read_text())}
    runs, problems = load(root, prefix, reeval)
    rng = np.random.default_rng(0)
    G: dict[str, dict[str, np.ndarray]] = {}
    print("## Gap closure g on the hidden test split (mean ± sd, n)\n")
    print(f"{'problem':18} {'BEST':>8} {'seed test':>10} {'single':>20} {'team':>20}  "
          "invalid/no-final/non-repeating")
    for p, by_arm in sorted(runs.items()):
        prob = problems[p]
        st = seed_test(prob)
        scale = getattr(prob, "scale", "linear")
        G[p] = {}
        cells, bad = [], 0
        for a in ARMS:
            xs = []
            for r in by_arm.get(a, []):
                if r["test"] is None:
                    bad += 1
                xs.append(r["test"] if r["test"] is not None else st)
            g = np.array([gap_closure(x, st, prob.best, scale) for x in xs])
            G[p][a] = g
            cells.append(f"{g.mean():.3f}±{g.std(ddof=1) if len(g) > 1 else 0:.3f} n{len(g)}"
                         if len(g) else "-")
        print(f"{p:18} {prob.best:8.4g} {st:10.4f} {cells[0]:>20} {cells[1]:>20}  {bad}")

    print("\n## Primary: single vs team (pre-registered)\n")
    c = contrast(G, rng)
    if c:
        report(c, G, "single vs team")
    else:
        print("too few runs for the contrast")

    print("\n## Secondary (descriptive)\n")
    for p, by_arm in sorted(runs.items()):
        print(f"### {p}")
        team_wall = [r["summary"]["wall_s"] for r in by_arm.get("team", [])]
        t_cut = statistics.median(team_wall) if team_wall else None
        for a in ARMS:
            rs = by_arm.get(a, [])
            if not rs:
                continue
            spent = [r["summary"]["budget"]["spent"] for r in rs]
            wall = [r["summary"]["wall_s"] / 3600 for r in rs]
            builds = [r["builds"] for r in rs]
            cuts = []
            for frac in (0.125, 0.25, 0.5, 1.0):
                vals = []
                lim = frac * max(spent)
                for r in rs:
                    best_at = None
                    for sp, best, _ in r["summary"]["trajectory"]:
                        if sp <= lim + 1e-9:
                            best_at = best
                    if best_at is not None:
                        vals.append(best_at)
                cuts.append(f"{frac:g}:{statistics.mean(vals):.4f}" if vals else f"{frac:g}:-")
            at_t = [b for r in rs if (b := best_by(r["cands"], t_cut)) is not None] if t_cut else []
            at_wall = f"{statistics.mean(at_t):.4f}" if at_t else "-"
            mism = sum(1 for r in rs if r["in_run_test"] is not None and r["reeval"]
                       and abs(r["in_run_test"] - r["reeval"]["mean"]) > 1e-9)
            print(f"  {a:7} spent {statistics.mean(spent):.3f}  wall {statistics.mean(wall):.2f} h "
                  f"(max {max(wall):.2f})  builds {statistics.mean(builds):.1f}  best-so-far (visible) "
                  f"at spend fractions {' '.join(cuts)}  at team median wall {at_wall}")
            if mism:
                print(f"          {mism} runs whose re-scored test differs from the in-run test")


if __name__ == "__main__":
    main()
