"""Problems defined in your own Python file: `swarm run --problem my_problem.py`.

A problem file is a plain Python module. `swarm init problem` prints a commented template and
`swarm check my_problem.py` grades the seed without any model calls.

Required:
    BRIEF: str    the problem statement every agent sees: what to produce and how it is scored
    SEED: str     a starting program that the grader accepts (a poor score is fine)
    one grader, either
        score(output: dict) -> float | (float, str) | None
            The framework writes the candidate to program.py, runs its `main()` in a separate
            Python process with a timeout, and passes you the dict it returns.
        evaluate(program: str) -> float | (float, str) | None   (may be async)
            You get the program's source and grade it however you like (run tests, time it, ...).
            It runs inside the swarm's own process, so run candidate code in a subprocess with a
            timeout yourself.
    Higher scores are better. Return None (or raise) for an invalid candidate; the second tuple
    element is feedback the agents read, so make it informative.

Optional:
    NAME: str             default: the file name without .py
    TIMEOUT_S: int        seconds a candidate may run (default 60)
    BEST: float           best known score, shown to agents as a reference
    SCALE: str            "linear" (default) or "log": how analysis scripts measure progress
                          toward BEST (use "log" for multiplicative scores such as speedups)
    FILES: dict[str, str | bytes] files placed next to program.py when it runs and in each agent's scratch
                          directory (input data, instances, ...)
    validate(program) / test(program): hidden graders with the same return convention as
        evaluate. validate is used to pick the final answer among the top candidates (guards
        against overfitting a visible score); test is only reported.
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import math
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from .. import sandbox
from ..problem import EvalResult

RUNNER = Path(__file__).with_name("_runner.py")

SCORE_CONTRACT = """\
## Artifact contract

Your artifact is a single Python 3.12 file `program.py` that defines `main()` and returns a
JSON-serialisable dict, as described above. It may use the standard library, numpy and scipy.
It must be deterministic (seed any randomness) and finish within {limit} seconds on a single CPU
core. No network access.{files} The grader runs `main()` and scores the returned dict; higher
scores are better.{best}
"""

EVALUATE_CONTRACT = """\
## Artifact contract

Your artifact is a single file `program.py`, as described above. It is graded by this problem's
evaluator within about {limit} seconds; higher scores are better.{best}
"""


def is_problem_file(name: str) -> bool:
    return name.endswith(".py")


def _module(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"swarm_user_problem_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot import problem file {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _result(value: Any) -> EvalResult:
    """Normalise a grader's return value: number, (number, feedback), None or EvalResult."""
    if isinstance(value, EvalResult):
        return value
    if value is None:
        return EvalResult(0.0, False, "invalid (the grader returned None)")
    feedback = ""
    if isinstance(value, tuple):
        if len(value) != 2:
            raise ValueError(f"grader returned a {len(value)}-tuple; expected (score, feedback)")
        value, feedback = value
        if value is None:
            return EvalResult(0.0, False, str(feedback) or "invalid")
    score = float(value)
    if math.isnan(score) or math.isinf(score):
        return EvalResult(0.0, False, f"invalid score {score}. {feedback}".strip())
    return EvalResult(score, True, str(feedback) or f"score {score:.6g}")


async def _call(fn: Callable[[str], Any], program: str) -> EvalResult:
    try:
        if inspect.iscoroutinefunction(fn):
            value = await fn(program)
        else:
            value = await asyncio.to_thread(fn, program)
        return _result(value)
    except Exception as exc:  # a bad candidate must not crash the run
        return EvalResult(0.0, False, f"grader error: {type(exc).__name__}: {exc}")


