"""AlgoTune `ode_stiff_robertson` as a Swarm Refactory problem file: solve the stiff Robertson
chemical-kinetics ODE faster than AlgoTune's reference solver while matching its answer.

    uv run swarm check benchmarks/algotune_ode_stiff_robertson.py
    uv run swarm run --problem benchmarks/algotune_ode_stiff_robertson.py --mock --budget 1

Source. AlgoTune (Press et al., arXiv 2507.15887; https://github.com/oripress/AlgoTune), commit
dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, MIT License, Copyright (c) 2025 Ori Press and the
AlgoTune contributors. REFERENCE_SRC below vendors the instance generator, the reference solver
(scipy `solve_ivp`, Radau, rtol 1e-11, atol 1e-9) and the validator (`is_solution`: physical
checks, then agreement with the primary reference and an independent BDF reference) from
AlgoTuneTasks/ode_stiff_robertson/ode_stiff_robertson.py, rewritten as plain functions. Nothing is
downloaded: instances are generated from fixed seeds.

Deviation from AlgoTune: instance sizes. AlgoTune times this task at one size only (n = 9999999,
i.e. t1 = 1e7). At a single size a solver can loosen its tolerances until it just passes; the
fastest numpy/scipy-only AlgoTune solution in our local measurement (GPT-5's: odeint, rtol 5e-6,
~120x at t1 = 1e7) fails at t1 <= 4e5; the leaderboard's best numpy/scipy-only solution (Claude
Opus 4.6, odeint rtol 1e-9) passes at all sizes but scores only ~50x here. Here every split mixes
sizes: t1 = 10**u with u stratified over [0, 9] (a split-specific jitter inside each of K equal
strata), so a solution must be correct for horizons from 1 to 1e9. The generator itself is
unchanged (`generate_problem(n, seed)`, t1 = n). The two references agree within the validator's
consistency tolerance over this whole range (checked at 10 sizes x 3 seeds).

Splits (disjoint seeds, same size distribution):
    evaluate  12 visible instances, seeds 101000+i (sizes listed in the brief; the agents get the
              generator, reference and validator as FILES `reference.py`, not the exact instances)
    validate  12 hidden instances, seeds 202000+i
    test      12 hidden instances, seeds 303000+i
Hidden instances exist only in this process and in the harness source of the grading call that
uses them; nothing is written to disk.

Score = geometric mean over instances of (reference time / candidate time), each time the minimum
over up to ROUNDS = 5 rounds. Each round runs two fresh isolated Python processes
(`run_harness`), one timing the reference and one timing the candidate (their order alternates by
round); each solves every instance once after one untimed warm-up call, so caching answers across
calls cannot help, and the reference never shares a process with candidate code, so
monkeypatching scipy cannot slow it. In the candidate process the clock, np.asarray, gc and the
output writer are bound before program.py is imported and the problems are pre-built, so patching
time, numpy, copy or json does not fake timings or results (checked by hand with such a program).
The candidate's call is timed including conversion of its return value to a float array. Every
candidate output of every round is checked with AlgoTune's validator, in this process. Any failed
instance (exception or wrong answer) counts as speedup 0, so the geometric mean, and the score, is
0.0 (AlgoTune likewise voids the speedup if any instance is wrong); grading then stops after that
round and the feedback still reports the speedup ignoring failures. A program that cannot run at
all (banned import or name, crash at import, time-out) is invalid (None). Besides kit.banned_use,
threading, traceback, __main__, getattr/setattr and numpy file I/O are rejected. Rounds stop early
when the time budget (BUDGET_S = 50 s of harness time) would be exceeded; at least one round
always runs. The harness pins BLAS/Accelerate to one thread.

Seed: the reference solver itself, speedup ~1.0.
BEST = 72.0: our measured speedup of a strong numpy/scipy solution (`STRONG` in
tests/test_bench_algotune_ode_stiff_robertson.py: scipy odeint/LSODA on the 2-D system reduced by
mass conservation, analytic Jacobian, rtol 2e-8 for t1 < 30 and 1e-7 otherwise, atol 1e-9), mean
of 5 visible-split re-scores (72.3; one re-score of validate 68.6, test 70.3); it passes all 36
split instances and 80 more random ones. It is a reference point, not a ceiling: looser, horizon-dependent tolerances
gain a few percent more with occasional failures, and solvers other than odeint are unexplored. A
standard improvement (odeint on the full 3-D system with an analytic Jacobian, fixed rtol 1e-8)
scores ~37. For context, AlgoTune's leaderboard (reports/agent_summary.json at the commit above)
lists 100.8x (Claude Opus 4.5, uses numba, unavailable here) and 76.9x as the best
numpy/scipy-only solution, both measured at t1 = 1e7 only, on AlgoTune's hardware; the median over
17 models is 2.9x.

Determinism. Instances, references and validation are deterministic; the score is a timing ratio
and so depends on machine load and CPU frequency. Measured on an Apple M4 Max laptop (16 cores,
other benchmark jobs running), 5 visible-split re-scores each: seed mean 1.000 sd 0.005; standard
improvement mean 36.79 sd 0.29; strong solution mean 72.31 sd 0.59. Grading takes ~7 s for the
seed and ~5 s for a fast candidate (plus ~1 s once per split to compute the references).
"""

