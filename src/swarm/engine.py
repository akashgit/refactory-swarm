"""The run: islands, workers, and the global layer.

Arms (all at the same dollar budget and model routing):
  swarm  : K islands x k slots + global layer (framing, consolidation, ring migration,
           slot allocation, stall resets, holdout gate)
  flat   : one island, S slots, no global layer
  single : one island, one slot, no global layer
  bon    : independent builds from the seed, no board, no sharing
"""

from __future__ import annotations

import asyncio
import json
import random
import time
import traceback
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .agent import Agent, BuildLimits, Routing
from .board import Candidate, Note, Review, Strategy, new_id
from .budget import Budget
from .island import Island, IslandConfig
from .llm import LLM, CallRecord, price_of
from .problem import EvalResult, Problem, get_problem
from .stages import ALLOCATIONS, normalize, shares_from_ratings
from .store import RunStore
from .tasks import (
    ASSESS_SCHEMA, CONSOLIDATE_SCHEMA, FRAME_SCHEMA, RESEARCH_SCHEMA, REVIEW_SCHEMA, STRATEGY_SCHEMA, TaskSpec,
    assess_prompt, build_prompt, consolidate_prompt, frame_prompt, research_prompt, review_prompt,
    strategize_prompt,
)


# Layouts (how agents are arranged), internal names. "best-of-n" is accepted as an alias of "bon".
ARMS = ("single", "flat", "islands", "swarm", "bon")
LAYOUTS = ("single", "flat", "islands", "swarm", "best-of-n")


@dataclass
class GlobalConfig:
    enabled: bool = True
    epoch_builds_per_island: int = 4
    consolidate: bool = True
    migrate: bool = True
    migrate_elite: bool = True
    allocate: bool = True
    reset_after: int = 3
    min_slots: int = 1
    max_slots: int = 4


@dataclass
class RunConfig:
    problem: str
    arm: str = "swarm"
    budget_usd: float = 10.0
    candidate_cap: int | None = None
    islands: int = 3
    slots_per_island: int = 2
    seed: int = 0
    name: str = ""
    out_root: str = "runs"
    model: str = "claude-opus-5-5"
    models: dict[str, str] = field(default_factory=dict)
    efforts: dict[str, str] = field(default_factory=dict)
    concurrency: int = 12
    max_evals: int = 3
    max_scratch: int = 6
    max_turns: int = 14
    epoch_builds_per_island: int = 4
    reset_after: int = 3
    target: float | None = None  # stop starting new tasks once the best score reaches this
    max_wall_s: float | None = None  # stop starting new tasks after this much wall time
    migrate_elite: bool = True  # swarm: send the neighbour's best artifact along with its lessons
    mode_window: int = 6  # build-mode bandit memory per mode; 0 = cumulative (night-1 behaviour)
    allocation: str = "rules"  # stage allocation: rules | fixed | adaptive (see stages.py)
    shares: dict[str, float] | None = None  # fixed: target shares; adaptive: ignored (assessed)
    mock: bool = False

    def __post_init__(self) -> None:
        self.arm = {"best-of-n": "bon"}.get(self.arm, self.arm)
        if self.arm not in ARMS:
            raise ValueError(f"unknown layout {self.arm!r}; choose one of {', '.join(LAYOUTS)}")
        if self.allocation not in ALLOCATIONS:
            raise ValueError(f"unknown stage allocation {self.allocation!r}; "
                             f"choose one of {', '.join(ALLOCATIONS)}")
        if self.shares is not None:
            self.shares = normalize(self.shares)

    @property
    def label(self) -> str:
        return (self.arm + ("" if self.migrate_elite or self.arm != "swarm" else "-nomig")
                + ("-cum" if self.mode_window == 0 else "")
                + ("" if self.allocation == "rules" or self.arm == "bon" else f"-{self.allocation}"))

    def shape(self) -> tuple[int, int, bool, IslandConfig]:
        stages = dict(allocation=self.allocation, shares=self.shares)
        if self.arm in ("swarm", "islands"):  # islands: framed but isolated (no epoch layer)
            return (self.islands, self.slots_per_island, True,
                    IslandConfig(mode_window=self.mode_window, **stages))
        if self.arm == "flat":
            return (1, self.islands * self.slots_per_island, False,
                    IslandConfig(elite_k=5, mode_window=self.mode_window, **stages))
        if self.arm == "single":
            return 1, 1, False, IslandConfig(mode_window=self.mode_window, **stages)
        if self.arm == "bon":
            return 1, self.islands * self.slots_per_island, False, IslandConfig(policy="bon")
        raise ValueError(f"unknown arm {self.arm}")


