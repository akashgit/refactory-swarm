"""Re-run each run's final artifact several times on the local grader (programs can be stochastic
or time-bounded, so a single recorded score is one sample).

usage: .venv/bin/python scripts/reeval.py N runs/<name> [runs/<name> ...]
"""

import asyncio
import json
import statistics
import sys
from pathlib import Path

from swarm.problem import get_problem


async def main() -> None:
    n, dirs = int(sys.argv[1]), sys.argv[2:]
    for d in dirs:
        cfg = json.loads((Path(d) / "config.json").read_text())
        prob = get_problem(cfg["problem"])
        finals = list(Path(d).glob("final_*"))
        if not finals:
            print(f"{d}: no final artifact")
            continue
        art = finals[0].read_text()
        scores = []
        for _ in range(n):
            r = await prob.evaluate(art)
            scores.append(r.score if r.valid else 0.0)
        sd = statistics.stdev(scores) if len(scores) > 1 else 0.0
        print(f"{d}: mean {statistics.mean(scores):.6f} sd {sd:.6f} min {min(scores):.6f} "
              f"max {max(scores):.6f}  ({', '.join(f'{s:.5f}' for s in scores)})")


asyncio.run(main())
