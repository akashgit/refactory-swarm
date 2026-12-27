"""Dollar and candidate budgets shared by every agent in a run.

Tasks reserve an estimate before they start so that N concurrent tasks cannot all start when
only one more fits; the reservation is released and the actual cost charged when they end.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Budget:
    usd_cap: float
    candidate_cap: int | None = None
    spent: float = 0.0
    reserved: float = 0.0
    candidates: int = 0
    by_kind: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    calls_by_kind: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    # Multiplier on the default estimates per task kind. The defaults are sized for Opus 5.5; a
    # cheaper model's first tasks would otherwise reserve far more than they cost.
    scale: Callable[[str], float] = lambda kind: 1.0
    # Running mean cost per task kind, for reservations.
    _task_cost: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))

    def charge(self, cost: float, kind: str) -> None:
        self.spent += cost
        self.by_kind[kind] += cost
        self.calls_by_kind[kind] += 1

    def count_candidate(self) -> None:
        self.candidates += 1

    def estimate(self, kind: str) -> float:
        history = self._task_cost[kind][-20:]
        if history:
            return sum(history) / len(history)
        return {"build": 0.6, "consolidate": 0.15, "frame": 0.05}.get(kind, 0.08) * self.scale(kind)

    def try_reserve(self, kind: str) -> float | None:
        est = self.estimate(kind)
        if self.exhausted() or self.spent + self.reserved + est > self.usd_cap:
            return None
        self.reserved += est
        return est

    def release(self, est: float, kind: str, actual: float) -> None:
        self.reserved = max(0.0, self.reserved - est)
        self._task_cost[kind].append(actual)

    def candidates_left(self) -> bool:
        return self.candidate_cap is None or self.candidates < self.candidate_cap

    def exhausted(self) -> bool:
        return self.spent >= self.usd_cap or not self.candidates_left()

    def snapshot(self) -> dict:
        return {
            "usd_cap": self.usd_cap,
            "spent": round(self.spent, 4),
            "candidates": self.candidates,
            "by_kind": {k: round(v, 4) for k, v in self.by_kind.items()},
            "calls_by_kind": dict(self.calls_by_kind),
        }