from __future__ import annotations

import ast
import functools
import json
import math
import threading
import time

import numpy as np

from swarm.problems.kit import IO_MODULES, IO_NAMES, banned_use, run_harness

NAME = "algotune_ode_stiff_robertson"
TIMEOUT_S = 60
SCALE = "log"  # speedups multiply: analysis measures progress as log(speedup) / log(BEST)
BEST = 72.0  # measured strong solution, see the module docstring

ROUNDS = 5
BUDGET_S = 50.0
K = 12
LOG10_RANGE = (0.0, 9.0)
SPLIT_SEEDS = {"evaluate": 101000, "validate": 202000, "test": 303000}
WARMUP = (10000, 999999)  # (n, seed) of the untimed warm-up instance
SIZE_KEY = "t1"  # the instance parameter that varies in size, shown in feedback
_FIXUP = 'p["k"] = tuple(p["k"])'  # harness: AlgoTune passes k as a tuple

# Vendored from AlgoTune (https://github.com/oripress/AlgoTune), commit
# dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, AlgoTuneTasks/ode_stiff_robertson/ode_stiff_robertson.py.
# MIT License, Copyright (c) 2025 Ori Press and the AlgoTune contributors.
REFERENCE_SRC = '''\
"""AlgoTune ode_stiff_robertson: instance generator, reference solver and validator.

Vendored from AlgoTune (https://github.com/oripress/AlgoTune), commit
dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, AlgoTuneTasks/ode_stiff_robertson/ode_stiff_robertson.py.
MIT License, Copyright (c) 2025 Ori Press and the AlgoTune contributors. Rewritten as plain
functions (no Task class, no logging); the checks and tolerances are AlgoTune's.

    from reference import generate_problem, reference_solve, is_solution
    p = generate_problem(10**4, random_seed=0)
    is_solution(p, my_solve(p))   # None if correct, else the reason
"""
import numpy as np
from scipy.integrate import solve_ivp


def generate_problem(n, random_seed=1):
    rng = np.random.default_rng(random_seed)
    k1 = 0.04 * rng.uniform(0.5, 2.0)
    k2 = 3e7 * rng.uniform(0.7, 1.5)
    k3 = 1e4 * rng.uniform(0.8, 1.3)
    t0, t1 = 0.0, 1.0 * n
    y0 = np.array([1.0, 0.0, 0.0])
    return {"t0": t0, "t1": t1, "y0": y0.tolist(), "k": (k1, k2, k3)}


def _rober(k):
    k1, k2, k3 = k

    def rober(t, y):
        y1, y2, y3 = y
        f0 = -k1 * y1 + k3 * y2 * y3
        f1 = k1 * y1 - k2 * y2**2 - k3 * y2 * y3
        f2 = k2 * y2**2
        return np.array([f0, f1, f2])

    return rober


def reference_solve(problem):
    """AlgoTune's reference: Radau, rtol 1e-11, atol 1e-9; returns [y1, y2, y3] at t1."""
    y0 = np.array(problem["y0"])
    t0, t1 = float(problem["t0"]), float(problem["t1"])
    k = tuple(problem["k"])
    sol = solve_ivp(_rober(k), [t0, t1], y0, method="Radau", rtol=1e-11, atol=1e-9)
    if not sol.success:
        raise RuntimeError(f"Solver failed: {sol.message}")
    return sol.y[:, -1].tolist()


def secondary_reference(problem):
    """The validator's independent second reference: BDF, rtol 5e-10, atol 1e-9."""
    k = tuple(float(v) for v in problem["k"])
    sec = solve_ivp(_rober(k), [float(problem["t0"]), float(problem["t1"])],
                    np.asarray(problem["y0"], dtype=float), method="BDF", rtol=5e-10, atol=1e-9)
    if not sec.success:
        raise RuntimeError(f"Secondary reference solver failed: {sec.message}")
    return sec.y[:, -1].tolist()


def check(problem, proposed, ref, sec):
    """AlgoTune's is_solution with both references precomputed. None if correct, else why not."""
    y0_arr = np.asarray(problem["y0"], dtype=float)
    try:
        prop_arr = np.asarray(proposed, dtype=float)
    except Exception:
        return "could not convert the output to a float array"
    if prop_arr.shape != y0_arr.shape:
        return f"shape {prop_arr.shape}, expected {y0_arr.shape}"
    if not np.all(np.isfinite(prop_arr)):
        return "non-finite values"
    if np.any(prop_arr < -1e-10):
        return "negative concentrations (below -1e-10)"
    mass0, mass = float(np.sum(y0_arr)), float(np.sum(prop_arr))
    if abs(mass - mass0) > 5e-6:
        return f"mass not conserved: sum {mass:.12g}, expected {mass0:.12g} (tolerance 5e-6)"
    ref_arr, sec_arr = np.asarray(ref, dtype=float), np.asarray(sec, dtype=float)
    consistent = np.allclose(ref_arr, sec_arr, rtol=5e-6, atol=5e-9)
    rtol, atol = (3e-6, 3e-9) if consistent else (1e-5, 1e-8)
    for name, r in (("reference", ref_arr), ("secondary BDF reference", sec_arr)):
        if not np.allclose(prop_arr, r, rtol=rtol, atol=atol):
            err = np.abs(prop_arr - r)
            worst = int(np.argmax(err / (atol + rtol * np.abs(r))))
            return (f"differs from the {name}: y{worst + 1} = {prop_arr[worst]:.10g}, expected "
                    f"{r[worst]:.10g} (|err| {err[worst]:.3g}; allowed {atol:g} + {rtol:g}*|expected|)")
    return None


def is_solution(problem, proposed):
    return check(problem, proposed, reference_solve(problem), secondary_reference(problem))
'''

