"""Live view of one or more runs from their event logs.

usage: uv run python scripts/watch.py runs/<name> [runs/<name> ...]
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def progress(run_dir: Path) -> str:
    ev = [json.loads(line) for line in (run_dir / "events.jsonl").open()]
    spent = max((e.get("spent") or 0 for e in ev), default=0)
    best, best_by_island = 0.0, defaultdict(float)
    cands = 0
    for e in ev:
        if e["ev"] == "candidate" and e.get("origin") != "migrant":
            cands += 1
            if e["valid"]:
                best = max(best, e["score"])
                best_by_island[e["island"]] = max(best_by_island[e["island"]], e["score"])
    kinds = Counter(e["kind"] for e in ev if e["ev"] == "task_start")
    errors = sum(1 for e in ev if e["ev"] in ("task_error", "epoch_error"))
    epochs = sum(1 for e in ev if e["ev"] == "epoch")
    resets = sum(1 for e in ev if e["ev"] == "reset")
    done = any(e["ev"] == "finish" for e in ev)
    cfg = next((e["config"] for e in ev if e["ev"] == "start"), {})
    isl = " ".join(f"i{k}={v:.4f}" for k, v in sorted(best_by_island.items()))
    return (f"{run_dir.name:<34} {'DONE' if done else 'live'} t={ev[-1]['t']:>6.0f}s "
            f"${spent:>6.2f}/{cfg.get('budget_usd', '?')} cands={cands:<4} best={best:.6f} "
            f"epochs={epochs} resets={resets} err={errors} tasks={dict(kinds)} | {isl}")


if __name__ == "__main__":
    for d in sys.argv[1:]:
        if (Path(d) / "events.jsonl").exists():
            print(progress(Path(d)))
