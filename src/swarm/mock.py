"""A model-free agent for testing the engine's plumbing (`--mock`).

Structured tasks return canned, schema-shaped data. A build re-evaluates its parent (or the seed)
for real and reports it, so islands, migration, allocation and resets all get exercised.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .agent import Agent, OnCandidate


class MockAgent(Agent):
    async def structured(self, kind: str, prompt: str, schema: dict[str, Any],
                         tag: dict[str, Any]) -> dict[str, Any] | None:
        self.llm.on_call and self.llm.on_call(_rec(kind, tag, 0.01))
        r = random.random()
        if kind == "research":
            return {"notes": [{"title": f"note {r:.3f}", "body": "mock insight"}]}
        if kind == "strategize":
            return {"title": f"strategy {r:.3f}", "approach": "mock approach",
                    "rationale": "mock", "differs_from": "everything"}
        if kind == "review":
            return {"diagnosis": "mock diagnosis", "keep": "mock", "next_steps": ["a", "b"]}
        if kind == "assess":
            return {"research": random.randint(0, 3), "strategize": random.randint(0, 3),
                    "build": random.randint(1, 3), "review": random.randint(0, 3),
                    "rationale": "mock"}
        if kind == "frame":
            k = int(re.search(r"Propose (\d+)", prompt).group(1))
            return {"framings": [{"title": f"angle {i}", "description": "mock"} for i in range(k)]}
        if kind == "consolidate":
            ids = [int(x) for x in re.findall(r"### Island (\d+)", prompt)]
            return {"state_of_search": "mock state", "islands": [
                {"island": i, "lessons": ["l"], "dead_ends": ["d"], "next_directions": ["n"]}
                for i in ids]}
        return None

    async def build(self, prompt: str, on_candidate: OnCandidate, tag: dict[str, Any]) -> dict[str, Any]:
        self.llm.on_call and self.llm.on_call(_rec("build", tag, 0.05))
        m = re.findall(r"```\w*\n(.*?)\n```", prompt, re.S)
        artifact = m[0] if m else self.problem.seed
        artifact = artifact + f"\n# mock variant {random.random():.6f}\n"
        result = await self.problem.evaluate(artifact)
        result.score *= 1.0 + random.random() * 0.05
        cid = await on_candidate(artifact, result, "mock summary")
        return {"stop": "submitted", "turns": 1, "summary": "mock summary", "final": cid,
                "candidates": [cid]}


def _rec(kind: str, tag: dict[str, Any], cost: float):
    from .llm import CallRecord

    return CallRecord("mock", cost, {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0},
                      "end_turn", {**tag, "kind": kind})
