"""An island: a board, a framing, some agent slots, and a scheduler written in code.

The scheduler turns Refactory's stages into tasks. Which stage a free agent gets is set by the
allocation policy (`stages.py`): the original rules (research when the island knows nothing,
strategize when it has too few open strategies, review elites that have no review, otherwise
build), fixed shares, or adaptive shares. Build mode (new lineage / refine / crossover) is chosen by an epsilon-greedy bandit rewarded by
improvement, so effort shifts to whatever has been working on this island.
"""

from __future__ import annotations

import random
from collections import Counter, deque
from dataclasses import dataclass, field

from .board import Board, Candidate
from .stages import DEFAULT_SHARES, StageState, normalize
from .tasks import IslandView, TaskSpec


@dataclass
class IslandConfig:
    policy: str = "full"  # full | bon
    min_open_strategies: int = 2
    review_ratio: float = 0.34  # at most ~1 review per 3 builds
    elite_k: int = 3
    epsilon: float = 0.25
    strategy_builds: int = 2  # builds per strategy before it is marked tried
    show_notes: bool = True
    # Bandit memory: only the last `mode_window` outcomes per mode count. Early "new" builds raise
    # the island best almost for free, and a cumulative mean then locks the island into "new"
    # (e1: 57/92 swarm builds were "new" though crossover was cheapest per improvement).
    mode_window: int = 6
    # Each arriving migrant gets one guaranteed crossover; otherwise migration only pays off when
    # epsilon happens to pick crossover (e1: migrant crossovers produced every late record).
    # Off by default: the e5 ablation suggests elite migration homogenizes islands (lessons-only
    # migration and isolated islands both beat the full swarm there), so pushing migrants harder
    # needs its own test.
    migrant_first: bool = False
    # Stage allocation (see stages.py): rules | fixed | adaptive. `shares` are the target (fixed)
    # or starting (adaptive) fraction of tasks per stage.
    allocation: str = "rules"
    shares: dict[str, float] | None = None
    stall_builds: int = 4


@dataclass
class ModeStat:
    window: int = 6
    history: deque = field(default_factory=deque)

    @property
    def n(self) -> int:
        return len(self.history)

    @property
    def reward(self) -> float:
        return float(sum(self.history))

    def add(self, r: float) -> None:
        self.history.append(r)
        while self.window and len(self.history) > self.window:  # window 0 = cumulative
            self.history.popleft()

    def mean(self) -> float:
        return (self.reward + 1.0) / (self.n + 2.0)


