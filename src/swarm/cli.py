"""Command line: `swarm init`, `swarm check`, `swarm run`, `swarm problems`, `swarm report`,
`swarm compare`."""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from . import report
from .config import LAYOUT_HELP, TEMPLATE, describe, load_file, parse_kv, resolve
from .engine import run
from .problem import get_problem
from .problems.custom import TEMPLATE as PROBLEM_TEMPLATE
from .problems.custom import is_problem_file
from .stages import ALLOCATIONS


def problem_names() -> list[str]:
    from .problems import math_tasks

    return sorted(math_tasks.PROBLEMS) + ["java_build", "java_build_hard", "java_build_mixed"]


def check(name: str) -> int:
    """Grade a problem's seed: no model calls. Exit status 0 if the seed is a valid candidate."""
    try:
        problem = get_problem(name)
    except (KeyError, ValueError, SyntaxError) as exc:
        print(f"swarm: {exc}", file=sys.stderr)
        return 2
    t0 = time.time()
    res = asyncio.run(problem.evaluate(problem.seed))
    print(f"problem   {problem.name}")
    print(f"brief     {len(problem.brief)} characters (what every agent sees first)")
    print(f"seed      {'valid' if res.valid else 'INVALID'}, score {res.score:.6g}, "
          f"graded in {time.time() - t0:.1f}s")
    print(f"feedback  {res.feedback[:500]}")
    if problem.has_holdout:
        v = asyncio.run(problem.validate(problem.seed))
        print(f"validate  {'none' if v is None else f'{v.score:.6g} ({v.feedback[:200]})'}")
    if not res.valid:
        print("The seed must be valid: fix SEED or the grader before running.", file=sys.stderr)
    return 0 if res.valid else 1


def _run_parser(sub) -> argparse.ArgumentParser:
    r = sub.add_parser(
        "run", help="run a swarm on one problem",
        description="Run a swarm. Settings come from --config FILE (see `swarm init`), then flags; "
                    "flags win. Every flag is optional except a problem (in the file or --problem).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="layouts:\n" + "\n".join(f"  {k:10} {v}" for k, v in LAYOUT_HELP.items())
               + "\n\nexamples:\n"
               "  swarm run --problem c2 --budget 1 --model claude-haiku-5-5\n"
               "  swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5\n"
               "  swarm run --config examples/swarm.toml --seed 3\n"
               "  swarm run --problem c2 --layout islands --agents 9 --groups 3 --stages adaptive --dry-run",
    )
    g = r.add_argument_group("what to run")
    g.add_argument("--config", help="TOML file (swarm init writes a template)")
    g.add_argument("--problem", help="problem name (see `swarm problems`) or your own problem file (.py)")
    g.add_argument("--budget", type=float, help="dollar budget for the run, a hard cap (required for real runs)")
    g.add_argument("--model", help="model for every stage (default claude-opus-5-5; claude-haiku-5-5 "
                                   "is ~1/50 the cost)")
    g.add_argument("--seed", type=int)
    g.add_argument("--name", help="run directory name (default: problem-layout-time)")
    g.add_argument("--out", help="parent directory for runs (default runs)")
    t = r.add_argument_group("team")
    t.add_argument("--layout", choices=list(LAYOUT_HELP), help="how agents are arranged (default flat)")
    t.add_argument("--agents", type=int, help="number of agents (default 4; islands/swarm 6; single uses 1)")
    t.add_argument("--groups", type=int, help="islands/swarm: number of groups (default 3)")
    s = r.add_argument_group("stages")
    s.add_argument("--stages", choices=ALLOCATIONS, help="stage allocation policy (default rules)")
    s.add_argument("--shares", help="fixed shares, e.g. research=0.05,strategize=0.1,build=0.7,review=0.15")
    s.add_argument("--route", action="append", help="stage=model, e.g. review=claude-opus-5-5")
    s.add_argument("--effort", action="append", help="stage=effort, e.g. build=xhigh")
    w = r.add_argument_group("swarm layout")
    w.add_argument("--migrate", choices=["lessons", "lessons+best"],
                   help="what groups pass to their neighbour (default lessons+best)")
    w.add_argument("--epoch", type=int, help="builds per group between coordinator rounds (default 4)")
    w.add_argument("--reset-after", type=int, help="stalled rounds before a group restarts (default 3)")
    x = r.add_argument_group("limits and details")
    x.add_argument("--candidates", type=int, help="stop after this many candidates")
    x.add_argument("--target", type=float, help="stop once the best score reaches this")
    x.add_argument("--max-wall", type=float, help="stop starting tasks after N seconds")
    x.add_argument("--max-evals", type=int, help="graded evaluations per build (default 3)")
    x.add_argument("--max-scratch", type=int, help="scratch runs per build (default 6)")
    x.add_argument("--mode-window", type=int, help="build-mode bandit memory; 0 = cumulative (default 6)")
    x.add_argument("--concurrency", type=int, help="max simultaneous model requests (default 12)")
    x.add_argument("--mock", action="store_true", default=None, help="no model calls (plumbing test)")
    x.add_argument("--dry-run", action="store_true", help="print the resolved configuration and exit")
    # Older spellings, kept so existing scripts run unchanged.
    x.add_argument("--arm", choices=["swarm", "flat", "single", "bon", "islands"], help=argparse.SUPPRESS)
    x.add_argument("--islands", type=int, help=argparse.SUPPRESS)
    x.add_argument("--slots", type=int, help=argparse.SUPPRESS)
    x.add_argument("--no-migrant", action="store_true", default=None, help=argparse.SUPPRESS)
    return r