class FileProblem:
    artifact_name = "program.py"
    artifact_language = "python"
    scratch_tool = "python"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        if not self.path.exists():
            raise ValueError(f"problem file {path} does not exist")
        m = _module(self.path)
        missing = [k for k in ("BRIEF", "SEED") if not isinstance(getattr(m, k, None), str)]
        if missing:
            raise ValueError(f"{path}: missing {' and '.join(missing)} (strings); "
                             "see `swarm init problem`")
        self._score = getattr(m, "score", None)
        self._evaluate = getattr(m, "evaluate", None)
        if (self._score is None) == (self._evaluate is None):
            raise ValueError(f"{path}: define exactly one grader, score(output) or evaluate(program)")
        self.name = str(getattr(m, "NAME", self.path.stem))
        self.seed = m.SEED
        self.eval_timeout_s = int(getattr(m, "TIMEOUT_S", 60))
        self.best = getattr(m, "BEST", None)
        self.scale = str(getattr(m, "SCALE", "linear"))
        if self.scale not in ("linear", "log"):
            raise ValueError(f"{path}: SCALE must be 'linear' or 'log'")
        self.files: dict[str, str | bytes] = dict(getattr(m, "FILES", {}) or {})
        self._validate = getattr(m, "validate", None)
        self._test = getattr(m, "test", None)
        self.has_holdout = self._validate is not None
        best = f" The best known score is {self.best}." if self.best is not None else ""
        if self._score is not None:
            files = (" Files in the working directory you may read: "
                     + ", ".join(f"`{f}`" for f in sorted(self.files)) + "." if self.files else "")
            contract = SCORE_CONTRACT.format(limit=self.eval_timeout_s, files=files, best=best)
        else:
            contract = EVALUATE_CONTRACT.format(limit=self.eval_timeout_s, best=best)
        self.brief = f"# Problem: {self.name}\n\n{m.BRIEF.strip()}\n\n{contract}"

    async def evaluate(self, artifact: str) -> EvalResult:
        if self._evaluate is not None:
            return await _call(self._evaluate, artifact)
        with tempfile.TemporaryDirectory(prefix=f"swarm-{self.name}-") as tmp:
            root = Path(tmp)
            _write_files(root, self.files)
            (root / "program.py").write_text(artifact, encoding="utf-8")
            res = await sandbox.run(
                [sandbox.PYTHON, "-I", str(RUNNER), "program.py", "out.json"],
                cwd=root, timeout_s=self.eval_timeout_s + 15, isolated=True,
            )
            if res.timed_out:
                return EvalResult(0.0, False, f"timed out after {self.eval_timeout_s + 15}s")
            if res.returncode != 0:
                return EvalResult(0.0, False, f"program failed (exit {res.returncode}): "
                                              f"{sandbox.tail(res.stderr, 1200)}")
            try:
                output = json.loads((root / "out.json").read_text())
            except (OSError, json.JSONDecodeError) as exc:
                return EvalResult(0.0, False, f"main() returned nothing readable: {exc}")
        try:
            return _result(self._score(output))
        except Exception as exc:
            return EvalResult(0.0, False, f"grader error: {type(exc).__name__}: {exc}")

    async def validate(self, artifact: str) -> EvalResult | None:
        return await _call(self._validate, artifact) if self._validate else None

    async def test(self, artifact: str) -> EvalResult | None:
        return await _call(self._test, artifact) if self._test else None

    def workspace(self, root: Path) -> None:
        _write_files(root, self.files)
        (root / "README.txt").write_text(
            "Scratch space. program.py written here by run_python is not graded; use evaluate.\n"
        )


TEMPLATE = '''\
"""My problem for Swarm Refactory. Check it with `swarm check my_problem.py`, run it with
`swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5`."""

NAME = "my_problem"
TIMEOUT_S = 60          # seconds a candidate program may run
# BEST = 1.0            # optional: best known score, shown to the agents

BRIEF = """\\
Describe the task fully: what main() must return, the constraints, and how it is scored.
Example: place 30 points in the unit square so that the smallest distance between any two is as
large as possible. main() returns {"points": [[x, y], ...]} with 30 points, 0 <= x, y <= 1.
Score: the smallest pairwise distance (higher is better).
"""

SEED = """\\
def main():
    return {"points": [[i / 29, (i * 7 % 30) / 29] for i in range(30)]}
"""


def score(output):
    """Grade the dict returned by main(). Return a number, (number, feedback), or None if invalid."""
    pts = output.get("points")
    if not isinstance(pts, list) or len(pts) != 30:
        return None, "need exactly 30 points"
    if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in pts):
        return None, "every point must lie in the unit square"
    d = min(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
            for i, a in enumerate(pts) for b in pts[i + 1:])
    return d, f"min distance {d:.6f}"


# Alternative grader with full control (define this instead of score):
# def evaluate(program: str):
#     """Gets program.py's source. Run it in a subprocess with a timeout; return a score."""
'''


def _write_files(root: Path, files: dict[str, str | bytes]) -> None:
    for name, data in files.items():
        if isinstance(data, bytes):
            (root / name).write_bytes(data)
        else:
            (root / name).write_text(data, encoding="utf-8")
