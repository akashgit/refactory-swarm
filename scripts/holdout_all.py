"""Score every distinct train-perfect candidate of holdout runs on validation and test.

The in-run final selection takes the first 5 distinct candidates by local score and picks by
validation. When the local (train) grader saturates, that is effectively "the first 5 perfect
candidates". This script scores all of them so arms can be compared on the distribution of
generalization, and on alternative selection rules.

usage: .venv/bin/python scripts/holdout_all.py runs/<name> [runs/<name> ...]
"""

import asyncio
import json
import statistics
import sys
from pathlib import Path

from swarm.problem import get_problem


async def main() -> None:
    for d in map(Path, sys.argv[1:]):
        cfg = json.loads((d / "config.json").read_text())
        prob = get_problem(cfg["problem"])
        ev = [json.loads(line) for line in (d / "events.jsonl").open()]
        cands = [e for e in ev if e["ev"] == "candidate" and e["valid"] and e["origin"] != "migrant"]
        top = max((c["score"] for c in cands), default=0.0)
        seen, rows = set(), []
        for c in cands:
            if c["score"] < top - 1e-12 or c["sha"] in seen:
                continue
            seen.add(c["sha"])
            art = (d / "objects" / c["sha"]).read_text()
            v, t = await prob.validate(art), await prob.test(art)
            rows.append({"id": c["id"], "island": c["island"], "mode": c.get("mode"),
                         "spent": c["spent"], "val": v.score, "test": t.score,
                         "test_fail": [ln.split(":")[0] for ln in t.feedback.splitlines() if "FAIL" in ln or "timed out" in ln],
                         "val_fail": [ln.split(":")[0] for ln in v.feedback.splitlines() if "FAIL" in ln or "timed out" in ln]})
        (d / "holdout_all.json").write_text(json.dumps(rows, indent=1))
        if not rows:
            print(f"{d.name}: none")
            continue
        vals, tests = [r["val"] for r in rows], [r["test"] for r in rows]
        best_v = max(rows, key=lambda r: (r["val"], -r["spent"]))
        both = [(r["val"] + r["test"]) / 2 for r in rows]
        print(f"{d.name}: {len(rows)} distinct train-perfect candidates")
        print(f"  val  mean {statistics.mean(vals):.3f} max {max(vals):.3f}   "
              f"test mean {statistics.mean(tests):.3f} max {max(tests):.3f}   "
              f"holdout(24) mean {statistics.mean(both):.3f} max {max(both):.3f}")
        print(f"  select-by-val over all: {best_v['id']} val {best_v['val']:.3f} test {best_v['test']:.3f}")
        for r in rows:
            print(f"   {r['id']:>5} i{r['island']} {str(r['mode']):>9} ${r['spent']:6.2f} "
                  f"val {r['val']:.3f} test {r['test']:.3f}  fails: {' '.join(r['val_fail'] + r['test_fail'])}")


asyncio.run(main())
