"""Screen table: per problem and arm, the first build, the median build, and the best so far at
25/50/100% of the budget (local grader, from each run's trajectory and events).

Headroom shows as a large gap between `first`/`median` and `best`; iteration mattering shows as
single's best above bon's best at matched spend.

usage: python3 scripts/screen_report.py runs/h-screen-*
"""

import json
import statistics
import sys
from pathlib import Path


def best_at(traj: list, spend: float) -> float:
    best = float("nan")
    for spent, score, _ in traj:
        if spent <= spend + 1e-9:
            best = score
    return best


def main() -> None:
    rows = []
    for arg in sys.argv[1:]:
        d = Path(arg)
        if not (d / "summary.json").exists():
            continue
        s = json.loads((d / "summary.json").read_text())
        scores = [json.loads(l).get("score") for l in (d / "events.jsonl").open()
                  if '"ev": "candidate"' in l]
        valid = [x for x in scores if isinstance(x, (int, float)) and x > 0]
        cap, traj = s["budget"]["usd_cap"], s["trajectory"]
        rows.append((s["problem"], s["arm"], len(scores), len(valid),
                     valid[0] if valid else float("nan"),
                     statistics.median(valid) if valid else float("nan"),
                     best_at(traj, cap * 0.25), best_at(traj, cap * 0.5), s["best_local"],
                     s["budget"]["spent"], s["wall_s"] / 3600))
    rows.sort()
    print(f"{'problem':15} {'arm':7} {'cands':>5} {'valid':>5} {'first':>8} {'median':>8} "
          f"{'@25%':>8} {'@50%':>8} {'best':>8} {'$':>5} {'wall h':>6}")
    for r in rows:
        print(f"{r[0]:15} {r[1]:7} {r[2]:5d} {r[3]:5d} {r[4]:8.4f} {r[5]:8.4f} {r[6]:8.4f} "
              f"{r[7]:8.4f} {r[8]:8.4f} {r[9]:5.2f} {r[10]:6.2f}")


if __name__ == "__main__":
    main()
