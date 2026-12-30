"""Swarm configuration: a TOML file, command-line flags, or both (flags win).

    swarm init > swarm.toml          # commented template
    swarm run --config swarm.toml    # run it
    swarm run --config swarm.toml --layout islands --agents 9 --dry-run   # override, inspect

The file speaks in a few plain terms: a `layout` (how agents are arranged), how many `agents`,
how stages are allocated, and the problem, budget and model. Everything else has a default.
"""

from __future__ import annotations

import difflib
import tomllib
from pathlib import Path
from typing import Any

from .engine import LAYOUTS, RunConfig
from .stages import ALLOCATIONS, DEFAULT_SHARES, STAGES

LAYOUT_HELP = {
    "single": "one agent works through every stage itself",
    "flat": "all agents share one board (default: the simplest layout that iterates)",
    "islands": "agents split into isolated groups, each with its own board and angle of attack",
    "swarm": "islands plus a coordinator that shares lessons between groups, moves agents to the "
             "group that is improving and restarts stalled groups",
    "best-of-n": "agents each write one solution independently; keep the best (baseline)",
}

# TOML layout: section -> {key in file: key in the flat spec}. Top-level keys use section "".
SCHEMA: dict[str, dict[str, str]] = {
    "": {"problem": "problem", "budget": "budget", "model": "model", "seed": "seed",
         "name": "name", "out": "out", "candidates": "candidates", "target": "target",
         "max_wall": "max_wall", "concurrency": "concurrency"},
    "team": {"layout": "layout", "agents": "agents", "groups": "groups"},
    "stages": {"allocation": "stages", "shares": "shares"},
    "swarm": {"migrate": "migrate", "epoch": "epoch", "reset_after": "reset_after"},
    "build": {"max_evals": "max_evals", "max_scratch": "max_scratch", "max_turns": "max_turns",
              "mode_window": "mode_window"},
}
TABLES = {"models": "models", "effort": "effort"}  # free-form stage -> value tables
MIGRATE = ("lessons", "lessons+best")


def _unknown(key: str, valid: list[str], where: str) -> ValueError:
    near = difflib.get_close_matches(key, valid, n=1)
    hint = f" (did you mean {near[0]!r}?)" if near else ""
    return ValueError(f"unknown key {key!r} in {where}{hint}; valid keys: {', '.join(sorted(valid))}")


def load_file(path: str | Path) -> dict[str, Any]:
    """Read a TOML config into a flat spec dict (keys as in SCHEMA's values)."""
    data = tomllib.loads(Path(path).read_text())
    spec: dict[str, Any] = {}
    for key, value in data.items():
        if key in SCHEMA[""]:
            spec[SCHEMA[""][key]] = value
        elif key in TABLES:
            if not isinstance(value, dict):
                raise ValueError(f"[{key}] must be a table of stage = value")
            spec[TABLES[key]] = dict(value)
        elif key in SCHEMA and isinstance(value, dict):
            for sub, v in value.items():
                if sub not in SCHEMA[key]:
                    raise _unknown(sub, list(SCHEMA[key]), f"[{key}]")
                spec[SCHEMA[key][sub]] = v
        else:
            raise _unknown(key, list(SCHEMA[""]) + list(SCHEMA)[1:] + list(TABLES), path.__str__())
    # A relative problem file is looked up next to the config first, then in the current directory.
    prob = spec.get("problem")
    if isinstance(prob, str) and prob.endswith(".py") and not Path(prob).is_absolute():
        beside = Path(path).parent / prob
        if beside.exists() and not Path(prob).exists():
            spec["problem"] = str(beside)
    return spec


def resolve(spec: dict[str, Any]) -> RunConfig:
    """Turn a flat spec (from a file and/or flags) into a RunConfig, with clear errors."""
    if not spec.get("problem"):
        raise ValueError("no problem given (set `problem = ...` in the file or pass --problem)")
    layout = spec.get("layout") or spec.get("arm") or "flat"
    if layout == "bon":
        layout = "best-of-n"
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout {layout!r}; choose one of: "
                         + "; ".join(f"{k} ({v})" for k, v in LAYOUT_HELP.items()))
    if spec.get("islands") is not None or spec.get("slots") is not None:  # legacy flags
        islands, slots = spec.get("islands") or 3, spec.get("slots") or 2
    else:
        # 4 for one board: the team size Study 2 tested (docs/study2.md); 6 = 3 groups of 2 otherwise
        agents = int(spec.get("agents") or (6 if layout in ("islands", "swarm") else 4))
        if layout in ("islands", "swarm"):
            groups = int(spec.get("groups") or 3)
            if groups < 2 or agents < groups or agents % groups:
                raise ValueError(f"layout {layout}: agents ({agents}) must be a multiple of groups "
                                 f"({groups}), with at least 2 groups")
            islands, slots = groups, agents // groups
        else:
            islands, slots = 1, (1 if layout == "single" else agents)
    allocation = spec.get("stages") or "rules"
    if allocation not in ALLOCATIONS:
        raise ValueError(f"unknown stage allocation {allocation!r}; choose one of "
                         f"{', '.join(ALLOCATIONS)}")
    shares = spec.get("shares")
    if isinstance(shares, str):
        shares = parse_kv(shares, float)
    if shares is not None and allocation == "rules":
        allocation = "fixed"  # giving shares implies using them
    migrate = spec.get("migrate")
    if spec.get("no_migrant"):
        migrate = "lessons"
    if migrate is not None and migrate not in MIGRATE:
        raise ValueError(f"unknown migrate {migrate!r}; choose one of {', '.join(MIGRATE)}")
    for kind_map in ("models", "effort"):
        for k in (spec.get(kind_map) or {}):
            if k not in STAGES + ("frame", "consolidate", "assess"):
                raise ValueError(f"[{kind_map}] {k!r}: not a stage; stages are "
                                 f"{', '.join(STAGES)} (plus frame, consolidate, assess)")
    kw: dict[str, Any] = dict(
        problem=spec["problem"], arm=layout, islands=islands, slots_per_island=slots,
        allocation=allocation, shares=shares, migrate_elite=(migrate != "lessons"),
        models=dict(spec.get("models") or {}), efforts=dict(spec.get("effort") or {}),
    )
    simple = {"budget": "budget_usd", "model": "model", "seed": "seed", "name": "name",
              "out": "out_root", "candidates": "candidate_cap", "target": "target",
              "max_wall": "max_wall_s", "concurrency": "concurrency", "epoch": "epoch_builds_per_island",
              "reset_after": "reset_after", "max_evals": "max_evals", "max_scratch": "max_scratch",
              "max_turns": "max_turns", "mode_window": "mode_window", "mock": "mock"}
    for k, field_name in simple.items():
        if spec.get(k) is not None:
            kw[field_name] = spec[k]
    return RunConfig(**kw)