class Run:
    def __init__(self, cfg: RunConfig) -> None:
        self.cfg = cfg
        self.problem: Problem = get_problem(cfg.problem)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = cfg.name or f"{self.problem.name}-{cfg.arm}-{stamp}"
        self.root = Path(cfg.out_root) / name
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = RunStore(self.root)
        routing = Routing(models=cfg.models, efforts=cfg.efforts, default_model=cfg.model)
        opus_out = price_of("claude-opus-5-5")[1]
        self.budget = Budget(cfg.budget_usd, cfg.candidate_cap,
                             scale=lambda kind: price_of(routing.model(kind))[1] / opus_out)
        self.rng = random.Random(cfg.seed)
        self.task_cost: dict[str, float] = defaultdict(float)
        self.llm = LLM(model=cfg.model, concurrency=cfg.concurrency, on_call=self._on_call)
        limits = BuildLimits(cfg.max_evals, cfg.max_scratch, cfg.max_turns)
        scratch_env = getattr(self.problem, "scratch_env", {})
        agent_cls = Agent
        if cfg.mock:
            from .mock import MockAgent
            agent_cls = MockAgent
        self.agent = agent_cls(self.llm, self.problem, self.budget, self.store, routing, limits,
                               self.root / "scratch", scratch_env)
        n_islands, slots, global_on, icfg = cfg.shape()
        self.icfg = icfg
        self.frame_on = global_on and n_islands > 1
        self.gcfg = GlobalConfig(enabled=self.frame_on and cfg.arm != "islands",
                                 migrate_elite=cfg.migrate_elite,
                                 epoch_builds_per_island=cfg.epoch_builds_per_island,
                                 reset_after=cfg.reset_after,
                                 max_slots=max(slots * 2, slots + 1))
        self.n_islands, self.slots = n_islands, slots
        self.islands: list[Island] = []
        self.all_candidates: list[Candidate] = []
        self.seq = 0
        self.builds_since_epoch = 0
        self.epoch = 0
        self.epoch_lock = asyncio.Lock()
        self.trajectory: list[tuple[float, float, int]] = []  # (spent, best, candidates)
        self.global_best: Candidate | None = None
        self.state_of_search = ""
        self.errors = 0
        self.target_hit: dict[str, Any] | None = None
        self._stopping = False
        self.t0 = time.time()

    # ── accounting ───────────────────────────────────────────────────────────

    def _on_call(self, rec: CallRecord) -> None:
        kind = rec.tag.get("kind", "?")
        self.budget.charge(rec.cost, kind)
        if "task" in rec.tag:
            self.task_cost[rec.tag["task"]] += rec.cost
        self.store.event("call", model=rec.model, cost=round(rec.cost, 5), usage=rec.usage,
                         stop=rec.stop_reason, spent=round(self.budget.spent, 4), **rec.tag)

    # ── candidates ───────────────────────────────────────────────────────────

    def _make_candidate(self, island: int, artifact: str, result: EvalResult, lineage: str,
                        parents: list[str], origin: str, strategy: str | None, summary: str,
                        task: TaskSpec | None) -> Candidate:
        self.seq += 1
        cand = Candidate(
            id=new_id("c"), island=island, artifact=artifact, sha=self.store.put(artifact),
            score=result.score if result.valid else 0.0, valid=result.valid,
            feedback=result.feedback, lineage=lineage, parents=parents, strategy=strategy,
            origin=origin, summary=summary, seq=self.seq,
        )
        if origin != "migrant":
            self.all_candidates.append(cand)
            if cand.valid and (self.global_best is None or cand.score > self.global_best.score):
                self.global_best = cand
            self.trajectory.append((round(self.budget.spent, 4),
                                    self.global_best.score if self.global_best else 0.0,
                                    self.budget.candidates))
            if (self.cfg.target is not None and self.global_best is not None
                    and self.global_best.score >= self.cfg.target and self.target_hit is None):
                self.target_hit = {"spent": round(self.budget.spent, 4),
                                   "candidates": self.budget.candidates,
                                   "wall_s": round(time.time() - self.t0, 1)}
                self._stopping = True
                self.store.event("target_hit", **self.target_hit)
        self.store.event("candidate", id=cand.id, island=island, score=cand.score, valid=cand.valid,
                         lineage=lineage, parents=parents, origin=origin, strategy=strategy,
                         sha=cand.sha, task=task.id if task else None,
                         mode=task.mode if task else None, feedback=result.feedback[:300],
                         spent=round(self.budget.spent, 4), candidates=self.budget.candidates,
                         global_best=self.global_best.score if self.global_best else None)
        return cand

    # ── task execution ───────────────────────────────────────────────────────

    async def _execute(self, island: Island, task: TaskSpec) -> None:
        tag = {"task": task.id, "island": island.index}
        view = island.view
        if task.kind == "research":
            data = await self.agent.structured("research", research_prompt(view), RESEARCH_SCHEMA, tag)
            for n in (data or {}).get("notes", [])[:6]:
                island.board.notes.append(Note(new_id("n"), "research", n["title"], n["body"], task.id))
        elif task.kind == "strategize":
            data = await self.agent.structured("strategize", strategize_prompt(view), STRATEGY_SCHEMA, tag)
            if data:
                island.board.strategies.append(Strategy(new_id("s"), data["title"], data["approach"],
                                                        data["rationale"]))
        elif task.kind == "review" and task.target is not None:
            data = await self.agent.structured(
                "review", review_prompt(view, self.problem.artifact_language, task.target),
                REVIEW_SCHEMA, tag)
            island.reviews += 1
            if data:
                island.board.reviews.append(Review(new_id("r"), task.target.id, data["diagnosis"],
                                                   list(data["next_steps"])[:5], data.get("keep", "")))
        elif task.kind == "build":
            await self._build(island, task, tag)
        self.store.event("island", **island.snapshot())

    async def _build(self, island: Island, task: TaskSpec, tag: dict[str, Any]) -> None:
        best_before = island.board.best_score()
        lineage = task.parents[0].lineage if task.parents and task.mode != "new" else f"L{task.id}"
        parents = [p.id for p in task.parents]
        strategy = task.strategy.id if task.strategy else None
        scores: list[float] = []
        made: list[Candidate] = []

        async def on_candidate(artifact: str, result: EvalResult, summary: str) -> str:
            self.budget.count_candidate()
            cand = self._make_candidate(island.index, artifact, result, lineage, parents, "build",
                                        strategy, summary, task)
            island.board.candidates.append(cand)
            made.append(cand)
            if cand.valid:
                scores.append(cand.score)
            return cand.id

        prompt = build_prompt(island.view, task, self.problem, self.cfg.max_evals,
                              self.cfg.max_scratch)
        out = await self.agent.build(prompt, on_candidate, tag)
        final = next((c for c in made if c.id == out.get("final")), None)
        summary = out.get("summary", "")
        if final is not None and summary:
            final.summary = summary
        for c in made:
            if not c.summary:
                c.summary = (f"(intermediate of {task.id}) " if c is not final else "") + c.feedback[:160]
        best_task = max(scores) if scores else None
        if task.strategy is not None and best_task is not None:
            s = task.strategy
            s.best_score = best_task if s.best_score is None else max(s.best_score, best_task)
        reward = island.record_build(task, best_before, best_task, made=len(made), valid=len(scores))
        self.store.event("build_end", task=task.id, island=island.index, mode=task.mode,
                         stop=out.get("stop"), turns=out.get("turns"), made=len(made),
                         best=best_task, best_before=best_before, reward=reward,
                         cost=round(self.task_cost[task.id], 4))

    # ── global layer ─────────────────────────────────────────────────────────

    async def _frame(self, k: int, avoid: str = "") -> list[str]:
        data = await self.agent.structured("frame", frame_prompt(k, avoid), FRAME_SCHEMA,
                                           {"task": new_id("g"), "island": -1})
        framings = [f"{f['title']}: {f['description']}" for f in (data or {}).get("framings", [])]
        while len(framings) < k:
            framings.append("")
        return framings[:k]

    async def _assess(self) -> dict[str, float]:
        """Adaptive allocation: rate how much this problem needs each stage, once, up front."""
        tid = new_id("g")
        data = await self.agent.structured("assess", assess_prompt(), ASSESS_SCHEMA,
                                           {"task": tid, "island": -1}) or {}
        ratings = {k: data.get(k, 2) for k in ("research", "strategize", "build", "review")}
        shares = shares_from_ratings(ratings)
        self.store.event("assess", ratings=ratings, shares={k: round(v, 3) for k, v in shares.items()},
                         rationale=str(data.get("rationale", ""))[:600])
        return shares

    async def _end_epoch(self) -> None:
        self.epoch += 1
        g = self.gcfg
        islands = self.islands
        packets: dict[int, dict[str, Any]] = {}
        est = self.budget.try_reserve("consolidate") if g.consolidate else None
        if est is not None:
            tid = new_id("g")
            info = []
            for isl in islands:
                diag = "\n".join(f"- {r.candidate}: {r.diagnosis[:300]}" for r in isl.board.reviews[-3:])
                info.append({"index": isl.index, "framing": isl.framing[:300], "board": isl.board,
                             "best": isl.board.best(), "reviews": diag})
            try:
                data = await self.agent.structured(
                    "consolidate", consolidate_prompt(info, self.problem.artifact_language),
                    CONSOLIDATE_SCHEMA, {"task": tid, "island": -1})
            finally:
                self.budget.release(est, "consolidate", self.task_cost[tid])
            if data:
                self.state_of_search = data.get("state_of_search", "")
                for item in data.get("islands", []):
                    if isinstance(item.get("island"), int):
                        packets[item["island"]] = item
        # Each island gets its own distilled lessons (compacting its notes), and the ring
        # neighbour's lessons plus, optionally, its best candidate as a migrant.
        for isl in islands:
            own = packets.get(isl.index)
            if own:
                isl.board.notes = [n for n in isl.board.notes if n.kind not in ("lesson",)]
                body = "; ".join(own.get("lessons", [])[:6])
                dead = "; ".join(own.get("dead_ends", [])[:4])
                nxt = "; ".join(own.get("next_directions", [])[:4])
                isl.board.notes.append(Note(new_id("n"), "lesson", f"Epoch {self.epoch} lessons",
                                            f"{body} Dead ends: {dead}. Next: {nxt}", "global"))
        if g.migrate and len(islands) > 1:
            for isl in islands:
                src = islands[(isl.index - 1) % len(islands)]
                pkt = packets.get(src.index)
                isl.board.notes = [n for n in isl.board.notes if n.kind != "migration"]
                if pkt:
                    isl.board.notes.append(Note(
                        new_id("n"), "migration", f"From island {src.index} (epoch {self.epoch})",
                        "Lessons: " + "; ".join(pkt.get("lessons", [])[:5])
                        + ". Dead ends: " + "; ".join(pkt.get("dead_ends", [])[:3]), "global"))
                best = src.board.best()
                if g.migrate_elite and best is not None and best.origin != "seed":
                    isl.board.candidates = [c for c in isl.board.candidates if c.origin != "migrant"]
                    mig = self._make_candidate(
                        isl.index, best.artifact,
                        EvalResult(best.score, best.valid, best.feedback), f"m{src.index}:{best.lineage}",
                        [best.id], "migrant", None, f"migrant from island {src.index}: {best.summary}",
                        None)
                    isl.board.candidates.append(mig)
        # Holdout gate: score island bests on the hidden validation grader.
        if self.problem.has_holdout:
            for isl in islands:
                best = isl.board.best()
                if best is not None and best.val_score is None and best.origin != "seed":
                    res = await self.problem.validate(best.artifact)
                    best.val_score = res.score if res else None
                    self.store.event("validate", id=best.id, island=isl.index, val=best.val_score)
        # Allocation and resets.
        global_best_island = self.global_best.island if self.global_best else -1
        deltas = {}
        for isl in islands:
            now = isl.board.best_score()
            deltas[isl.index] = now - isl.epoch_start_best
            isl.epochs_stalled = 0 if deltas[isl.index] > 1e-12 else isl.epochs_stalled + 1
            isl.epoch_start_best = now
        if g.allocate and len(islands) > 1:
            gainer = max(islands, key=lambda i: deltas[i.index])
            donors = [i for i in islands if i.epochs_stalled >= 2 and i.slots > g.min_slots
                      and i is not gainer]
            if donors and deltas[gainer.index] > 0 and gainer.slots < g.max_slots:
                donor = max(donors, key=lambda i: i.epochs_stalled)
                donor.slots -= 1
                gainer.slots += 1
                self.store.event("allocate", donor=donor.index, gainer=gainer.index)
        for isl in islands:
            if isl.epochs_stalled >= g.reset_after and isl.index != global_best_island:
                avoid = "\n".join(f"- {f[:200]}" for i in islands for f in i.framings_used)
                if self.state_of_search:
                    avoid += f"\nState of the search: {self.state_of_search[:800]}"
                framing = (await self._frame(1, avoid))[0]
                isl.reset(framing, self.seed_candidate(isl.index))
                isl.board.notes.append(Note(new_id("n"), "migration", "State of the search",
                                            self.state_of_search[:1500], "global"))
                self.store.event("reset", island=isl.index, framing=framing[:300])
        self.store.event("epoch", epoch=self.epoch, spent=round(self.budget.spent, 4),
                         state=self.state_of_search[:500],
                         islands=[i.snapshot() for i in islands])

    # ── workers ──────────────────────────────────────────────────────────────

    def seed_candidate(self, island: int) -> Candidate:
        s = self._seed
        return Candidate(id=s.id, island=island, artifact=s.artifact, sha=s.sha, score=s.score,
                         valid=s.valid, feedback=s.feedback, lineage="seed", origin="seed", seq=0,
                         summary="the seed artifact")

    def _pick_island(self) -> Island | None:
        free = [i for i in self.islands if i.free_slots() > 0]
        if not free:
            return None
        return max(free, key=lambda i: (i.free_slots(), self.rng.random()))

    async def _worker(self, wid: int) -> None:
        while True:
            if self.cfg.max_wall_s is not None and time.time() - self.t0 > self.cfg.max_wall_s:
                self._stopping = True
            if self._stopping:
                return
            island = self._pick_island()
            if island is None:
                await asyncio.sleep(0.2)
                if self.budget.exhausted() or self._stopping:
                    return
                continue
            task = island.next_task(self.rng)
            est = self.budget.try_reserve(task.kind)
            if est is None:
                if task.kind == "build" and task.strategy is not None:
                    task.strategy.builds -= 1
                    task.strategy.status = "open"
                if self.budget.exhausted() or not any(i.inflight for i in self.islands):
                    self._stopping = True
                    return
                await asyncio.sleep(1.0)
                continue
            island.inflight[task.id] = task
            island.stage.started[task.kind] += 1
            self.store.event("task_start", task=task.id, kind=task.kind, island=island.index,
                             mode=task.mode, worker=wid,
                             parents=[p.id for p in task.parents],
                             strategy=task.strategy.id if task.strategy else None)
            try:
                await self._execute(island, task)
            except Exception as exc:  # one failed task must not kill the run
                self.errors += 1
                self.store.event("task_error", task=task.id, kind=task.kind, error=repr(exc)[:500],
                                 tb=traceback.format_exc()[-2000:])
            finally:
                island.inflight.pop(task.id, None)
                self.budget.release(est, task.kind, self.task_cost[task.id])
            if task.kind == "build":
                self.builds_since_epoch += 1
            if (self.gcfg.enabled and not self.epoch_lock.locked()
                    and self.builds_since_epoch >= self.gcfg.epoch_builds_per_island * len(self.islands)):
                async with self.epoch_lock:
                    self.builds_since_epoch = 0
                    try:
                        await self._end_epoch()
                    except Exception as exc:
                        self.errors += 1
                        self.store.event("epoch_error", error=repr(exc)[:500],
                                         tb=traceback.format_exc()[-2000:])

    # ── main ─────────────────────────────────────────────────────────────────

    async def run(self) -> dict[str, Any]:
        cfg = self.cfg
        self.store.write_json("config.json", asdict(cfg))
        self.store.event("start", config=asdict(cfg))
        seed_result = await self.problem.evaluate(self.problem.seed)
        self._seed = Candidate(id="seed", island=-1, artifact=self.problem.seed,
                               sha=self.store.put(self.problem.seed),
                               score=seed_result.score if seed_result.valid else 0.0,
                               valid=seed_result.valid, feedback=seed_result.feedback,
                               lineage="seed", origin="seed")
        self.store.event("seed", score=self._seed.score, feedback=seed_result.feedback)
        if cfg.allocation == "adaptive" and cfg.arm != "bon":
            self.icfg.shares = await self._assess()
        framings = [""] * self.n_islands
        if self.frame_on:
            framings = await self._frame(self.n_islands)
        self.islands = [Island(i, framings[i], self.icfg, self.slots, self.seed_candidate(i))
                        for i in range(self.n_islands)]
        for isl in self.islands:
            self.store.event("framing", island=isl.index, framing=isl.framing)
        n_workers = self.n_islands * self.slots
        await asyncio.gather(*(self._worker(w) for w in range(n_workers)))
        summary = await self._finish()
        self.store.close()
        return summary

    async def _finish(self) -> dict[str, Any]:
        valid = [c for c in self.all_candidates if c.valid]
        final = max(valid, key=lambda c: (c.score, -c.seq), default=None)
        final_val = final_test = None
        if self.problem.has_holdout and valid:
            # Same rule for every arm: every distinct artifact tied at the top local score (up to
            # 20, so a saturated local grader does not reduce this to "the first five perfect
            # candidates"), topped up to 5 by local score; pick by validation.
            seen: set[str] = set()
            top: list[Candidate] = []
            best_local = max(c.score for c in valid)
            for c in sorted(valid, key=lambda c: (-c.score, c.seq)):
                if c.sha in seen:
                    continue
                if len(top) >= 5 and (c.score < best_local - 1e-9 or len(top) >= 20):
                    break
                seen.add(c.sha)
                top.append(c)
            for c in top:
                if c.val_score is None:
                    r = await self.problem.validate(c.artifact)
                    c.val_score = r.score if r else 0.0
            final = max(top, key=lambda c: (c.val_score or 0.0, c.score, -c.seq))
            final_val = final.val_score
            t = await self.problem.test(final.artifact)
            final_test = t.score if t else None
            final.test_score = final_test
            self.store.event("final_holdout", id=final.id, val=final_val, test=final_test,
                             test_feedback=t.feedback if t else None)
        top10 = sorted([c for c in valid if c.origin == "build"], key=lambda c: -c.score)[:10]
        counts = Counter(c.lineage for c in top10)
        total = sum(counts.values())
        eff = (1.0 / sum((n / total) ** 2 for n in counts.values())) if total else 0.0
        summary = {
            "run": str(self.root),
            "problem": self.cfg.problem,
            "arm": self.cfg.label,
            "seed_score": self._seed.score,
            "final": None if final is None else {
                "id": final.id, "island": final.island, "score": final.score,
                "val": final_val, "test": final_test, "lineage": final.lineage, "sha": final.sha,
                "summary": final.summary, "feedback": final.feedback[:500],
            },
            "best_local": max((c.score for c in valid), default=0.0),
            "budget": self.budget.snapshot(),
            "candidates_valid": len(valid),
            "effective_lineages_top10": round(eff, 3),
            "lineages_total": len({c.lineage for c in valid if c.origin == "build"}),
            "target": self.cfg.target,
            "target_hit": self.target_hit,
            "epochs": self.epoch,
            "errors": self.errors,
            "wall_s": round(time.time() - self.t0, 1),
            "islands": [i.snapshot() for i in self.islands],
            "trajectory": self.trajectory,
        }
        if final is not None:
            (self.root / f"final_{self.problem.artifact_name}").write_text(final.artifact)
        self.store.write_json("summary.json", summary)
        self.store.event("finish", **{k: v for k, v in summary.items() if k != "trajectory"})
        return summary


async def run(cfg: RunConfig) -> dict[str, Any]:
    return await Run(cfg).run()
