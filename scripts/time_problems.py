"""Time and re-check benchmark graders on the machine that will grade them (Gate 1 of docs/study2.md).

For each benchmarks/<name>.py, grades SEED and the OBVIOUS and REFERENCE programs from
tests/test_bench_<name>.py with evaluate, validate and test, twice each, and reports the score,
whether the two calls agree exactly, and the wall time as a fraction of the problem's TIMEOUT_S.
A problem passes if every call is valid, repeats exactly, and takes at most MAX_FRAC of TIMEOUT_S.

usage: .venv/bin/python scripts/time_problems.py NAME [NAME ...]    (run from the repo root)
"""

import asyncio
import importlib.util
import inspect
import sys
import time
from pathlib import Path

MAX_FRAC = 0.5


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def grade(fn, program):
    r = fn(program)
    if inspect.isawaitable(r):
        r = await r
    if isinstance(r, tuple):
        return r[0], str(r[1])[:120]
    return r, ""


def main() -> None:
    ok_all = True
    for name in sys.argv[1:]:
        bench = load(Path("benchmarks") / f"{name}.py", f"bench_{name}")
        tests = load(Path("tests") / f"test_bench_{name}.py", f"test_{name}")
        programs = {"SEED": bench.SEED}
        for key in ("OBVIOUS", "REFERENCE"):
            if isinstance(getattr(tests, key, None), str):
                programs[key] = getattr(tests, key)
        limit = float(getattr(bench, "TIMEOUT_S", 60))
        print(f"== {name}  TIMEOUT_S={limit:g}  BEST={getattr(bench, 'BEST', None)}", flush=True)
        for label, prog in programs.items():
            for split in ("evaluate", "validate", "test"):
                fn = getattr(bench, split, None)
                if fn is None:
                    continue
                walls, scores = [], []
                for _ in range(2):
                    t0 = time.monotonic()
                    s, fb = asyncio.run(grade(fn, prog))
                    walls.append(time.monotonic() - t0)
                    scores.append(s)
                frac = max(walls) / limit
                same = scores[0] == scores[1]
                good = scores[0] is not None and same and frac <= MAX_FRAC
                ok_all &= good
                print(f"  {label:9} {split:8} score {scores[0]!s:>22}  repeat {'yes' if same else 'NO'}  "
                      f"wall {max(walls):6.1f}s ({frac:.0%} of limit)  {'ok' if good else 'FAIL ' + fb}",
                      flush=True)
    print("ALL OK" if ok_all else "SOME CHECKS FAILED")


if __name__ == "__main__":
    main()
