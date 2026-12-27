"""Command line: `swarm init`, `swarm run`, `swarm problems`, `swarm report`, `swarm compare`."""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import report
from .config import LAYOUT_HELP, TEMPLATE, describe, load_file, parse_kv, resolve
from .engine import run
from .stages import ALLOCATIONS


def problem_names() -> list[str]:
    from .problems import math_tasks

    return sorted(math_tasks.PROBLEMS) + ["java_build", "java_build_hard", "java_build_mixed"]


def _run_parser(sub) -> argparse.ArgumentParser:
    r = sub.add_parser(
        "run", help="run a swarm on one problem",
        description="Run a swarm. Settings come from --config FILE (see `swarm init`), then flags; "
                    "flags win. Every flag is optional except a problem (in the file or --problem).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="layouts:\n" + "\n".join(f"  {k:10} {v}" for k, v in LAYOUT_HELP.items())
               + "\n\nexamples:\n"
               "  swarm run --problem c2 --budget 1 --model claude-haiku-5-5\n"
               "  swarm run --config examples/swarm.toml --seed 3\n"
               "  swarm run --problem c2 --layout islands --agents 9 --groups 3 --stages adaptive --dry-run",
    )
    g = r.add_argument_group("what to run")
    g.add_argument("--config", help="TOML file (swarm init writes a template)")
    g.add_argument("--problem", help="problem name (see `swarm problems`)")
    g.add_argument("--budget", type=float, help="dollar budget for the run (default 10)")
    g.add_argument("--model", help="model for every stage (default claude-opus-5-5)")
    g.add_argument("--seed", type=int)
    g.add_argument("--name", help="run directory name (default: problem-layout-time)")
    g.add_argument("--out", help="parent directory for runs (default runs)")
    t = r.add_argument_group("team")
    t.add_argument("--layout", choices=list(LAYOUT_HELP), help="how agents are arranged (default flat)")
    t.add_argument("--agents", type=int, help="number of agents (default 6; single uses 1)")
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
    ip = sub.add_parser("init", help="print a commented config template")
    ip.add_argument("--layout", choices=list(LAYOUT_HELP), default="flat")
    _run_parser(sub)
    sub.add_parser("problems", help="list available problems")
    rp = sub.add_parser("report", help="describe finished runs")
    rp.add_argument("runs", nargs="+")
    cp = sub.add_parser("compare", help="compare finished runs")
    cp.add_argument("runs", nargs="+")
    cp.add_argument("--at", type=float, action="append", help="dollar cutoff (repeatable)")
    a = ap.parse_args()

    if a.cmd == "init":
        print(TEMPLATE.format(name="swarm.toml", layout=a.layout), end="")
    elif a.cmd == "problems":
        print("\n".join(problem_names()))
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
            cfg = resolve({**spec, **flags})
            if cfg.problem not in problem_names():
                raise ValueError(f"unknown problem {cfg.problem!r}; see `swarm problems`")
        except (ValueError, OSError) as exc:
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