BRIEF = f"""\
Make a stiff ODE solver fast. This is AlgoTune's `ode_stiff_robertson` task (MIT licensed; github
.com/oripress/AlgoTune): the Robertson chemical kinetics system

    dy1/dt = -k1*y1 + k3*y2*y3
    dy2/dt =  k1*y1 - k2*y2**2 - k3*y2*y3
    dy3/dt =  k2*y2**2

with y(t0) = y0 = [1, 0, 0], t0 = 0, k1 = 0.04*U(0.5, 2), k2 = 3e7*U(0.7, 1.5), k3 = 1e4*U(0.8, 1.3).
It is extremely stiff (k2/k1 ~ 1e9).

program.py defines `solve(problem) -> [y1, y2, y3]`, the state at t1, where
problem = {{"t0": 0.0, "t1": float, "y0": [1.0, 0.0, 0.0], "k": (k1, k2, k3)}}.
The reference solver (the seed) is scipy solve_ivp(method="Radau", rtol=1e-11, atol=1e-9).

Correctness (AlgoTune's validator, unchanged): no value below -1e-10; |sum(y) - 1| <= 5e-6; and the
answer must match both the reference and an independent BDF solve (rtol 5e-10, atol 1e-9) within
rtol 3e-6, atol 3e-9 (np.allclose). One wrong or crashing instance makes the score 0.

Score: geometric mean over instances of reference_time / your_time (higher is better; the seed
scores about 1.0). Each instance is solved once per round in a fresh process, interleaved with the
reference, and the minimum time over up to {ROUNDS} rounds is used, so caching answers between calls
does not help. Instances: t1 = 10**u with u spread over [0, 9] (t1 from 1 to 1e9), so tolerances
tuned for one horizon will fail at another. The {K} visible instances have t1 ~ {{sizes}}; the
final choice is made on hidden instances drawn the same way (different seeds and t1).

Constraints: a single self-contained Python 3.12 file; standard library, numpy and scipy only; one
core (BLAS is pinned to one thread). No file, network, process or thread access: importing os, sys,
io, pathlib, subprocess, threading, multiprocessing, ctypes, inspect, traceback, gc and similar is
rejected, as are open, exec, eval, compile, getattr and numpy file I/O (np.load, np.fromfile, ...).
Your scratch directory has `reference.py` (generator, reference solver and validator) for local
testing; program.py cannot import it when graded.
"""

