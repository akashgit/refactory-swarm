"""AlgoTune `ode_stiff_vanderpol` as a Swarm Refactory problem file: solve the Van der Pol
oscillator faster than AlgoTune's reference solver while matching its answer.

    uv run swarm check benchmarks/algotune_ode_stiff_vanderpol.py
    uv run swarm run --problem benchmarks/algotune_ode_stiff_vanderpol.py --mock --budget 1

Source. AlgoTune (Press et al., arXiv 2507.15887; https://github.com/oripress/AlgoTune), commit
dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, MIT License, Copyright (c) 2025 Ori Press and the
AlgoTune contributors. REFERENCE_SRC below vendors the instance generator, the reference solver
(scipy `solve_ivp`, Radau, rtol 1e-8, atol 1e-9, finite-difference Jacobian) and the validator
(`is_solution`: np.allclose to the reference with rtol 1e-5, atol 1e-8) from
AlgoTuneTasks/ode_stiff_vanderpol/ode_stiff_vanderpol.py, rewritten as plain functions. Nothing is
downloaded: instances are generated from fixed seeds.

Deviation from AlgoTune: instance sizes. AlgoTune times this task at one size only (n = 2, i.e.
mu = 2, which is barely stiff). At a single mu a solver can loosen its tolerances until it just
passes; the best numpy/scipy-only leaderboard solution (Claude Opus 4.5, odeint rtol 1e-6) scores
~280x at mu <= 5 here but fails at mu >= 20. Here every split mixes stiffness: mu = round(10**u)
with u stratified over [0, 3] (a split-specific jitter inside each of K equal strata), so mu runs
from 1 to 1000. The generator is unchanged (`generate_problem(n, seed)`, mu = n, x0 ~ U(0, 1),
v0 = 0, t in [0, 10]). We checked that the reference is accurate to far better than the validator
tolerance over this range (vs. Radau at rtol 1e-13: worst error < 0.001 of the allowed error at
mu = 1000, 6 seeds per mu), so a more accurate solver is never marked wrong. Some instances end
next to a fast relaxation jump and need tight tolerances: the visible mu = 59 instance ends
mid-jump (x ~ -0.009, v ~ -47) and needs odeint rtol <= 3e-11.

Splits (disjoint seeds, same mu distribution):
    evaluate  8 visible instances, seeds 101000+i (mu values listed in the brief; the agents get the
              generator, reference and validator as FILES `reference.py`, not the exact instances)
    validate  8 hidden instances, seeds 202000+i
    test      8 hidden instances, seeds 303000+i
Hidden instances exist only in this process and in the harness source of the grading call that
uses them; nothing is written to disk.

Score = geometric mean over instances of (reference time / candidate time), each time the minimum
over up to ROUNDS = 3 rounds. Each round runs two fresh isolated Python processes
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
BEST = 90.0: our measured speedup of a strong numpy/scipy solution (`STRONG` in
tests/test_bench_algotune_ode_stiff_vanderpol.py: scipy odeint/LSODA with an analytic Jacobian,
rtol 1e-11, atol 1e-13), mean of 5 visible-split re-scores (90.05; one re-score of validate 90.9,
test 84.3); it passes all 24 split instances and 100 more random ones. It is a reference point, not a ceiling: mu-dependent tolerances or
other integrators can go further. A standard improvement (solve_ivp LSODA with an analytic
Jacobian, rtol 1e-11) scores ~27; it passes all 24 split instances but failed 1 of 60 random ones.
For context, AlgoTune's leaderboard (reports/agent_summary.json at the commit above) lists 2062.5x
(o4-mini, uses numba, unavailable here) and 372x as the best numpy/scipy-only solution, both at
mu = 2 only, on AlgoTune's hardware; the median over 17 models is 36x.

Determinism. Instances, references and validation are deterministic; the score is a timing ratio
and so depends on machine load and CPU frequency. Measured on an Apple M4 Max laptop (16 cores,
other jobs running), 5 visible-split re-scores each: seed mean 1.002 sd 0.007; standard
improvement mean 26.77 sd 0.11; strong solution mean 90.05 sd 1.17. Grading takes ~18 s for the
seed (the reference itself needs 0.1-0.7 s per instance) and ~10 s for a fast candidate, plus ~3 s
once per split to compute the references. ROUNDS is 3 rather than 5 to keep the seed under 20 s.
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

NAME = "algotune_ode_stiff_vanderpol"
TIMEOUT_S = 60
SCALE = "log"  # speedups multiply: analysis measures progress as log(speedup) / log(BEST)
BEST = 90.0  # measured strong solution, see the module docstring

ROUNDS = 3
BUDGET_S = 50.0
K = 8
LOG10_RANGE = (0.0, 3.0)
SPLIT_SEEDS = {"evaluate": 101000, "validate": 202000, "test": 303000}
WARMUP = (2, 999999)  # (n, seed) of the untimed warm-up instance (AlgoTune's own size, mu = 2)
SIZE_KEY = "mu"  # the instance parameter that varies in size, shown in feedback
_FIXUP = "pass"  # harness: problems are passed as generated

# Vendored from AlgoTune (https://github.com/oripress/AlgoTune), commit
# dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, AlgoTuneTasks/ode_stiff_vanderpol/ode_stiff_vanderpol.py.
# MIT License, Copyright (c) 2025 Ori Press and the AlgoTune contributors.
REFERENCE_SRC = '''\
"""AlgoTune ode_stiff_vanderpol: instance generator, reference solver and validator.

