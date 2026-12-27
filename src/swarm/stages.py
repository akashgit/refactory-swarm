"""How a board's agents are divided among Refactory's stages.

Agents are generic: whenever one is free, its board's scheduler decides which stage it works on
next (research, strategize, build or review). There are no per-stage teams; the allocation policy
is what decides how much of the team's time each stage gets.

rules     The original fixed rules: research once, keep two strategies open, review about one
          elite per three builds, otherwise build. (The configuration all published results used.)
fixed     Target shares of tasks per stage, e.g. build 0.70, review 0.15. Each free agent takes the
          feasible stage furthest below its share.
adaptive  Like fixed, but the starting shares come from one model call that rates how much this
          problem needs each stage (0-3), and they move during the run: while the board is stalled,
          research and strategy get more agents; while builds keep producing invalid candidates,
          review does.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field

STAGES = ("research", "strategize", "build", "review")
ALLOCATIONS = ("rules", "fixed", "adaptive")

# Roughly the task mix the rules policy produced on C2 (research ~1%, strategize ~8%, review ~25%,
# build ~66% of tasks), nudged towards research and away from review.
DEFAULT_SHARES = {"research": 0.05, "strategize": 0.10, "build": 0.70, "review": 0.15}
RATING_WEIGHT = {0: 0.3, 1: 0.6, 2: 1.0, 3: 1.6}  # adaptive: assessed need -> share multiplier
MIN_BUILD_SHARE = 0.4


def normalize(shares: dict[str, float]) -> dict[str, float]:
    """Validate and normalise stage shares to sum to 1 (missing stages get 0)."""
    unknown = set(shares) - set(STAGES)
    if unknown:
        raise ValueError(f"unknown stage(s) {sorted(unknown)}; stages are {', '.join(STAGES)}")
    if any(v < 0 for v in shares.values()):
        raise ValueError("stage shares must be >= 0")
    out = {k: float(shares.get(k, 0.0)) for k in STAGES}
    if out["build"] <= 0:
        raise ValueError("the build share must be > 0 (nothing is produced without builds)")
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def floor_build(s: dict[str, float]) -> dict[str, float]:
    """Keep at least MIN_BUILD_SHARE of tasks on build; the other stages share the rest."""
    if s["build"] >= MIN_BUILD_SHARE:
        return s
    rest = sum(v for k, v in s.items() if k != "build")
    return {k: (MIN_BUILD_SHARE if k == "build" else v / rest * (1 - MIN_BUILD_SHARE))
            for k, v in s.items()}


def shares_from_ratings(ratings: dict[str, int]) -> dict[str, float]:
    """Adaptive starting shares: default shares weighted by the assessed need of each stage, with a
    floor on build."""
    raw = {k: DEFAULT_SHARES[k] * RATING_WEIGHT.get(int(ratings.get(k, 2)), 1.0) for k in STAGES}
    return floor_build(normalize(raw))


@dataclass
class StageState:
    """Per-board allocation state for the fixed and adaptive policies."""

    mode: str = "fixed"
    base: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SHARES))
    stall_builds: int = 4  # adaptive: builds without improvement that count as one stall window
    started: Counter = field(default_factory=Counter)
    since_improvement: int = 0
    recent_invalid: deque = field(default_factory=lambda: deque(maxlen=8))

    def shares(self) -> dict[str, float]:
        if self.mode != "adaptive":
            return dict(self.base)
        stall = min(3.0, self.since_improvement / max(1, self.stall_builds))
        invalid = (sum(self.recent_invalid) / len(self.recent_invalid)) if self.recent_invalid else 0.0
        mult = {"research": 1 + stall, "strategize": 1 + stall, "build": 1.0,
                "review": 1 + 2 * invalid}
        return floor_build(normalize({k: self.base[k] * mult[k] for k in STAGES}))

    def pick(self, feasible: list[str]) -> str:
        """The feasible stage furthest below its target share of started tasks."""
        shares = self.shares()
        total = sum(self.started.values()) + 1
        return max(feasible, key=lambda k: (shares[k] - self.started[k] / total, shares[k]))

    def record_build(self, improved: bool, made: int, valid: int) -> None:
        self.since_improvement = 0 if improved else self.since_improvement + 1
        if made:
            self.recent_invalid.append((made - valid) / made)

    def snapshot(self) -> dict:
        return {"mode": self.mode, "shares": {k: round(v, 3) for k, v in self.shares().items()},
                "started": dict(self.started), "since_improvement": self.since_improvement}