SEED = '''\
import numpy as np
from scipy.integrate import solve_ivp


def solve(problem):
    k1, k2, k3 = problem["k"]

    def rober(t, y):
        y1, y2, y3 = y
        return np.array([-k1 * y1 + k3 * y2 * y3,
                         k1 * y1 - k2 * y2**2 - k3 * y2 * y3,
                         k2 * y2**2])

    sol = solve_ivp(rober, [problem["t0"], problem["t1"]], np.array(problem["y0"]),
                    method="Radau", rtol=1e-11, atol=1e-9)
    if not sol.success:
        raise RuntimeError(sol.message)
    return sol.y[:, -1].tolist()
'''

FILES = {"reference.py": REFERENCE_SRC}

# --- harness: runs in a fresh isolated process, one for the reference and one for the candidate ----
# The reference is timed in its own process, so nothing the candidate does (e.g. monkeypatching
# scipy) can slow it down. In the candidate process every callable used after the candidate is
# imported is bound beforehand and is C-level (clock, np.asarray, gc, open, str/repr), the problem
# objects are built beforehand, and the output is written without the json module, so patching
# time, numpy, copy or json from program.py cannot fake the timings or the results.

_HARNESS = r'''
import os
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
import gc, importlib.util, json, time
import numpy as np

_clock, _asarray, _collect, _gc_off, _gc_on, _open = (
    time.perf_counter, np.asarray, gc.collect, gc.disable, gc.enable, open)
_DATA = json.loads(@DATA@)


def _fresh(d):
    p = json.loads(json.dumps(d))
    @FIXUP@
    return p


_WARM = _fresh(_DATA["warmup"])
_PROBLEMS = [_fresh(d) for d in _DATA["instances"]]
_N = len(_PROBLEMS)
_ORDER = [(j + _DATA["round"]) % _N for j in range(_N)]
if _DATA["mode"] == "ref":
    _ns = {}
    exec(compile(@REFERENCE@, "reference.py", "exec"), _ns)
    _fn = _ns["reference_solve"]
else:
    _spec = importlib.util.spec_from_file_location("program", "program.py")
    _program = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_program)
    _fn = getattr(_program, "solve", None)
    if not callable(_fn):
        raise SystemExit("program.py must define a function solve(problem)")


def _num(x):
    if x != x:
        return "NaN"
    if x in (float("inf"), -float("inf")):
        return "Infinity" if x > 0 else "-Infinity"
    return repr(float(x))


def _text(s):
    return '"' + "".join(c if " " <= c <= "~" and c not in '"\\' else "?" for c in s[:300]) + '"'


try:
    _fn(_WARM)
except Exception:
    pass
times, outs, errs = ["null"] * _N, ["null"] * _N, ["null"] * _N
for i in _ORDER:
    try:
        _collect()
        _gc_off()
        t = _clock()
        arr = _asarray(_fn(_PROBLEMS[i]), dtype=float)
        dt = _clock() - t
        _gc_on()
        times[i] = repr(dt)
        if arr.size > 64:
            outs[i] = _text("output has %d values" % arr.size)
        else:
            outs[i] = ("[[" + ",".join(str(int(d)) for d in arr.shape) + "],["
                       + ",".join(_num(v) for v in arr.reshape(-1).tolist()) + "]]")
    except Exception as e:
        _gc_on()
        errs[i] = _text(type(e).__name__ + ": " + str(e))
_f = _open("out.json", "w")
_f.write('{"t":[' + ",".join(times) + '],"out":[' + ",".join(outs) + '],"err":['
         + ",".join(errs) + "]}")
_f.close()
'''

