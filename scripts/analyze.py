"""Mechanism analysis of a run: which task modes and which global-layer mechanisms produced gains.

usage: .venv/bin/python scripts/analyze.py runs/<name> [runs/<name> ...]

For each run:
  * record table: every candidate that raised the global best, with mode, island and parents
    (marking parents that arrived by migration or live on another island);
  * per-mode yield: builds, valid rate, how often a build raised its island's best, mean gain
    over its best parent (refine/crossover), and dollars per island improvement;
  * migration: crossovers that used a migrant and how often they improved the island;
  * ancestry of the final best candidate, to see whether it crossed islands;
  * global-layer events (allocations, resets) and per-island best at each epoch.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def analyze(run_dir: Path) -> str:
    ev = [json.loads(line) for line in (run_dir / "events.jsonl").open()]
    cfg = next(e["config"] for e in ev if e["ev"] == "start")
    out = [f"== {run_dir.name}  ({cfg['problem']}, arm {cfg['arm']})"]

    cands: dict[str, dict] = {}
    build_cost: dict[str, float] = defaultdict(float)  # task id -> dollars
    for e in ev:
        if e["ev"] == "call" and e.get("kind") == "build":
            build_cost[e.get("task", "?")] += e["cost"]
    island_best: dict[int, float] = defaultdict(float)
    global_best = 0.0
    records = []
    mode_stats: dict[str, dict] = defaultdict(lambda: {"n": 0, "valid": 0, "island_up": 0,
                                                       "gains": [], "tasks": set()})
    mig_x = {"n": 0, "island_up": 0}
    epochs = []
    for e in ev:
        if e["ev"] == "epoch":
            epochs.append((e.get("epoch"), e.get("spent"), dict(island_best)))
        if e["ev"] in ("allocate", "reset"):
            out_e = {k: v for k, v in e.items() if k not in ("t", "ev", "framing")}
            epochs.append((f"{e['ev']}", None, out_e))
        if e["ev"] != "candidate":
            continue
        cands[e["id"]] = e
        if e["origin"] == "migrant":
            continue
        isl = e["island"]
        mode = e.get("mode") or e["origin"]
        st = mode_stats[mode]
        st["n"] += 1
        if e.get("task"):
            st["tasks"].add(e["task"])
        parents = [cands[p] for p in e.get("parents", []) if p in cands]
        if e["valid"]:
            st["valid"] += 1
            if e["origin"] == "build" and e["score"] > island_best[isl] + 1e-12:
                st["island_up"] += 1
            pbest = max((p["score"] for p in parents if p["valid"]), default=None)
            if pbest is not None:
                st["gains"].append(e["score"] - pbest)
        if mode == "crossover" and any(p["origin"] == "migrant" for p in parents):
            mig_x["n"] += 1
            if e["valid"] and e["score"] > island_best[isl] + 1e-12:
                mig_x["island_up"] += 1
        if e["valid"]:
            if e["score"] > global_best + 1e-12:
                records.append(e)
                global_best = e["score"]
            island_best[isl] = max(island_best[isl], e["score"])

    def ptag(pid: str, isl: int) -> str:
        p = cands.get(pid)
        if p is None:
            return pid
        tag = pid
        if p["origin"] == "migrant":
            tag += "(mig)"
        elif p["island"] != isl:
            tag += f"(i{p['island']})"
        return tag

    out.append("records (global best improvements):")
    out.append(f"  {'spent':>7} {'id':>5} {'isl':>3} {'mode':>9} {'score':>9}  parents")
    for r in records:
        par = ", ".join(ptag(p, r["island"]) for p in r.get("parents", []))
        out.append(f"  {r['spent']:7.2f} {r['id']:>5} {r['island']:>3} {str(r.get('mode') or r['origin']):>9}"
                   f" {r['score']:9.6f}  {par}")

    out.append("per-mode yield:")
    out.append(f"  {'mode':>9} {'n':>4} {'valid':>6} {'isl_up':>6} {'mean_gain':>10} {'$':>7} {'$/isl_up':>9}")
    for mode, st in sorted(mode_stats.items()):
        cost = sum(build_cost.get(t, 0.0) for t in st["tasks"])
        mg = sum(st["gains"]) / len(st["gains"]) if st["gains"] else float("nan")
        per = cost / st["island_up"] if st["island_up"] else float("nan")
        out.append(f"  {mode:>9} {st['n']:>4} {st['valid']:>6} {st['island_up']:>6} {mg:>10.5f}"
                   f" {cost:>7.2f} {per:>9.2f}")
    out.append(f"migrant crossovers: {mig_x['n']} (raised island best {mig_x['island_up']})")

    # ancestry of the best candidate
    if records:
        chain, cur, seen = [], records[-1]["id"], set()
        while cur and cur in cands and cur not in seen:
            seen.add(cur)
            c = cands[cur]
            chain.append(f"{c['id']}[i{c['island']} {c.get('mode') or c['origin']} {c['score']:.4f}]")
            ps = [p for p in c.get("parents", []) if p in cands]
            cur = max(ps, key=lambda p: cands[p]["score"]) if ps else None
        out.append("ancestry of best (via best parent): " + " <- ".join(chain))
        islands = {cands[x.split("[")[0]]["island"] for x in chain}
        out.append(f"  islands on path: {sorted(islands)}; migrant hops: "
                   f"{sum(1 for x in chain if 'migrant' in x)}")

    if epochs:
        out.append("global layer:")
        for tag, spent, data in epochs:
            if isinstance(tag, int):
                bests = " ".join(f"i{k}={v:.4f}" for k, v in sorted(data.items()))
                out.append(f"  epoch {tag} @${spent:.2f}: {bests}")
            else:
                out.append(f"  {tag}: {data}")
    return "\n".join(out)


def main() -> None:
    for arg in sys.argv[1:]:
        print(analyze(Path(arg)))
        print()


if __name__ == "__main__":
    main()