def parse_kv(text: str | list[str] | None, cast=str) -> dict[str, Any]:
    """'a=1,b=2' or ['a=1', 'b=2'] -> {'a': cast('1'), 'b': cast('2')}."""
    if not text:
        return {}
    items = text if isinstance(text, list) else [text]
    out: dict[str, Any] = {}
    for item in items:
        for part in item.split(","):
            if part.strip():
                k, _, v = part.partition("=")
                if not v:
                    raise ValueError(f"expected key=value, got {part!r}")
                out[k.strip()] = cast(v.strip())
    return out


def describe(cfg: RunConfig) -> str:
    """The resolved configuration in plain words."""
    n = cfg.islands * cfg.slots_per_island
    if cfg.arm == "single":
        team = "1 agent works through every stage itself."
    elif cfg.arm == "flat":
        team = f"{n} agents share one board; each free agent takes whichever stage is needed next."
    elif cfg.arm == "bon":
        team = (f"{n} agents each write one solution from scratch, independently; the best is kept "
                "(baseline: no shared board, no iteration).")
    else:
        team = (f"{n} agents in {cfg.islands} groups of {cfg.slots_per_island}; each group has its "
                "own board and its own angle of attack.")
        if cfg.arm == "islands":
            team += " Groups never share anything."
        else:
            team += (f" Every {cfg.epoch_builds_per_island} builds per group a coordinator distils "
                     "each group's lessons, passes them"
                     + (" and the group's best result" if cfg.migrate_elite else "")
                     + " to the next group, moves an agent towards the group that is improving, and "
                     f"restarts a group stalled for {cfg.reset_after} rounds with a new angle.")
    if cfg.arm == "bon":
        stages = "Stages: build only."
    elif cfg.allocation == "rules":
        stages = ("Stages (rules): research once, keep 2 strategies open, review about one strong "
                  "candidate per 3 builds, otherwise build.")
    else:
        s = cfg.shares or DEFAULT_SHARES
        pct = ", ".join(f"{k} {s[k]:.0%}" for k in STAGES)
        stages = (f"Stages (fixed): target share of tasks {pct}." if cfg.allocation == "fixed" else
                  "Stages (adaptive): one model call rates how much this problem needs each stage "
                  "and sets starting shares; while the search stalls, research and strategy get "
                  "more agents; while builds keep failing, review does.")
    routes = "".join(f", {k}: {m}" for k, m in cfg.models.items())
    return (f"Layout: {cfg.arm if cfg.arm != 'bon' else 'best-of-n'}. {team}\n{stages}\n"
            f"Problem {cfg.problem}, budget ${cfg.budget_usd:g}, model {cfg.model}{routes}, "
            f"seed {cfg.seed}. Output: {cfg.out_root}/{cfg.name or '<auto>'}.")


TEMPLATE = """\
# Swarm Refactory configuration. Run with:  swarm run --config {name}
# Any flag on the command line overrides the file, e.g. --budget 2 --layout islands --dry-run

problem = "c2"                  # `swarm problems`, or your own file: "my_problem.py"
budget = 0.80                   # dollars for the whole run
model = "claude-haiku-5-5"      # or claude-opus-5-5 (default if omitted)
seed = 0

[team]
layout = "{layout}"
#   single     one agent works through every stage itself
#   flat       all agents share one board (default; no layout has been shown to beat it)
#   islands    isolated groups, each with its own board and angle of attack
#   swarm      islands + a coordinator that shares lessons and restarts stalled groups
#   best-of-n  independent one-shot solutions, keep the best (baseline)
agents = 4                      # the size Study 2 tested; islands / swarm default to 6
groups = 3                      # islands / swarm only; agents must be a multiple

[stages]
allocation = "rules"            # rules | fixed | adaptive
# shares = {{ research = 0.05, strategize = 0.10, build = 0.70, review = 0.15 }}   # fixed

# [swarm]                       # swarm layout only
# migrate = "lessons+best"      # or "lessons"
# epoch = 4                     # builds per group between coordinator rounds
# reset_after = 3               # stalled rounds before a group restarts

# [models]                      # per-stage model, e.g. a stronger reviewer
# review = "claude-opus-5-5"
# [effort]                      # per-stage effort: low | medium | high | xhigh | max
# build = "high"
"""
