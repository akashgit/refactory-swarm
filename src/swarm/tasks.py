"""Task types: Refactory's stages as tasks any agent can take.

research, strategize, build and review run on an island; frame and consolidate run in the global
layer. Each task is a fresh bounded session built from a slice of the board, so no agent carries a
growing context.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .board import Board, Candidate, Strategy, new_id

SYSTEM = """\
You are one agent in a swarm of identical agents working on a hard problem. The swarm is
organized in islands; each island shares a board of notes, strategies, candidates and reviews.
You get one task at a time together with a slice of your island's board. Do that task well and
stop; other agents handle the other tasks. Write for the builders who will act on your output:
be concrete, specific and terse.

{brief}
"""


@dataclass
class TaskSpec:
    kind: str  # research | strategize | build | review | frame | consolidate | reframe
    island: int | None = None
    mode: str | None = None  # build: new | refine | crossover | bon
    strategy: Strategy | None = None
    parents: list[Candidate] = field(default_factory=list)
    target: Candidate | None = None
    id: str = field(default_factory=lambda: new_id("t"))


@dataclass
class IslandView:
    """What an island shows its agents."""

    index: int
    framing: str
    board: Board
    show_notes: bool = True


def _code(lang: str, text: str) -> str:
    return f"```{lang}\n{text}\n```"


def _framing(view: IslandView) -> str:
    return view.framing or "(no particular framing: attack the problem however you judge best)"


# ── schemas ────────────────────────────────────────────────────────────────

def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


STR = {"type": "string"}
STRS = {"type": "array", "items": STR}

RESEARCH_SCHEMA = _obj({"notes": {"type": "array", "items": _obj({"title": STR, "body": STR})}})
STRATEGY_SCHEMA = _obj({"title": STR, "approach": STR, "rationale": STR, "differs_from": STR})
REVIEW_SCHEMA = _obj({"diagnosis": STR, "keep": STR, "next_steps": STRS})
RATING = {"type": "integer", "enum": [0, 1, 2, 3]}
ASSESS_SCHEMA = _obj({"research": RATING, "strategize": RATING, "build": RATING, "review": RATING,
                      "rationale": STR})
FRAME_SCHEMA = _obj({"framings": {"type": "array", "items": _obj({"title": STR, "description": STR})}})
CONSOLIDATE_SCHEMA = _obj({
    "state_of_search": STR,
    "islands": {"type": "array", "items": _obj({
        "island": {"type": "integer"}, "lessons": STRS, "dead_ends": STRS, "next_directions": STRS,
    })},
})

# ── island tasks ───────────────────────────────────────────────────────────


def research_prompt(view: IslandView) -> str:
    return f"""\
TASK: RESEARCH

Island framing: {_framing(view)}

Notes already on the board:
{view.board.render_notes()}

Write 3-6 new insight notes that will help builders on this island. Useful kinds of notes: known
results and best constructions from the literature (with numbers where you know them), structure of
the problem, effective search/optimization techniques and their parameters, how the grader behaves
and what trips it, implementation pitfalls. Do not repeat existing notes. Mark anything you are
unsure of as uncertain. Each body at most ~120 words.
"""


def strategize_prompt(view: IslandView) -> str:
    return f"""\
TASK: STRATEGIZE

Island framing: {_framing(view)}

Notes:
{view.board.render_notes()}

Strategies already on this island's board (with outcomes):
{view.board.render_strategies()}

Current best candidates on this island:
{view.board.render_leaderboard()}

Propose ONE new strategy that a builder can implement in a single session. It must be
meaningfully different from the strategies above (a different idea, not a parameter tweak), fit the
island framing, and have a real chance of beating the island's best. `approach` should be concrete
steps (algorithm, key parameters, how to verify), at most ~200 words.
"""


def review_prompt(view: IslandView, problem_lang: str, cand: Candidate) -> str:
    return f"""\
TASK: REVIEW

Island framing: {_framing(view)}

Candidate {cand.id} (score {cand.score:.6f}; island best {view.board.best_score():.6f}).
Grader feedback: {cand.feedback[:1500]}
Author's summary: {cand.summary or '(none)'}

{_code(problem_lang, cand.artifact)}

