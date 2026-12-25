"""Summaries and comparisons of finished runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load(run_dir: str | Path) -> dict[str, Any]:
    return json.loads((Path(run_dir) / "summary.json").read_text())


def best_at(trajectory: list[list[float]], usd: float) -> float:
    best = 0.0
    for spent, score, _ in trajectory:
        if spent <= usd:
            best = max(best, score)
    return best


def describe(s: dict[str, Any]) -> str:
    f = s.get("final") or {}
    lines = [
        f"run      {s['run']}",
        f"problem  {s['problem']}   arm {s['arm']}",
        f"spent    ${s['budget']['spent']:.2f} of ${s['budget']['usd_cap']:.2f}   "
        f"candidates {s['budget']['candidates']} ({s['candidates_valid']} valid)   wall {s['wall_s']:.0f}s",
        f"seed     {s['seed_score']:.6f}",
        f"best     {s['best_local']:.6f} (local grader)",
    ]
    if f.get("val") is not None or f.get("test") is not None:
        lines.append(f"final    {f.get('id')} local {f.get('score', 0):.4f}  val {f.get('val')}  test {f.get('test')}")
    lines += [
        f"lineages {s['lineages_total']} total, effective (top-10) {s['effective_lineages_top10']}",
        f"epochs   {s['epochs']}   errors {s['errors']}"
        + (f"   target {s['target']} hit at ${s['target_hit']['spent']:.2f}" if s.get('target_hit') else
           (f"   target {s['target']} NOT reached" if s.get('target') else "")),
        "cost by kind  " + ", ".join(f"{k} ${v:.2f}" for k, v in sorted(s['budget']['by_kind'].items())),
    ]
    for isl in s.get("islands", []):
        lines.append(
            f"  island {isl['island']}: best {isl.get('best_score') or 0:.6f} builds {isl['builds']} "
            f"reviews {isl['reviews']} slots {isl['slots']} resets {isl['resets']} modes {isl['modes']}"
            f"  | {isl['framing'][:90]}")
    return "\n".join(lines)


def compare(run_dirs: list[str]) -> str:
    rows = [load(d) for d in run_dirs]
    marks = sorted({round(m, 2) for s in rows for m in (s['budget']['usd_cap'] * x for x in (0.25, 0.5, 1.0))})
    head = f"{'problem':<15}{'arm':<8}{'spent':>8}{'cands':>7}{'best':>11}" + "".join(
        f"{'@$' + format(m, 'g'):>10}" for m in marks) + f"{'val':>8}{'test':>8}{'effL':>6}{'$@tgt':>8}"
    out = [head, "-" * len(head)]
    for s in rows:
        f = s.get("final") or {}
        cells = "".join(f"{best_at(s['trajectory'], m):>10.5f}" for m in marks)
        val = "" if f.get("val") is None else f"{f['val']:.3f}"
        test = "" if f.get("test") is None else f"{f['test']:.3f}"
        out.append(f"{s['problem']:<15}{s['arm']:<8}{s['budget']['spent']:>8.2f}"
                   f"{s['budget']['candidates']:>7}{s['best_local']:>11.6f}{cells}{val:>8}{test:>8}"
                   f"{s['effective_lineages_top10']:>6.2f}"
                   f"{(format(s['target_hit']['spent'], '.2f') if s.get('target_hit') else '-'):>8}")
    return "\n".join(out)