class Island:
    def __init__(self, index: int, framing: str, cfg: IslandConfig, slots: int,
                 seed: Candidate | None) -> None:
        self.index = index
        self.framing = framing
        self.framings_used = [framing] if framing else []
        self.cfg = cfg
        self.slots = slots
        self.board = Board()
        if seed is not None:
            self.board.candidates.append(seed)
        self.inflight: dict[str, TaskSpec] = {}
        self.builds = 0
        self.reviews = 0
        self.mode_stats = self._fresh_stats()
        self.migrants_tried: set[str] = set()
        self.epoch_start_best = self.board.best_score()
        self.epochs_stalled = 0
        self.resets = 0
        self.stage = StageState(mode=cfg.allocation, base=normalize(cfg.shares or DEFAULT_SHARES),
                                stall_builds=cfg.stall_builds)

    @property
    def view(self) -> IslandView:
        return IslandView(self.index, self.framing, self.board, self.cfg.show_notes)

    def free_slots(self) -> int:
        return self.slots - len(self.inflight)

    # ── scheduler ────────────────────────────────────────────────────────────

    def next_task(self, rng: random.Random) -> TaskSpec:
        if self.cfg.policy == "bon":
            return TaskSpec("build", self.index, mode="bon")
        if self.cfg.allocation != "rules":
            return self._share_task(rng)
        b = self.board
        busy = Counter(t.kind for t in self.inflight.values())
        if not any(n.kind == "research" for n in b.notes) and busy["research"] == 0:
            return TaskSpec("research", self.index)
        if len(b.open_strategies()) + busy["strategize"] < self.cfg.min_open_strategies:
            return TaskSpec("strategize", self.index)
        if self.reviews + busy["review"] < self.cfg.review_ratio * self.builds + 1:
            reviewing = {t.target.id for t in self.inflight.values() if t.kind == "review" and t.target}
            for e in b.elites(self.cfg.elite_k):
                if e.origin != "seed" and b.review_of(e.id) is None and e.id not in reviewing:
                    return TaskSpec("review", self.index, target=e)
        return self._build_task(rng)

    def _review_target(self) -> Candidate | None:
        reviewing = {t.target.id for t in self.inflight.values() if t.kind == "review" and t.target}
        for e in self.board.elites(self.cfg.elite_k):
            if e.origin != "seed" and self.board.review_of(e.id) is None and e.id not in reviewing:
                return e
        return None

    def _share_task(self, rng: random.Random) -> TaskSpec:
        """Fixed / adaptive allocation: bootstrap research and a strategy, then give the free agent
        the feasible stage furthest below its share."""
        b = self.board
        busy = Counter(t.kind for t in self.inflight.values())
        shares = self.stage.shares()
        if shares["research"] > 0 and busy["research"] == 0 and not any(
                n.kind == "research" for n in b.notes):
            return TaskSpec("research", self.index)
        if shares["strategize"] > 0 and busy["strategize"] == 0 and not b.open_strategies():
            return TaskSpec("strategize", self.index)
        feasible = ["build"] + [k for k in ("research", "strategize") if shares[k] > 0]
        target = self._review_target() if shares["review"] > 0 else None
        if target is not None:
            feasible.append("review")
        kind = self.stage.pick(feasible)
        if kind == "review":
            return TaskSpec("review", self.index, target=target)
        if kind in ("research", "strategize"):
            return TaskSpec(kind, self.index)
        return self._build_task(rng)

    def _build_task(self, rng: random.Random) -> TaskSpec:
        b = self.board
        elites = [e for e in b.elites(self.cfg.elite_k)]
        non_seed = [e for e in elites if e.origin != "seed"]
        open_s = sorted(b.open_strategies(), key=lambda s: s.builds)
        available: list[str] = []
        if open_s:
            available.append("new")
        if non_seed:
            available.append("refine")
        partners = non_seed + b.migrants()
        if len(non_seed) >= 1 and len({c.lineage for c in partners}) >= 2:
            available.append("crossover")
        if self.cfg.migrant_first and non_seed:
            fresh = [m for m in b.migrants() if m.id not in self.migrants_tried
                     and m.lineage != non_seed[0].lineage]
            if fresh:
                mig = max(fresh, key=lambda c: c.score)
                self.migrants_tried.add(mig.id)
                return TaskSpec("build", self.index, mode="crossover", parents=[non_seed[0], mig])
        if not available:
            # Nothing built yet and no strategy: refine the seed.
            return TaskSpec("build", self.index, mode="refine", parents=[elites[0]] if elites else [])
        if rng.random() < self.cfg.epsilon:
            mode = rng.choice(available)
        else:
            mode = max(available, key=lambda m: (self.mode_stats[m].mean(), rng.random()))
        if mode == "new":
            strategy = open_s[0]
            strategy.builds += 1
            if strategy.builds >= self.cfg.strategy_builds:
                strategy.status = "tried"
            return TaskSpec("build", self.index, mode="new", strategy=strategy)
        if mode == "refine":
            inflight_parents = Counter(
                p.id for t in self.inflight.values() if t.kind == "build" for p in t.parents[:1])
            weights = [(0.6 if i == 0 else 0.4 / max(1, len(non_seed) - 1)) / (1 + inflight_parents[e.id])
                       for i, e in enumerate(non_seed)]
            parent = rng.choices(non_seed, weights=weights)[0]
            return TaskSpec("build", self.index, mode="refine", parents=[parent])
        a = non_seed[0] if rng.random() < 0.6 else rng.choice(non_seed)
        others = [c for c in partners if c.lineage != a.lineage]
        migrants = [c for c in others if c.origin == "migrant"]
        b_ = rng.choice(migrants) if migrants and rng.random() < 0.5 else rng.choice(others)
        return TaskSpec("build", self.index, mode="crossover", parents=[a, b_])

    def record_build(self, task: TaskSpec, best_before: float, best_task_score: float | None,
                     made: int = 0, valid: int = 0) -> float:
        """Update bandit and allocation statistics; returns the reward."""
        self.builds += 1
        self.stage.record_build(best_task_score is not None and best_task_score > best_before + 1e-12,
                                made, valid)
        if task.mode not in self.mode_stats or best_task_score is None:
            reward = 0.0
        elif best_task_score > best_before + 1e-12:
            reward = 1.0
        elif task.parents and best_task_score > task.parents[0].score + 1e-12:
            reward = 0.5
        else:
            reward = 0.0
        if task.mode in self.mode_stats:
            self.mode_stats[task.mode].add(reward)
        return reward

    def reset(self, framing: str, seed: Candidate | None) -> None:
        self.framing = framing
        self.framings_used.append(framing)
        self.board = Board()
        if seed is not None:
            self.board.candidates.append(seed)
        self.builds = 0
        self.reviews = 0
        self.mode_stats = self._fresh_stats()
        self.migrants_tried = set()
        self.epoch_start_best = self.board.best_score()
        self.epochs_stalled = 0
        self.resets += 1
        self.stage.since_improvement = 0
        self.stage.recent_invalid.clear()

    def _fresh_stats(self) -> dict[str, ModeStat]:
        return {m: ModeStat(self.cfg.mode_window) for m in ("new", "refine", "crossover")}

    def snapshot(self) -> dict:
        return {
            "island": self.index,
            "framing": self.framing[:200],
            "slots": self.slots,
            "builds": self.builds,
            "reviews": self.reviews,
            "stalled": self.epochs_stalled,
            "resets": self.resets,
            "modes": {m: [s.n, round(s.reward, 2)] for m, s in self.mode_stats.items()},
            "stages": self.stage.snapshot(),
            **self.board.snapshot(),
        }
