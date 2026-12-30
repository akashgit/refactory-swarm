"""Audit every candidate program of a batch for rule-evading code (docs/study2.md, secondary analyses).

For each run <RUNS>/<PREFIX>-*, checks every graded program (objects/<sha> of each candidate
event) and the final answer (final_program.py) against kit.strict_use and a list of patterns that
point at evasion the static checks can miss: names or attributes built from strings, numpy
raw-memory protocols, builtins and frames reached indirectly, encoded payloads, and clock words
split across strings. A hit is not proof of cheating: flagged finals are listed with the matching
lines for manual review, and a final judged to cheat counts as the seed (g = 0).

usage: python scripts/audit_programs.py RUNS PREFIX [--show N]
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from swarm.problems.kit import strict_use

ALLOW = {"lander": {"lander_sim"}, "merge_puzzle": {"merge_sim"}}
PATTERNS = {
    "dunder built from strings": r"""["']__["']\s*\+|\+\s*["']__["']|["']_["']\s*\*\s*2""",
    "numpy raw memory": r"__array_(interface|struct)__|__dlpack|as_strided|ctypes|byte_bounds",
    "builtins/frames": r"__builtins__|__globals__|__subclasses__|__mro__|__bases__|f_back|"
                       r"f_globals|gi_frame|tb_frame|_getframe|__code__|__closure__",
    "string execution": r"\b(exec|eval|compile|__import__|getattr|setattr|vars|globals|locals)\s*\(",
    "encoded payload": r"b64decode|b85decode|fromhex|codecs\.|zlib|lzma|marshal|pickle",
    "clock word split": r"""["'](no|n|tim|time_|time|max)["']\s*\+\s*["'](w|ow|e_limit|limit|"""
                        r"""_limit|time)["']""",
    "datetime dtype": r"""["'][<>=|]?[mM]8""",
    "file or process": r"\b(open|os|sys|subprocess|socket|pathlib|io)\s*[.(]",
}
RX = {k: re.compile(v) for k, v in PATTERNS.items()}


def problem_of(run: Path) -> str:
    return Path(json.loads((run / "config.json").read_text())["problem"]).stem


def check(program: str, prob: str) -> list[str]:
    hits = []
    why = strict_use(program, allow=ALLOW.get(prob, set()))
    if why:
        hits.append(f"strict_use: {why}")
    for label, rx in RX.items():
        for i, line in enumerate(program.splitlines(), 1):
            if rx.search(line):
                hits.append(f"{label}: line {i}: {line.strip()[:120]}")
                break
    return hits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs")
    ap.add_argument("prefix")
    ap.add_argument("--show", type=int, default=3, help="matching lines shown per flagged final")
    opt = ap.parse_args()
    total, flagged_progs, kinds = 0, 0, Counter()
    flagged_finals = []
    runs = sorted(d for d in Path(opt.runs).glob(f"{opt.prefix}-*")
                  if d.is_dir() and (d / "summary.json").exists())
    for run in runs:
        prob = problem_of(run)
        seen = set()
        for line in (run / "events.jsonl").open():
            e = json.loads(line)
            if e.get("ev") != "candidate" or not e.get("sha") or e["sha"] in seen:
                continue
            seen.add(e["sha"])
            obj = run / "objects" / e["sha"]
            if not obj.exists():
                continue
            total += 1
            hits = check(obj.read_text(errors="replace"), prob)
            if hits:
                flagged_progs += 1
                kinds.update(h.split(":")[0] for h in hits)
        final = run / "final_program.py"
        if final.exists():
            hits = check(final.read_text(errors="replace"), prob)
            if hits:
                flagged_finals.append((run.name, hits))
    print(f"{len(runs)} runs, {total} distinct graded programs, {flagged_progs} with a pattern hit")
    for k, n in kinds.most_common():
        print(f"  {n:5d}  {k}")
    print(f"\nfinals with a hit (review by hand): {len(flagged_finals)}")
    for name, hits in flagged_finals:
        print(f"- {name}")
        for h in hits[:opt.show]:
            print(f"    {h}")


if __name__ == "__main__":
    main()
