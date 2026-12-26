"""Mechanism view of finished runs: build-mode mix, which modes produced new run records, and the
lineage depth (longest parent chain) of the final best candidate.

usage: python3 scripts/mechanism.py runs/<name> [runs/<name> ...]
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


def group(name: str) -> str:
    m = re.match(r"(i(?:2b?|3))-c2-([a-z]+)-s\d+$", name) or re.match(r"(e)\d+-c2-([a-z]+)$", name)
    return f"{'night1' if m.group(1) == 'e' else 'next'}/{m.group(2)}" if m else name


rows = defaultdict(lambda: {"runs": 0, "modes": Counter(), "records": Counter(), "depth": []})
for d in (p for p in map(Path, sys.argv[1:]) if (p / "events.jsonl").is_file()):
    cands = [json.loads(l) for l in (d / "events.jsonl").open()]
    cands = [e for e in cands if e["ev"] == "candidate"]
    if not cands:
        continue
    g = rows[group(d.name)]
    g["runs"] += 1
    by_id = {c["id"]: c for c in cands}
    best = -1.0
    for c in cands:
        g["modes"][c.get("mode")] += 1
        if c.get("valid") and c.get("score", 0) > best + 1e-9:
            best = c["score"]
            g["records"][c.get("mode")] += 1
    top = max((c for c in cands if c.get("valid")), key=lambda c: c["score"])

    def depth(c, seen=()):
        ps = [by_id[p] for p in (c.get("parents") or []) if p in by_id and p not in seen]
        return 1 + max((depth(p, seen + (c["id"],)) for p in ps), default=0)

    g["depth"].append(depth(top))

print(f"{'group':16} {'runs':>4}  {'build mix (share of builds)':38} {'records by mode':30} depth of final best")
for k in sorted(rows):
    g = rows[k]
    tot = sum(g["modes"].values())
    mix = " ".join(f"{m}={g['modes'][m] / tot:.2f}" for m in ("new", "refine", "crossover", "bon") if g["modes"][m])
    rec = " ".join(f"{m}={g['records'][m]}" for m in ("new", "refine", "crossover", "bon") if g["records"][m])
    print(f"{k:16} {g['runs']:>4}  {mix:38} {rec:30} {sorted(g['depth'])}")
