"""Re-evaluate the final artifacts of many runs, interleaving runs within each repetition so that
machine-load drift hits every run equally. Time-bounded optimizer programs (C2) score differently
under load, so finals from different batches are only comparable when re-run together.

usage: .venv/bin/python scripts/reeval_interleaved.py REPS runs/<name> [runs/<name> ...]
Writes runs/c2.reeval_all.json, or the path in REEVAL_OUT (so several can run in parallel).
"""

import asyncio
import json
import os
import statistics
import sys
from pathlib import Path

from swarm.problem import get_problem


async def main() -> None:
    reps, dirs = int(sys.argv[1]), [Path(d) for d in sys.argv[2:]]
    arts = {}
    for d in dirs:
        finals = list(d.glob("final_*"))
        if finals:
            cfg = json.loads((d / "config.json").read_text())
            arts[d] = (get_problem(cfg["problem"]), finals[0].read_text())
    scores = {d: [] for d in arts}
    for _ in range(reps):
        for d, (prob, art) in arts.items():
            r = await prob.evaluate(art)
            scores[d].append(r.score if r.valid else 0.0)
            if not r.valid:
                print(f"INVALID {d.name}: {str(r.feedback)[:400]}", flush=True)
    rows = []
    for d, s in scores.items():
        rows.append({"run": d.name, "mean": statistics.mean(s),
                     "sd": statistics.stdev(s) if len(s) > 1 else 0.0, "scores": s})
        print(f"{d.name:24} mean {rows[-1]['mean']:.6f} sd {rows[-1]['sd']:.6f}  "
              f"({', '.join(f'{x:.5f}' for x in s)})", flush=True)
    Path(os.environ.get("REEVAL_OUT", "runs/c2.reeval_all.json")).write_text(json.dumps(rows, indent=1))


asyncio.run(main())