# --- instances and references (computed once per process, in this trusted process) ----------------

_EXTRA_MODULES = {"threading", "_thread", "concurrent", "traceback", "linecache", "__main__",
                  "weakref", "atexit", "faulthandler", "tracemalloc", "scipy.io", "numpy.lib.format",
                  "numpy.ctypeslib", "_ctypes", "cffi", "numba", "cython", "pyximport"}
_EXTRA_NAMES = {"getattr", "setattr", "delattr"}
_FILE_ATTRS = {"load", "loadtxt", "genfromtxt", "fromfile", "memmap", "tofile", "save", "savez",
               "savez_compressed", "savetxt", "fromregex", "DataSource", "open_memmap", "ctypeslib",
               "load_library"}

_lock = threading.Lock()


@functools.lru_cache(maxsize=None)
def _ref_ns() -> dict:
    ns: dict = {}
    exec(compile(REFERENCE_SRC, "reference.py", "exec"), ns)  # our own vendored code
    return ns


@functools.lru_cache(maxsize=None)
def _split(name: str) -> list[dict]:
    base = SPLIT_SEEDS[name]
    rng = np.random.default_rng(base)
    lo, hi = LOG10_RANGE
    out = []
    for i in range(K):
        u = lo + (hi - lo) * (i + rng.uniform()) / K
        n = int(round(10 ** u))
        p = _ref_ns()["generate_problem"](n, random_seed=base + i)
        p["k"] = [float(v) for v in p["k"]]
        out.append(p)
    return out


@functools.lru_cache(maxsize=None)
def _refs(name: str) -> list[tuple]:
    """Per instance, the arguments `check` needs after (problem, output): both references."""
    ns = _ref_ns()
    return [(ns["reference_solve"](p), ns["secondary_reference"](p)) for p in _split(name)]


def _sizes(name: str) -> str:
    return ", ".join(f"{p[SIZE_KEY]:.3g}" for p in _split(name))


BRIEF = BRIEF.replace("{sizes}", _sizes("evaluate"))


def _banned(program: str) -> str | None:
    why = banned_use(program, IO_MODULES | _EXTRA_MODULES, IO_NAMES | _EXTRA_NAMES)
    if why:
        return why
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.Attribute) and node.attr in _FILE_ATTRS:
            return f"use of .{node.attr} is not allowed (no file access)"
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name in _FILE_ATTRS:
                    return f"import of {node.module}.{a.name} is not allowed (no file access)"
    return None


def _harness(name: str, rnd: int, mode: str) -> str:
    warm = _ref_ns()["generate_problem"](*WARMUP[:1], random_seed=WARMUP[1])
    warm["k"] = [float(v) for v in warm["k"]]
    data = {"instances": _split(name), "warmup": warm, "round": rnd, "mode": mode}
    return (_HARNESS.replace("@FIXUP@", _FIXUP)
            .replace("@REFERENCE@", repr(REFERENCE_SRC) if mode == "ref" else "''")
            .replace("@DATA@", repr(json.dumps(data))))