def main() -> None:
    ap = argparse.ArgumentParser(prog="swarm", description="Swarm Refactory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ip = sub.add_parser("init", help="print a commented template: a run config (default) or a problem file",
                        description="swarm init > swarm.toml   |   swarm init problem > my_problem.py")
    ip.add_argument("what", nargs="?", choices=["config", "problem"], default="config")
    ip.add_argument("--layout", choices=list(LAYOUT_HELP), default="flat")
    kp = sub.add_parser("check", help="grade a problem's seed without model calls (test a problem file)")
    kp.add_argument("problem", help="problem name or problem file (.py)")
    _run_parser(sub)
    sub.add_parser("problems", help="list built-in problems (or use your own file, see `swarm init problem`)")
    rp = sub.add_parser("report", help="describe finished runs")
    rp.add_argument("runs", nargs="+")
    cp = sub.add_parser("compare", help="compare finished runs")
    cp.add_argument("runs", nargs="+")
    cp.add_argument("--at", type=float, action="append", help="dollar cutoff (repeatable)")
    a = ap.parse_args()

    if a.cmd == "init":
        if a.what == "problem":
            print(PROBLEM_TEMPLATE, end="")
        else:
            print(TEMPLATE.format(name="swarm.toml", layout=a.layout), end="")
    elif a.cmd == "check":
        sys.exit(check(a.problem))
    elif a.cmd == "problems":
        print("\n".join(problem_names()))
        print("\n(or a path to your own problem file: swarm init problem > my_problem.py)")
    elif a.cmd == "run":
        try:
            spec = load_file(a.config) if a.config else {}
            flags = {k: v for k, v in vars(a).items()
                     if v is not None and k not in ("cmd", "config", "dry_run", "route", "effort")}
            if a.route:
                flags["models"] = {**spec.get("models", {}), **parse_kv(a.route)}
            if a.effort:
                flags["effort"] = {**spec.get("effort", {}), **parse_kv(a.effort)}
            if "layout" in flags or "arm" in flags:  # an explicit layout on the command line wins
                spec.pop("layout", None)
            merged = {**spec, **flags}
            if merged.get("budget") is None and not merged.get("mock") and not a.dry_run:
                raise ValueError("set a dollar budget for real runs: --budget 1 (or budget = 1 in the "
                                 "file); it is a hard cap. --mock runs are free.")
            cfg = resolve(merged)
            if is_problem_file(cfg.problem):
                get_problem(cfg.problem)  # load it now so a broken file fails before any spend
            elif cfg.problem not in problem_names():
                raise ValueError(f"unknown problem {cfg.problem!r}; see `swarm problems`, "
                                 "or pass your own problem file (.py)")
        except (ValueError, OSError, SyntaxError) as exc:
            sys.exit(f"swarm: {exc}")
        print(describe(cfg))
        if a.dry_run:
            return
        summary = asyncio.run(run(cfg))
        print(report.describe(summary))
    elif a.cmd == "report":
        for d in a.runs:
            print(report.describe(report.load(d)))
            print()
    elif a.cmd == "compare":
        print(report.compare(a.runs, a.at))


if __name__ == "__main__":
    main()
