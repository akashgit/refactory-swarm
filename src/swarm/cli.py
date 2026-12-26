"""Command line: `swarm run`, `swarm report`, `swarm compare`."""

from __future__ import annotations

import argparse
import asyncio
import json

from . import report
from .engine import RunConfig, run


def _kv(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items or []:
        k, _, v = item.partition("=")
        out[k] = v
    return out


def main() -> None:
    ap = argparse.ArgumentParser(prog="swarm")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run one arm on one problem")
    r.add_argument("--problem", required=True)
    r.add_argument("--arm", default="swarm", choices=["swarm", "flat", "single", "bon", "islands"])
    r.add_argument("--budget", type=float, default=10.0, help="dollar budget")
    r.add_argument("--candidates", type=int, default=None, help="candidate cap")
    r.add_argument("--islands", type=int, default=3)
    r.add_argument("--slots", type=int, default=2, help="slots per island (flat/bon use islands*slots)")
    r.add_argument("--model", default="claude-opus-5-5")
    r.add_argument("--route", action="append", help="kind=model, e.g. review=claude-opus-4-8")
    r.add_argument("--effort", action="append", help="kind=effort, e.g. build=xhigh")
    r.add_argument("--max-evals", type=int, default=3)
    r.add_argument("--max-scratch", type=int, default=6)
    r.add_argument("--epoch", type=int, default=4, help="builds per island per epoch")
    r.add_argument("--reset-after", type=int, default=3)
    r.add_argument("--concurrency", type=int, default=12)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--name", default="")
    r.add_argument("--out", default="runs")
    r.add_argument("--target", type=float, default=None, help="stop once best score >= target")
    r.add_argument("--max-wall", type=float, default=None, help="stop starting tasks after N seconds")
    r.add_argument("--no-migrant", action="store_true",
                   help="swarm: migrate lessons only, not the neighbour's best artifact")
    r.add_argument("--mode-window", type=int, default=6,
                   help="build-mode bandit memory (outcomes per mode); 0 = cumulative, night-1 behaviour")
    r.add_argument("--mock", action="store_true")
    rp = sub.add_parser("report", help="describe finished runs")
    rp.add_argument("runs", nargs="+")
    cp = sub.add_parser("compare", help="compare finished runs")
    cp.add_argument("runs", nargs="+")
    cp.add_argument("--at", type=float, action="append", help="dollar cutoff (repeatable)")
    a = ap.parse_args()
    if a.cmd == "run":
        cfg = RunConfig(
            problem=a.problem, arm=a.arm, budget_usd=a.budget, candidate_cap=a.candidates,
            islands=a.islands, slots_per_island=a.slots, seed=a.seed, name=a.name, out_root=a.out,
            model=a.model, models=_kv(a.route), efforts=_kv(a.effort), concurrency=a.concurrency,
            max_evals=a.max_evals, max_scratch=a.max_scratch, epoch_builds_per_island=a.epoch,
            reset_after=a.reset_after, target=a.target, max_wall_s=a.max_wall, migrate_elite=not a.no_migrant,
            mode_window=a.mode_window, mock=a.mock,
        )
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
