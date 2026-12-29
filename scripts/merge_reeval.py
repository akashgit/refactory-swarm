"""Merge single-repetition re-evaluation files (run in parallel on different CPU pairs) into one
file with per-run mean, sd and all scores, the format analyze_iter2.py reads.

usage: python3 scripts/merge_reeval.py OUT.json IN0.json [IN1.json ...]
"""

import json
import statistics
import sys
from pathlib import Path

scores: dict[str, list[float]] = {}
valid: dict[str, list[bool]] = {}
for f in sys.argv[2:]:
    for row in json.loads(Path(f).read_text()):
        scores.setdefault(row["run"], []).extend(row["scores"])
        valid.setdefault(row["run"], []).extend(row.get("valid", [True] * len(row["scores"])))
rows = [{"run": r, "mean": statistics.mean(s), "sd": statistics.stdev(s) if len(s) > 1 else 0.0,
         "scores": s, "valid": valid[r]} for r, s in scores.items()]
Path(sys.argv[1]).write_text(json.dumps(rows, indent=1))
for row in rows:
    print(f"{row['run']:24} mean {row['mean']:.6f} sd {row['sd']:.6f}  "
          f"({', '.join(f'{x:.5f}' for x in row['scores'])})")
