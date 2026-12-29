"""The agent: one program every member of the swarm runs.

`structured()` runs a single-call task (research, strategize, review, frame, consolidate) with a
JSON schema. `build()` runs the tool loop: evaluate (local grader), scratch execution, submit.
Messages are append-only, so prompt caching and thinking-block replay stay valid.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from anthropic import BetaFallbackState

from . import sandbox
from .budget import Budget
from .llm import LLM, parse_json
from .problem import EvalResult, Problem
from .store import RunStore
from .tasks import SYSTEM, build_tools


@dataclass
class Routing:
    """Model and effort per task kind."""

    models: dict[str, str] = field(default_factory=dict)
    efforts: dict[str, str] = field(default_factory=dict)
    default_model: str = "claude-opus-5-5"

    def model(self, kind: str) -> str:
        return self.models.get(kind, self.default_model)

    def effort(self, kind: str) -> str:
        return self.efforts.get(kind, {"research": "medium", "review": "medium"}.get(kind, "high"))


@dataclass
class BuildLimits:
    max_evals: int = 3
    max_scratch: int = 6
    max_turns: int = 14
    scratch_timeout_s: int = 60


OnCandidate = Callable[[str, EvalResult, str], Awaitable[str]]


class Agent:
    def __init__(self, llm: LLM, problem: Problem, budget: Budget, store: RunStore,
                 routing: Routing, limits: BuildLimits, scratch_root: Path,
                 scratch_env: dict[str, str] | None = None) -> None:
        self.llm = llm
        self.problem = problem
        self.budget = budget
        self.store = store
        self.routing = routing
        self.limits = limits
        self.scratch_root = scratch_root
        self.scratch_env = scratch_env or {}
        self.system = SYSTEM.format(brief=problem.brief)

    # ── single-call tasks ────────────────────────────────────────────────────

    async def structured(self, kind: str, prompt: str, schema: dict[str, Any],
                         tag: dict[str, Any]) -> dict[str, Any] | None:
        for attempt in range(2):
            msg = await self.llm.call(
                system=self.system,
                messages=[{"role": "user", "content": prompt}],
                schema=schema,
                model=self.routing.model(kind),
                effort=self.routing.effort(kind),
                max_tokens=32000,
                tag={**tag, "kind": kind, "attempt": attempt},
            )
            data = parse_json(msg)
            if data is not None:
                return data
            self.store.event("parse_failure", kind=kind, stop=str(msg.stop_reason), **tag)
        return None

    # ── build: the tool loop ─────────────────────────────────────────────────

    async def build(self, prompt: str, on_candidate: OnCandidate, tag: dict[str, Any]) -> dict[str, Any]:
        task_id = tag.get("task", "t")
        workdir = self.scratch_root / task_id
        workdir.mkdir(parents=True, exist_ok=True)
        self.problem.workspace(workdir)
        tools = build_tools(self.problem)
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        evals_left = self.limits.max_evals
        scratch_left = self.limits.max_scratch
        evaluated: dict[str, str] = {}  # artifact text -> candidate id
        submitted: tuple[str, str] | None = None
        state = BetaFallbackState()
        stop = "max_turns"
        turns = 0
        for turns in range(1, self.limits.max_turns + 1):
            msg = await self.llm.call(
                system=self.system, messages=messages, tools=tools,
                model=self.routing.model("build"), effort=self.routing.effort("build"),
                max_tokens=64000, fallback_state=state, tag={**tag, "kind": "build", "turn": turns},
            )
            if str(msg.stop_reason) != "tool_use":
                stop = str(msg.stop_reason)
                break
            messages.append({"role": "assistant", "content": msg.content})
            results: list[dict[str, Any]] = []
            for block in msg.content:
                if getattr(block, "type", "") != "tool_use":
                    continue
                text, is_error = await self._tool(block.name, block.input, workdir, evaluated,
                                                  on_candidate, evals_left, scratch_left)
                if block.name == "evaluate" and not is_error:
                    evals_left -= 1
                elif block.name in ("run_python", "bash") and not is_error:
                    scratch_left -= 1
                elif block.name == "submit" and not is_error:
                    submitted = (str(block.input.get("artifact", "")), str(block.input.get("summary", "")))
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": text,
                                **({"is_error": True} if is_error else {})})
            if submitted is None and evals_left <= 0:
                results.append({"type": "text", "text": "You have no evaluations left. Call submit now "
                                "with your best evaluated artifact and a summary."})
            messages.append({"role": "user", "content": results})
            if submitted is not None:
                stop = "submitted"
                break
        summary = ""
        final_id = None
        if submitted is not None:
            artifact, summary = submitted
            final_id = evaluated.get(artifact)
            if final_id is None and artifact.strip() and self.budget.candidates_left():
                result = await self.problem.evaluate(artifact)
                final_id = await on_candidate(artifact, result, summary)
        shutil.rmtree(workdir, ignore_errors=True)
        return {"stop": stop, "turns": turns, "summary": summary, "final": final_id,
                "candidates": list(evaluated.values())}

    async def _tool(self, name: str, inp: dict[str, Any], workdir: Path, evaluated: dict[str, str],
                    on_candidate: OnCandidate, evals_left: int, scratch_left: int) -> tuple[str, bool]:
        if name == "evaluate":
            artifact = str(inp.get("artifact", ""))
            if not artifact.strip():
                return "Error: empty artifact.", True
            if artifact in evaluated:
                return f"Already evaluated as {evaluated[artifact]}; change something first.", True
            if evals_left <= 0 or not self.budget.candidates_left():
                return "No evaluations left. Call submit.", True
            result = await self.problem.evaluate(artifact)
            cand_id = await on_candidate(artifact, result, "")
            evaluated[artifact] = cand_id
            return json.dumps({"candidate": cand_id, "valid": result.valid,
                               "score": round(result.score, 9), "feedback": result.feedback[:3000],
                               "evaluations_left": evals_left - 1}), False
        if name in ("run_python", "bash"):
            if scratch_left <= 0:
                return "No scratch runs left.", True
            if name == "run_python":
                code = str(inp.get("code", ""))
                (workdir / "scratch.py").write_text(code, encoding="utf-8")
                res = await sandbox.run([sandbox.PYTHON, "-I", "scratch.py"], cwd=workdir,
                                        timeout_s=self.limits.scratch_timeout_s, isolated=True)
            else:
                res = await sandbox.run(["/bin/sh", "-c", str(inp.get("command", ""))], cwd=workdir,
                                        timeout_s=self.limits.scratch_timeout_s, env=self.scratch_env)
            head = "timed out\n" if res.timed_out else f"exit {res.returncode}\n"
            out = f"{head}stdout:\n{sandbox.tail(res.stdout, 4000)}\nstderr:\n{sandbox.tail(res.stderr, 2000)}"
            return out, False
        if name == "submit":
            if not str(inp.get("artifact", "")).strip():
                return "Error: empty artifact.", True
            return "Submitted.", False
        return f"Unknown tool {name}.", True
