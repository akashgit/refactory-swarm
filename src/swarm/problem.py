"""What the swarm works on: a brief, a seed artifact and graders.

A problem has a local grader the agents can call (`evaluate`), and optionally hidden graders only
the global layer sees: `validate` (used during the run for selection) and `test` (reported only).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass
class EvalResult:
    score: float
    valid: bool
    feedback: str
    details: dict[str, Any] = field(default_factory=dict)


class Problem(Protocol):
    name: str
    brief: str  # full statement shown to every agent
    artifact_name: str  # e.g. "program.py" or "build.sh"
    artifact_language: str  # e.g. "python" or "sh"
    seed: str  # seed artifact
    scratch_tool: str  # "python" or "bash"
    has_holdout: bool
    eval_timeout_s: int

    async def evaluate(self, artifact: str) -> EvalResult: ...

    async def validate(self, artifact: str) -> EvalResult | None: ...

    async def test(self, artifact: str) -> EvalResult | None: ...

    def workspace(self, root: Path) -> None:
        """Populate an agent's scratch directory with files it may read (e.g. train items)."""
        ...


def get_problem(name: str) -> Problem:
    """A built-in problem by name (`swarm problems`), or your own problem file (`*.py`)."""
    from .problems import math_tasks
    from .problems.custom import FileProblem, is_problem_file

    if is_problem_file(name):
        return FileProblem(name)
    if name in math_tasks.PROBLEMS:
        return math_tasks.PROBLEMS[name]()
    if name in ("java_build", "java_build_hard", "java_build_mixed"):
        from .problems.java_build import JavaBuildProblem

        return JavaBuildProblem(hard=name == "java_build_hard", mixed=name == "java_build_mixed")
    raise KeyError(f"unknown problem {name!r}")
