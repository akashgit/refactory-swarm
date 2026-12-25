"""Summaries and comparisons of finished runs."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


def load(run_dir: str | Path) -> dict[str, Any]:
    path = Path(run_dir) / "summary.json"
    if path.exists():
        return json.loads(path.read_text())
    return from_events(Path(run_dir))


def from_events(run_dir: Path) -> dict[str, Any]:
    """A partial summary of a run that has not finished (or was stopped)."""
    ev = [json.loads(line) for line in (run_dir / "events.jsonl").open()]
    cfg = next(e["config"] for e in ev if e["ev"] == "start")
    seed = next((e["score"] for e in ev if e["ev"] == "seed"), 0.0)
    traj, best, valid, lineages = [], 0.0, 0, set()
    built: list[tuple[float, str]] = []
    by_kind: dict[str, float] = {}
    spent = 0.0
    for e in ev:
        if e["ev"] == "call":
            by_kind[e.get("kind", "?")] = by_kind.get(e.get("kind", "?"), 0.0) + e["cost"]
            spent = max(spent, e.get("spent", 0.0))
        if e["ev"] == "candidate" and e.get("origin") != "migrant":
            if e["valid"]:
                valid += 1
                best = max(best, e["score"])
                lineages.add(e["lineage"])
                if e.get("origin") == "build":
                    built.append((e["score"], e["lineage"]))
            traj.append([e["spent"], best, e["candidates"]])
    counts = Counter(lin for _, lin in sorted(built, reverse=True)[:10])
    total = sum(counts.values())
    eff = (1.0 / sum((n / total) ** 2 for n in counts.values())) if total else 0.0
    return {
        "run": str(run_dir), "problem": cfg["problem"], "arm": (cfg["arm"] + ("-nomig" if cfg["arm"] == "swarm" and not cfg.get("migrate_elite", True)
                                      else "")) + "*", "seed_score": seed,
        "final": None, "best_local": best,
        "budget": {"usd_cap": cfg["budget_usd"], "spent": spent,
                   "candidates": traj[-1][2] if traj else 0, "by_kind": by_kind},
        "candidates_valid": valid, "effective_lineages_top10": round(eff, 3), "lineages_total": len(lineages),
        "epochs": sum(1 for e in ev if e["ev"] == "epoch"), "errors":
            sum(1 for e in ev if e["ev"] == "task_error"), "wall_s": ev[-1]["t"], "islands": [],
        "trajectory": traj, "target": cfg.get("target"), "target_hit":
            next(({"spent": e["spent"]} for e in ev if e["ev"] == "target_hit"), None),
    }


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


def compare(run_dirs: list[str], at: list[float] | None = None) -> str:
    rows = [load(d) for d in run_dirs]
    marks = sorted(at) if at else sorted(
        {round(m, 2) for s in rows for m in (s['budget']['usd_cap'] * x for x in (0.25, 0.5, 1.0))})
    head = f"{'problem':<16}{'arm':<14}{'spent':>8}{'cands':>7}{'best':>11}" + "".join(
        f"{'@$' + format(m, 'g'):>10}" for m in marks) + f"{'val':>8}{'test':>8}{'effL':>6}{'$@tgt':>8}"
    out = [head, "-" * len(head)]
    for s in rows:
        f = s.get("final") or {}
        cells = "".join((f"{best_at(s['trajectory'], m):>10.5f}" if s['budget']['spent'] >= m * 0.98
                         else f"{'-':>10}") for m in marks)
        val = "" if f.get("val") is None else f"{f['val']:.3f}"
        test = "" if f.get("test") is None else f"{f['test']:.3f}"
        out.append(f"{s['problem']:<16}{s['arm']:<14}{s['budget']['spent']:>8.2f}"
                   f"{s['budget']['candidates']:>7}{s['best_local']:>11.6f}{cells}{val:>8}{test:>8}"
                   f"{s['effective_lineages_top10']:>6.2f}"
                   f"{(format(s['target_hit']['spent'], '.2f') if s.get('target_hit') else '-'):>8}")
    return "\n".join(out)
