"""An island's shared board: notes, strategies, candidates and reviews.

The board is the only memory an island has. Agents are bounded sessions that read a slice of it
and write back one kind of item. Candidates are add-only: a refinement is a new entry that must
beat what is there, never an overwrite.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

_ids = itertools.count(1)


def new_id(prefix: str) -> str:
    return f"{prefix}{next(_ids)}"


@dataclass
class Note:
    id: str
    kind: str  # research | lesson | migration | state
    title: str
    body: str
    source: str = ""


@dataclass
class Strategy:
    id: str
    title: str
    approach: str
    rationale: str
    builds: int = 0
    best_score: float | None = None
    status: str = "open"  # open | tried


@dataclass
class Candidate:
    id: str
    island: int
    artifact: str
    sha: str
    score: float
    valid: bool
    feedback: str
    lineage: str
    parents: list[str] = field(default_factory=list)
    strategy: str | None = None
    origin: str = "build"  # seed | build | migrant
    summary: str = ""
    seq: int = 0
    val_score: float | None = None
    test_score: float | None = None


@dataclass
class Review:
    id: str
    candidate: str
    diagnosis: str
    next_steps: list[str]
    keep: str = ""


class Board:
    def __init__(self) -> None:
        self.notes: list[Note] = []
        self.strategies: list[Strategy] = []
        self.candidates: list[Candidate] = []
        self.reviews: list[Review] = []

    # ── queries ──────────────────────────────────────────────────────────────

    def best(self, include_migrants: bool = False) -> Candidate | None:
        pool = [c for c in self.candidates if c.valid and (include_migrants or c.origin != "migrant")]
        return max(pool, key=lambda c: (c.score, -c.seq), default=None)

    def best_score(self) -> float:
        b = self.best()
        return b.score if b else 0.0

    def elites(self, n: int, include_migrants: bool = False) -> list[Candidate]:
        """Top candidates, at most one per lineage (diversity over pure rank)."""
        seen: set[str] = set()
        out: list[Candidate] = []
        pool = [c for c in self.candidates if c.valid and (include_migrants or c.origin != "migrant")]
        for c in sorted(pool, key=lambda c: (-c.score, c.seq)):
            if c.lineage in seen:
                continue
            seen.add(c.lineage)
            out.append(c)
            if len(out) >= n:
                break
        return out

    def migrants(self) -> list[Candidate]:
        return [c for c in self.candidates if c.origin == "migrant" and c.valid]

    def review_of(self, cand_id: str) -> Review | None:
        found = [r for r in self.reviews if r.candidate == cand_id]
        return found[-1] if found else None

    def open_strategies(self) -> list[Strategy]:
        return [s for s in self.strategies if s.status == "open"]

    def get(self, cand_id: str) -> Candidate | None:
        return next((c for c in self.candidates if c.id == cand_id), None)

    # ── rendering for prompts ────────────────────────────────────────────────

    def render_notes(self, kinds: tuple[str, ...] | None = None, limit_chars: int = 6000) -> str:
        items = [n for n in self.notes if kinds is None or n.kind in kinds]
        if not items:
            return "(none yet)"
        lines: list[str] = []
        used = 0
        # newest lessons first, then research
        for n in sorted(items, key=lambda n: (n.kind != "lesson", n.kind != "migration"), reverse=False):
            text = f"- [{n.kind}] {n.title}: {n.body}"
            if used + len(text) > limit_chars:
                lines.append("- ... (more notes omitted)")
                break
            lines.append(text)
            used += len(text)
        return "\n".join(lines)

    def render_strategies(self) -> str:
        if not self.strategies:
            return "(none yet)"
        out = []
        for s in self.strategies:
            outcome = "not built yet" if s.builds == 0 else (
                f"{s.builds} build(s), best score {s.best_score:.6f}" if s.best_score is not None
                else f"{s.builds} build(s), no valid candidate")
            out.append(f"- {s.id} [{s.status}] {s.title}: {s.approach[:400]} ({outcome})")
        return "\n".join(out)

    def render_leaderboard(self, n: int = 5) -> str:
        elites = self.elites(n)
        if not elites:
            return "(no valid candidates yet)"
        return "\n".join(
            f"- {c.id} score {c.score:.6f} (lineage {c.lineage}, origin {c.origin}): "
            f"{c.summary[:200] or c.feedback[:200]}"
            for c in elites
        )

    def snapshot(self) -> dict[str, Any]:
        best = self.best()
        return {
            "notes": len(self.notes),
            "strategies": len(self.strategies),
            "candidates": len(self.candidates),
            "reviews": len(self.reviews),
            "best": best.id if best else None,
            "best_score": best.score if best else None,
            "lineages": len({c.lineage for c in self.candidates if c.valid}),
        }