Vendored from AlgoTune (https://github.com/oripress/AlgoTune), commit
dff9914c10800c7a031c9e8c3d4d1c8cd1b38906, AlgoTuneTasks/ode_stiff_vanderpol/ode_stiff_vanderpol.py.
MIT License, Copyright (c) 2025 Ori Press and the AlgoTune contributors. Rewritten as plain
functions (no Task class, no logging); the checks and tolerances are AlgoTune's.

    from reference import generate_problem, reference_solve, is_solution
    p = generate_problem(100, random_seed=0)   # mu = 100
    is_solution(p, my_solve(p))   # None if correct, else the reason
"""
import numpy as np
from scipy.integrate import solve_ivp


def generate_problem(n, random_seed=1):
    rng = np.random.default_rng(random_seed)
    y0 = [rng.random(), 0.0]  # random initial displacement, zero velocity
    t0, t1 = 0.0, 10.0
    mu = n
    return {"mu": mu, "y0": y0, "t0": t0, "t1": t1}


def reference_solve(problem):
    """AlgoTune's reference: Radau, rtol 1e-8, atol 1e-9; returns [x, v] at t1."""
    y0 = np.array(problem["y0"])
    t0, t1 = float(problem["t0"]), float(problem["t1"])
    mu = float(problem["mu"])

    def vdp(t, y):
        x, v = y
        dx_dt = v
        dv_dt = mu * ((1 - x**2) * v - x)
        return np.array([dx_dt, dv_dt])

    sol = solve_ivp(vdp, [t0, t1], y0, method="Radau", rtol=1e-8, atol=1e-9)
    if not sol.success:
        raise RuntimeError(f"Solver failed: {sol.message}")
    return sol.y[:, -1].tolist()


def check(problem, proposed, ref):
    """AlgoTune's is_solution with the reference precomputed. None if correct, else why not."""
    y0_arr = np.asarray(problem["y0"], dtype=float)
    try:
        prop_arr = np.asarray(proposed, dtype=float)
    except Exception:
        return "could not convert the output to a float array"
    if prop_arr.size == 0:
        return "empty output"
    if prop_arr.shape != y0_arr.shape:
        return f"shape {prop_arr.shape}, expected {y0_arr.shape}"
    if not np.all(np.isfinite(prop_arr)):
        return "non-finite values"
    ref_arr = np.asarray(ref, dtype=float)
    rtol, atol = 1e-5, 1e-8
    if not np.allclose(prop_arr, ref_arr, rtol=rtol, atol=atol):
        err = np.abs(prop_arr - ref_arr)
        worst = int(np.argmax(err / (atol + rtol * np.abs(ref_arr))))
        return (f"differs from the reference: {'xv'[worst]} = {prop_arr[worst]:.10g}, expected "
                f"{ref_arr[worst]:.10g} (|err| {err[worst]:.3g}; allowed {atol:g} + {rtol:g}*|expected|)")
    return None


def is_solution(problem, proposed):
    return check(problem, proposed, reference_solve(problem))
'''

BRIEF = f"""\
Make an ODE solver fast. This is AlgoTune's `ode_stiff_vanderpol` task (MIT licensed; github.com/
oripress/AlgoTune): the Van der Pol oscillator

    dx/dt = v
    dv/dt = mu*((1 - x**2)*v - x)

from x(0) = x0 ~ U(0, 1), v(0) = 0, integrated over t in [0, 10]. For large mu it is stiff, with
slow phases separated by fast relaxation jumps.

program.py defines `solve(problem) -> [x, v]`, the state at t1, where
problem = {{"mu": int, "y0": [x0, 0.0], "t0": 0.0, "t1": 10.0}}.
The reference solver (the seed) is scipy solve_ivp(method="Radau", rtol=1e-8, atol=1e-9).

Correctness (AlgoTune's validator, unchanged): np.allclose(answer, reference, rtol=1e-5,
atol=1e-8). One wrong or crashing instance makes the score 0.

Score: geometric mean over instances of reference_time / your_time (higher is better; the seed
scores about 1.0). Each instance is solved once per round in a fresh process, interleaved with the
reference, and the minimum time over up to {ROUNDS} rounds is used, so caching answers between calls
does not help. Instances: mu = round(10**u) with u spread over [0, 3] (mu from 1 to 1000), so
tolerances tuned for one mu will fail at another, and instances that end near a relaxation jump
are very sensitive. The {K} visible instances have mu = {{sizes}}; the final choice is made on
hidden instances drawn the same way (different seeds and mu).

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
    mu = float(problem["mu"])

    def vdp(t, y):
        x, v = y
        return np.array([v, mu * ((1 - x**2) * v - x)])

    sol = solve_ivp(vdp, [problem["t0"], problem["t1"]], np.array(problem["y0"]),
                    method="Radau", rtol=1e-8, atol=1e-9)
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
        out.append(_ref_ns()["generate_problem"](n, random_seed=base + i))
    return out


@functools.lru_cache(maxsize=None)
def _refs(name: str) -> list[tuple]:
    """Per instance, the arguments `check` needs after (problem, output): the reference."""
    return [(_ref_ns()["reference_solve"](p),) for p in _split(name)]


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