Review it as a demanding expert. `diagnosis`: what limits its score (be specific: which part of
the method, which parameter, which failure). `keep`: what is good and must be preserved.
`next_steps`: 2-5 concrete changes, most promising first, each one a builder can try in one session.
"""


def build_prompt(view: IslandView, task: TaskSpec, problem: Any, max_evals: int,
                 max_scratch: int) -> str:
    lang = problem.artifact_language
    parts = [f"TASK: BUILD ({task.mode})", ""]
    if task.mode != "bon":
        parts += [f"Island framing: {_framing(view)}", ""]
        if view.show_notes:
            parts += ["Island notes:", view.board.render_notes(), ""]
    best = view.board.best_score()
    if task.mode in ("new", "bon"):
        if task.strategy is not None:
            s = task.strategy
            parts += [f"Strategy to implement ({s.id}): {s.title}", f"Approach: {s.approach}",
                      f"Rationale: {s.rationale}", ""]
        parts += [f"Starting point (the seed artifact, score {_seed_score(view):.6f}):",
                  _code(lang, problem.seed), ""]
        if task.mode == "new":
            parts += ["Start a new line of attack from this strategy; do not just tweak the seed.", ""]
    elif task.mode == "refine":
        p = task.parents[0]
        parts += [f"Parent candidate {p.id} (score {p.score:.6f}). Grader feedback: {p.feedback[:1200]}",
                  f"Author's summary: {p.summary or '(none)'}", _code(lang, p.artifact), ""]
        review = view.board.review_of(p.id)
        if review:
            steps = "\n".join(f"  {i + 1}. {s}" for i, s in enumerate(review.next_steps))
            parts += [f"Review of {p.id}:", f"Diagnosis: {review.diagnosis}",
                      f"Keep: {review.keep}",
                      f"Next steps:\n{steps}", ""]
        parts += ["Improve this candidate. Keep what works; change what limits it.", ""]
    elif task.mode == "crossover":
        a, b = task.parents[0], task.parents[1]
        parts += [f"Parent A {a.id} (score {a.score:.6f}): {a.summary or a.feedback[:300]}",
                  _code(lang, a.artifact), "",
                  f"Parent B {b.id} (score {b.score:.6f}, origin {b.origin}): {b.summary or b.feedback[:300]}",
                  _code(lang, b.artifact), "",
                  "Combine the strengths of A and B into one candidate that beats both.", ""]
    if task.mode != "bon":
        parts += [f"Island best score so far: {best:.6f}. Your goal is a candidate that scores higher.", ""]
    scratch = ("run_python(code): run a Python snippet in your private scratch directory "
               "(numpy/scipy available, 60 s limit; not graded)"
               if problem.scratch_tool == "python" else
               "bash(command): run a shell command in your private scratch directory (60 s limit; "
               "not graded). The visible example items are in ./examples/")
    parts += [
        "Tools:",
        f"- evaluate(artifact): grade a complete {problem.artifact_name}; returns score and feedback. "
        f"You have {max_evals} evaluations and each counts against the swarm's budget.",
        f"- {scratch}. You have {max_scratch} calls.",
        "- submit(artifact, summary): finish with your best artifact and a 1-3 sentence summary of "
        "what it does and what you learned (other agents read it).",
        "Always pass the complete artifact text, never a diff or placeholder. Evaluate before you "
        "submit. Submit when your evaluations are used up or you are done.",
    ]
    return "\n".join(parts)


def _seed_score(view: IslandView) -> float:
    seeds = [c for c in view.board.candidates if c.origin == "seed"]
    return seeds[0].score if seeds else 0.0


def build_tools(problem: Any) -> list[dict[str, Any]]:
    art = {"type": "string", "description": f"the complete {problem.artifact_name}"}
    tools: list[dict[str, Any]] = [
        {"name": "evaluate", "description": f"Grade a complete {problem.artifact_name}.",
         "strict": True, "input_schema": _obj({"artifact": art})},
        {"name": "submit", "description": "Finish the task with your best artifact.",
         "strict": True, "input_schema": _obj({"artifact": art, "summary": STR})},
    ]
    if problem.scratch_tool == "python":
        tools.append({"name": "run_python", "description": "Run Python code in a scratch directory.",
                      "strict": True, "input_schema": _obj({"code": STR})})
    else:
        tools.append({"name": "bash", "description": "Run a shell command in a scratch directory.",
                      "strict": True, "input_schema": _obj({"command": STR})})
    return tools


# ── global tasks ───────────────────────────────────────────────────────────


def assess_prompt() -> str:
    return """\
TASK: ASSESS

A team of identical agents will work on this problem. Each free agent takes one of four stages:
- research: gather known results, best constructions, techniques and pitfalls into notes;
- strategize: propose a genuinely different approach for builders to try;
- build: implement, run and evaluate a candidate (this is where results come from);
- review: diagnose a strong candidate and say what to fix or try next.

Rate how much THIS problem needs each stage, 0-3 (0 = barely, 1 = a little, 2 = normal,
3 = critical). Consider: is there literature with known constructions or bounds worth looking up?
How many truly different approaches are plausible? How hard is a correct, fast implementation? How
subtle are failures, and how much would a diagnosis help the next attempt? Give a one-paragraph
rationale.
"""


def frame_prompt(k: int, avoid: str = "") -> str:
    extra = f"\nAngles already used (do not repeat them):\n{avoid}\n" if avoid else ""
    return f"""\
TASK: FRAME

Propose {k} genuinely different angles of attack on this problem, one per island of the swarm.
Each island's agents will research, strategize and build within their angle, so the angles should
lead to different families of solutions (different mathematical ideas, algorithms or designs), not
variations in effort or parameters. Each description: 2-4 sentences.{extra}
"""


def consolidate_prompt(islands: list[dict[str, Any]], lang: str) -> str:
    blocks = []
    for isl in islands:
        best = isl["best"]
        code = _code(lang, best.artifact[:6000]) if best else "(none)"
        blocks.append(
            f"### Island {isl['index']}\nFraming: {isl['framing']}\n"
            f"Best score: {best.score if best else 0:.6f}\n"
            f"Strategies:\n{isl['board'].render_strategies()}\n"
            f"Leaderboard:\n{isl['board'].render_leaderboard()}\n"
            f"Recent review diagnoses:\n{isl['reviews'] or '(none)'}\n"
            f"Best artifact:\n{code}\n"
        )
    return f"""\
TASK: CONSOLIDATE

You are the global consolidator. Below is the state of every island. For each island, distill what
its work has taught: `lessons` (what works and why, with numbers), `dead_ends` (what failed and
why), `next_directions` (the most promising next moves for that island). These lessons will be
passed to other islands, so make them self-contained and transferable. `state_of_search`: a short
overall summary.

{chr(10).join(blocks)}
"""