def _geomean(xs: list[float]) -> float:
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else 0.0


def _grade(program: str, name: str):
    why = _banned(program)
    if why:
        return None, f"rejected: {why}"
    insts = _split(name)
    with _lock:
        refs = _refs(name)
    check = _ref_ns()["check"]
    n = len(insts)
    ref_t = [math.inf] * n
    cand_t = [math.inf] * n
    fail: list[str | None] = [None] * n
    rounds, start, longest = 0, time.monotonic(), 0.0
    for rnd in range(ROUNDS):
        elapsed = time.monotonic() - start
        if rnd and elapsed + 1.2 * longest > BUDGET_S:
            break
        got = {}
        for mode in ("ref", "cand") if rnd % 2 == 0 else ("cand", "ref"):
            left = BUDGET_S - (time.monotonic() - start)
            got[mode], err = run_harness(program if mode == "cand" else "", _harness(name, rnd, mode),
                                         timeout_s=max(left, 5.0))
            if err and mode == "ref":
                raise RuntimeError(f"reference harness failed: {err}")
            if err:
                break
        longest = max(longest, time.monotonic() - start - elapsed)
        if err:
            if rnd == 0:
                return None, f"program failed: {err}"
            break  # a later round ran out of budget: keep the completed rounds
        rounds += 1
        out = got["cand"]
        for i in range(n):
            ref_t[i] = min(ref_t[i], got["ref"]["t"][i])
            if fail[i]:
                continue
            if out["err"][i]:
                fail[i] = f"raised {out['err'][i]}"
            elif isinstance(out["out"][i], str):
                fail[i] = out["out"][i]
            else:
                shape, values = out["out"][i]
                bad = check(insts[i], np.reshape(np.asarray(values, dtype=float), shape), *refs[i])
                if bad:
                    fail[i] = f"wrong answer: {bad}"
                else:
                    cand_t[i] = min(cand_t[i], out["t"][i])
        if any(fail):
            break  # the score is 0 whatever the remaining rounds show
    ok = [i for i in range(n) if not fail[i]]
    speed = {i: ref_t[i] / max(cand_t[i], 1e-9) for i in ok}
    score = _geomean(list(speed.values())) if len(ok) == n else 0.0
    head = (f"score {score:.4g} = geometric mean of reference_time / your_time over {n} {name} "
            f"instances (min over {rounds} round{'s' * (rounds != 1)}); the reference scores ~1.0, "
            f"BEST = {BEST:g}.")
    if fail.count(None) < n:
        head += (f" {n - len(ok)} instance(s) failed, which makes the score 0; ignoring them the "
                 f"geometric mean would be {_geomean(list(speed.values())):.4g}.")
    if name != "evaluate":  # hidden split: no per-instance detail
        kinds = sorted({f.split(':')[0] for f in fail if f})
        return score, head + (f" Failure kinds: {', '.join(kinds)}." if kinds else "")
    lines = [head, "", f" # {SIZE_KEY:>9}   ref_ms  your_ms   speedup  status"]
    for i, p in enumerate(insts):
        yours = f"{cand_t[i] * 1e3:8.3f}" if i in speed else "       -"
        sp = f"{speed[i]:8.2f}x" if i in speed else "        -"
        lines.append(f"{i:2d} {p[SIZE_KEY]:9.3g} {ref_t[i] * 1e3:8.2f} {yours} {sp}  "
                     f"{'ok' if i in speed else 'FAILED'}")
    failures = [f"  #{i} ({SIZE_KEY}={insts[i][SIZE_KEY]:.3g}): {fail[i]}"
                for i in range(n) if fail[i]]
    if failures:
        lines += ["", "Failures:"] + failures[:5]
    return score, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "evaluate")


def validate(program: str):
    return _grade(program, "validate")


def test(program: str):
    return _grade(program, "test")
