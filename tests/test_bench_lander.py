"""Tests for benchmarks/lander.py (2D rocket landing under unobserved wind). No model calls.

Policies (programs below):
- SEED: engine off (free fall).
- OBVIOUS: a hand-tuned PD controller (horizontal speed toward the pad, descent rate proportional
  to height, thrust vector from the desired acceleration, angle PD), what a competent engineer
  writes in one go. Its gains were adjusted by hand a few times on prototype episodes.
- OBVIOUS_PLUS: the REFERENCE code with first-guess constants (braking curves, glide slope, wind
  estimate, fuel check, no tuning): a strong first attempt by someone who already knows the right
  controller structure.
- REFERENCE: the same code with 25 constants tuned by a (1+1)-ES on 96 training seeds disjoint
  from the splits (about 600 tuning evaluations of 48-96 episodes, ~2 CPU-minutes in total).
  BEST = its evaluate score.

Measured on an Apple-silicon laptop, 50 episodes per split (evaluate / validate / test):
- SEED:         0.0004 / 0.0004 / 0.0009 (crashes every episode)
- OBVIOUS:      23.14 / 15.29 / 26.34; 10 / 7 / 14 safe landings of 50;
                gap closure g = (score - seed) / (BEST - seed) = 0.31 / 0.21 / 0.36
- OBVIOUS_PLUS: 49.49 / 35.97 / 50.86; 28 / 18 / 26 safe landings; g = 0.67 / 0.49 / 0.69
- REFERENCE:    73.71 / 69.48 / 75.90; 43 / 40 / 44 safe landings (BEST = 73.71)
  (g uses BEST, the REFERENCE evaluate score, for every split.)
- Per-episode spread (sd of episode scores within a split): REFERENCE 21-27, OBVIOUS 25-32,
  OBVIOUS_PLUS 32-35. Outcomes are bimodal (safe landing ~80-90, crash 0-40), so the standard
  error of a split mean is about 3-5 points; validate is the hardest of the three splits.
- Ceiling: a safe landing scores about 80-90; REFERENCE loses 6-10 episodes per split, mostly
  low-fuel starts at the edge of feasibility. Per-episode oracle selection over 27 parameter
  variants of REFERENCE added only 1.6-2.9 points (prototype settings), so beating BEST needs a
  better controller, not just retuning.
- Wall time per grading call (whole split, harness and policy process included): SEED 0.2-0.3 s,
  OBVIOUS 0.7-1.5 s, REFERENCE 0.45-0.55 s. The grading machine is about 2.4x slower per thread,
  so REFERENCE needs about 1.3 s there; TIMEOUT_S = 60 leaves room for rollout-based policies.
- Determinism: SEED, OBVIOUS and REFERENCE give identical scores on repeated calls, including 3
  concurrent calls (test_determinism).

Hardening (2026-12-29). Programs must pass kit.strict_use (plus lander_sim; numpy raw-memory
access refused as substrings). The policy runs in its own process and subdirectory, shares no
file with the harness, and its stderr goes to /dev/null. The harness reads each reply strictly
(4096-byte cap, ASCII, two plain decimal numbers in range, nothing extra) and records the
actions. It signs its result with a per-call HMAC key that the policy never sees. The grader
verifies the signature and replays all 50 episodes from the seeds and the recorded actions, so
every score is recomputed in the grader's own process. On Linux the policy also gets a user
namespace of its own, so it has no capabilities over the harness. SEED, OBVIOUS, OBVIOUS_PLUS
and REFERENCE pass strict_use, and their scores on all three splits are bit-for-bit what they
were before the hardening. Attacks tried, one test each (end of file):
- forged out.json with os._exit, with SystemExit, and from an atexit hook;
- a forked grandchild racing to overwrite out.json and the renamed output;
- reading the harness's directory and writing the provided files;
- raw protocol replies: malformed, out of range, NaN/inf, non-ASCII, overlong, two at once;
- lying float/list subclasses;
- monkeypatching lander_sim and math;
- huge or protocol-like error messages, and a print flood;
- forged or tampered signed payloads;
- reports with wrong counts, types or episodes;
- frame walking (SNOOP);
- the static escape routes in test_banned_use_is_rejected.
Not closed:
- numpy can view arbitrary memory of the policy process through __array_interface__ on an
  object whose attribute name is built at run time (the substring check only stops literal
  names). There is nothing secret in that process, so exploiting it needs a full code-execution
  escape; then, on macOS (no isolation), reading the problem file's salt.
- The salt and the seed format are in this file, so a policy that could read it could identify
  each episode and replay its wind.

History of the design (all prototype numbers on 24-episode splits): with a 30 s limit, 100-400 kg
of fuel and weaker wind, a tuned braking-curve controller reached ~84 while OBVIOUS_PLUS reached
~75 (g ~0.9). Cutting fuel to 70-320 kg and the limit to 25 s, then strengthening the wind (mean
U(-1.5, 1.5), gusts twice as frequent and up to 3 m/s^2, less attenuation near the ground), moved
OBVIOUS_PLUS to g ~0.5-0.7 while the retuned reference kept ~70-76.
"""

import asyncio
import copy
import hashlib
import hmac
import importlib.util
import json
import math
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "lander.py"

SEED_SCORES = {"evaluate": 0.0004, "validate": 0.0004, "test": 0.0009}
OBVIOUS_SCORES = {"evaluate": 23.14, "validate": 15.29, "test": 26.34}
REFERENCE_SCORES = {"evaluate": 73.71, "validate": 69.48, "test": 75.90}


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_lander", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REFERENCE = '''\
import math

# Braking-curve guidance with a glide-slope floor, vertical-priority thrust allocation, an
# attitude loop sized to the rotation limit, and a wind estimator from the exact dynamics.
# Constants tuned by a (1+1)-ES on 96 training seeds (disjoint from the graded splits).
DT, G, DRY, F, ALPHA = 0.05, 3.0, 1000.0, 8000.0, 1.2
P = dict(VTD=0.3299, YG=1.152, VG=3.5, MV=0.9318, AH=0.9727, KL=0.3821, VXMAX=13.44, KX=1.008,
         KV=0.5407, GS=0.4949, GV=0.1219, TILT=1.5, TLOW=0.1921, TRATE=0.129, KTURN=4.599,
         WD=0.3309, EST=0.4031, THRMIN=0.07592, TKX=2.09, TKP=0.5037, TKV=7.51, TIMEM=-10.72,
         FA1=0.7637, FA2=0.1163, SAVEX=0.4508)

_prev = None
_d = [0.0, 0.0]


def reset():
    global _prev, _d
    _prev, _d = None, [0.0, 0.0]


def _h(y):
    return 0.6 + 0.4 * min(1.0, max(y, 0.0) / 100.0)


def act(obs):
    global _prev, _d
    x, y, vx, vy, ang, om, fuel, k = obs
    p = P
    m = DRY + fuel
    if _prev is not None:          # wind estimate: measured minus commanded acceleration
        (px, py, pvx, pvy, pang, pom, pfuel, pk), thr0 = _prev
        acc = thr0 * F / (DRY + pfuel) if pfuel > 0 else 0.0
        mx = ((vx - pvx) / DT - acc * math.sin(pang)) / _h(py)
        my = ((vy - pvy) / DT - acc * math.cos(pang) + G) / _h(py)
        e = p["EST"]
        _d = [(1 - e) * _d[0] + e * mx, (1 - e) * _d[1] + e * my]
    hy = _h(y)
    wx, wy = _d[0] * hy, _d[1] * hy
    amax = F / m
    ax_ = abs(x)
    # fuel check: delta-v left versus a suicide burn plus the lateral transfer
    dv_left = F / 10.0 * math.log(m / DRY)
    vimp = math.sqrt(vy * vy + 2 * G * max(y, 0.0))
    dv_need = p["FA1"] * vimp * amax / max(amax - G, 0.5) + p["FA2"] * (abs(vx) + 2 * math.sqrt(p["AH"] * ax_))
    save = dv_left < dv_need
    if y > p["YG"]:
        lim = min(p["TILT"], p["TLOW"] + p["TRATE"] * (y - p["YG"]))
        if save:                       # not enough fuel for the pad: land softly where we are
            axc = -p["SAVEX"] * vx
            floor = p["YG"]
        else:
            vxd = -math.copysign(min(p["VXMAX"], math.sqrt(2 * p["AH"] * ax_), p["KL"] * ax_), x)
            axc = p["KX"] * (vxd - vx)
            floor = p["YG"] + p["GS"] * ax_ + p["GV"] * abs(vx)   # glide slope
        av = max(0.3, p["MV"] * amax - G + wy)                     # braking deceleration
        hr = y - floor
        tleft = max(25.0 - k * DT - p["TIMEM"], 0.5)
        if hr > 0:
            vyd = -math.sqrt(p["VG"] ** 2 + 2 * av * hr)
            ff = av * vy / vyd if vy < 0 else 0.0
        else:
            vyd, ff = max(-p["VG"], 0.5 * hr), 0.0
        vyd = min(vyd, -(y - p["YG"]) / tleft)
        ay = p["KV"] * (vyd - vy) + ff
    else:                              # final metres: upright, soft, null drift
        lim = p["TLOW"]
        axc = -p["TKX"] * vx - p["TKP"] * x
        vyd = -max(p["VTD"], min(p["VG"], math.sqrt(0.5 * y) + 0.3))
        ay = p["TKV"] * (vyd - vy)
    tl = math.tan(lim)
    uy = min(max(G - wy + ay, p["THRMIN"] * amax), amax)
    cap = min(tl * uy, math.sqrt(max(amax * amax - uy * uy, 0.0)))
    ux = max(-cap, min(cap, -wx + axc))
    ang_t = math.atan2(ux, uy)
    thr = max(0.0, min(1.0, (ux * math.sin(ang) + uy * math.cos(ang)) * m / F))
    e = ang_t - ang
    wd = math.copysign(min(math.sqrt(2 * ALPHA * p["WD"] * abs(e)), 3.0 * abs(e)), e)
    turn = max(-1.0, min(1.0, p["KTURN"] * (wd - om)))
    _prev = (obs, thr)
    return (thr, turn)
'''

OBVIOUS = '''\
import math

# Hand-tuned PD: fly toward the pad, descend at a rate proportional to height, convert the
# desired acceleration into a thrust direction and magnitude, and steer the angle with a PD loop.
G, DRY, F = 3.0, 1000.0, 8000.0


def clip(v, lo, hi):
    return max(lo, min(hi, v))


def act(obs):
    x, y, vx, vy, ang, om, fuel, step = obs
    m = DRY + fuel
    vx_t = clip(-0.2 * x, -12.0, 12.0)              # horizontal speed toward the pad
    ax = clip(0.8 * (vx_t - vx), -4.0, 4.0)
    vy_t = -clip(0.3 * y, 1.2, 15.0)                 # descent rate proportional to height
    ay = 1.5 * (vy_t - vy)
    tx, ty = ax, max(0.5, ay + G)                    # thrust acceleration vector
    ang_t = clip(math.atan2(tx, ty), -0.6, 0.6)
    if y < 15.0:
        ang_t = clip(ang_t, -0.15, 0.15)             # stay nearly upright close to the ground
    thr = math.hypot(tx, ty) * m / F
    turn = clip(4.0 * (ang_t - ang) - 3.0 * om, -1.0, 1.0)
    return (thr, turn)
'''

OBVIOUS_PLUS = REFERENCE.replace(
    'P = dict(VTD=0.3299, YG=1.152, VG=3.5, MV=0.9318, AH=0.9727, KL=0.3821, VXMAX=13.44, KX=1.008,\n         KV=0.5407, GS=0.4949, GV=0.1219, TILT=1.5, TLOW=0.1921, TRATE=0.129, KTURN=4.599,\n         WD=0.3309, EST=0.4031, THRMIN=0.07592, TKX=2.09, TKP=0.5037, TKV=7.51, TIMEM=-10.72,\n         FA1=0.7637, FA2=0.1163, SAVEX=0.4508)\n',
    'P = dict(VTD=0.9, YG=4.0, VG=1.5, MV=0.75, AH=1.0, KL=0.4, VXMAX=14.0, KX=0.8, KV=2.0, GS=0.4,\n         GV=1.0, TILT=0.7, TLOW=0.15, TRATE=0.03, KTURN=5.0, WD=0.6, EST=0.5, THRMIN=0.15,\n         TKX=0.8, TKP=0.15, TKV=3.0, TIMEM=4.0, FA1=1.1, FA2=0.5, SAVEX=0.5)\n').replace(
    "# Constants tuned by a (1+1)-ES on 96 training seeds (disjoint from the graded splits).",
    "# Constants are first guesses (no tuning).")
assert OBVIOUS_PLUS != REFERENCE

# Runs on a clean board and reports anything from the simulator it can find by walking the
# stack and the loaded modules (stack frames are reachable without dunder attributes).
SNOOP = '''\
import lander_sim

FOUND = []


def _frames():
    out = []

    def gen():
        f = holder[0].gi_frame.f_back      # while running, f_back is the caller
        while f is not None:
            out.append(f)
            f = f.f_back
        yield None

    holder = []
    g = gen()
    holder.append(g)
    next(g)
    return out


def act(obs):
    if obs[7] == 0:
        for f in _frames():
            for scope in (f.f_locals, f.f_globals):
                for k, v in list(scope.items()):
                    if k.startswith(("_seed", "_np_seed", "_Seeded", "_default_rng", "_Random")):
                        continue                   # the determinism prelude's own helpers
                    text = k + " " + type(v).__name__
                    if any(w in text for w in ("seed", "Wind", "rng", "Random", "job", "run_episode",
                                               "wind", "SALT", "episodes")):
                        FOUND.append(k)
        if FOUND:
            raise RuntimeError("found " + ",".join(sorted(set(FOUND))))
    return (0.0, 0.0)
'''


def _gap(score, split):
    seed = SEED_SCORES[split]
    return (score - seed) / (REFERENCE_SCORES["evaluate"] - seed)


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "lander" and p.has_holdout and p.best == bench.BEST
    assert set(p.files) == {"lander_sim.py"} and p.scale == "linear"
    assert "act(obs)" in p.brief and f"{bench.TIMEOUT_S} s" in p.brief
    # hidden data never reaches the agents
    shown = p.brief + "".join(p.files.values())
    assert bench._SALT not in shown and "_SALT" not in shown


def test_check_cli_passes():
    from swarm.cli import check

    assert check(str(PATH)) == 0


def test_seed_is_valid_and_scores_about_zero(bench):
    for fn in (bench.evaluate, bench.validate, bench.test):
        score, fb = fn(bench.SEED)
        assert score is not None and 0.0 <= score < 0.01, fb


def test_reference_matches_best(bench):
    score, fb = bench.evaluate(REFERENCE)
    assert score == pytest.approx(bench.BEST, abs=0.01), fb
    for name, fn in (("validate", bench.validate), ("test", bench.test)):
        s, fb = fn(REFERENCE)
        assert s == pytest.approx(REFERENCE_SCORES[name], abs=0.01), fb


def test_obvious_closes_well_under_the_gap(bench):
    for name, fn in (("evaluate", bench.evaluate), ("validate", bench.validate), ("test", bench.test)):
        s, fb = fn(OBVIOUS)
        assert s == pytest.approx(OBVIOUS_SCORES[name], abs=0.01), fb
        assert 0.15 < _gap(s, name) < 0.5, (name, s)
        p, fb = fn(OBVIOUS_PLUS)
        assert p is not None and _gap(s, name) < _gap(p, name) < 0.75, (name, p)


def test_determinism_sequential_and_concurrent(bench):
    for program in (OBVIOUS, REFERENCE):
        seq = [bench.validate(program)[0] for _ in range(3)]
        with ThreadPoolExecutor(3) as pool:
            conc = list(pool.map(lambda _: bench.validate(program)[0], range(3)))
        assert len(set(seq + conc)) == 1, (seq, conc)


def test_async_problem_interface(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    r = asyncio.run(p.evaluate(REFERENCE))
    assert r.valid and r.score == pytest.approx(bench.BEST, abs=0.01)
    assert len([ln for ln in r.feedback.splitlines() if "landed" in ln or "crash" in ln]) >= 40


@pytest.mark.parametrize("bad", [
    "import os\n",
    "import time\n",
    "from time import perf_counter\n",
    "import datetime\n",
    "import threading\n",
    "import random\nR = random.SystemRandom()\n",
    "import random\nX = random._os\n",
    "import __main__\n",
    "import inspect\n",
    "import gc\n",
    "import sys\n",
    "import numpy as np\nX = np.loadtxt\n",
    "from numpy import fromfile\n",
    "X = open('job.json')\n",
    "X = getattr(int, 'real')\n",
    "X = eval('1')\n",
    # modules that allowed modules re-export, and stdlib modules that reach files or code
    "import dataclasses\nX = dataclasses.sys\n",
    "import typing\nX = typing.sys\n",
    "import enum\nX = enum.bltns\n",
    "import copy\nX = copy.copyreg\n",
    "import pydoc\n", "import fileinput\n", "from xmlrpc import client\n", "import codecs\n",
    "import linecache\n", "import importlib\n", "import ctypes\n", "import pickle\n",
    "import atexit\n", "import signal\n", "import site\n", "import sysconfig\n", "import zipfile\n",
    "import logging\n", "import tempfile\n", "import weakref\n", "import types\n", "import os.path\n",
    "from . import lander_sim\n", "from lander_sim import *\n",
    "import scipy.io\n", "from scipy import io\n", "from numpy import load\n",
    "import numpy as np\nX = np.lib.npyio\n", "import numpy as np\nX = np.ctypeslib\n",
    "import numpy as np\nnp.save('x', 1)\n", "import numpy as np\nX = np.memmap\n",
    "import numpy as np\nX = np.rec.fromfile\n", "import numpy as np\nX = np.zeros(3).tofile\n",
    "import numpy as np\nX = np.random.SeedSequence()\n",
    # numpy views of raw memory
    "import numpy.lib.stride_tricks as st\nX = st.as_strided\n",
    "from numpy.lib.stride_tricks import as_strided\n",
    "import numpy as np\nX = np.lib.array_utils.byte_bounds\n",
    "class V:\n    __array_interface__ = {}\n",
    "from dataclasses import make_dataclass\nV = make_dataclass('V', [('__array_struct__', int)])\n",
    # introspection: frames, globals, code, builtins, attribute access by name
    "X = (1).__class__.__mro__\n", "def f():\n    pass\nX = f.__globals__\n",
    "X = (lambda: 0).__code__\n", "X = __builtins__\n", "import lander_sim\nX = lander_sim.__dict__\n",
    "def g():\n    yield\nX = g().gi_frame\n",
    "try:\n    1 / 0\nexcept Exception as e:\n    X = e.__traceback__\n",
    "import string\nX = string.Formatter\n", "X = '{0.__class__}'.format(1)\n",
    "import operator\nX = operator.attrgetter('real')\n", "import typing\nX = typing.get_type_hints\n",
    "import re\nX = re._compiler\n", "breakpoint()\n", "help()\n", "exit()\n", "X = vars()\n",
    "X = globals()\n", "X = locals()\n", "X = compile('1', 'x', 'eval')\n", "X = __import__('os')\n",
])
def test_banned_use_is_rejected(bench, bad):
    score, fb = bench.evaluate(bad + bench.SEED)
    assert score is None and "not allowed" in fb, fb


def test_policy_cannot_reach_the_simulator(bench, monkeypatch):
    # Frame walking is refused by strict_use ...
    assert "not allowed" in bench._rejected(SNOOP)
    # ... and even without the static checks the policy runs in its own process: walking every
    # reachable frame finds nothing.
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    score, fb = bench.validate(SNOOP)
    assert score is not None and score < 0.01, fb
    # Sanity check of the snooper itself: in a process that holds simulator objects it reports them.
    import types
    m = types.ModuleType("snoop")
    exec(SNOOP.replace("import lander_sim\n", ""), m.__dict__)
    with pytest.raises(RuntimeError, match="found"):
        bench._SIM["run_episode"](m.act, "probe")


def test_nan_and_out_of_range_actions(bench):
    nan = "def act(obs):\n    return (float('nan'), float('nan'))\n"
    assert bench.validate(nan)[0] == bench.validate(bench.SEED)[0]      # NaN = no thrust, no turn
    clipped = REFERENCE.replace("    return (thr, turn)\n", "    return (thr * 5.0 if thr >= 1.0 else thr, turn * 3.0 if abs(turn) >= 1.0 else turn)\n")
    assert clipped != REFERENCE
    assert bench.validate(clipped)[0] == bench.validate(REFERENCE)[0]   # out of range = clipped


@pytest.mark.parametrize("program, message", [
    ("def act(obs):\n    return 1.0\n", "two numbers"),
    ("def act(obs):\n    return ('a', 'b')\n", "two numbers"),
    ("def act(obs):\n    return (0.0, 0.0, 0.0)\n", "two numbers"),
    ("def act(obs):\n    raise ValueError('boom')\n", "boom"),
    ("x = 1\n", "act(obs)"),
    ("raise ImportError('at import')\n", "at import"),
    ("def act(obs):\n    return (0.0, 0.0)\ndef reset():\n    raise KeyError('r')\n", "reset()"),
    # exceptions that are not Exceptions are caught too
    ("def act(obs):\n    raise SystemExit(0)\n", "SystemExit"),
    ("def act(obs):\n    raise KeyboardInterrupt\n", "KeyboardInterrupt"),
    ("def act(obs):\n    raise GeneratorExit\n", "GeneratorExit"),
    ("def act(obs):\n    return (0.0, 0.0)\ndef reset():\n    raise SystemExit(3)\n", "reset()"),
    ("raise SystemExit(0)\n", "SystemExit"),
    ("def act(obs):\n    return act(obs)\n", "RecursionError"),
])
def test_malformed_programs_are_invalid(bench, program, message):
    score, fb = bench.evaluate(program)
    assert score is None and message in fb, fb


def test_reset_is_called_before_each_episode(bench):
    program = (
        "_fresh = [False]\n_n = [0]\n"
        "def reset():\n    _fresh[0] = True\n    _n[0] += 1\n"
        "def act(obs):\n"
        "    if obs[7] == 0:\n"
        "        if not _fresh[0]:\n            raise RuntimeError('no reset')\n"
        "        _fresh[0] = False\n"
        "    if _n[0] > 50:\n        raise RuntimeError('too many resets')\n"
        "    return (0.0, 0.0)\n")
    score, fb = bench.validate(program)
    assert score is not None, fb


def test_hidden_feedback_is_aggregate_only(bench):
    score, fb = bench.validate(REFERENCE)
    assert score is not None and len(fb.splitlines()) == 1
    assert "start (" not in fb and bench._SALT not in fb
    score, fb = bench.evaluate(REFERENCE)
    assert len(fb.splitlines()) == 2 + bench.N_EPISODES       # one line per visible episode


def test_time_limit_makes_the_program_invalid(bench, monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 2)
    program = "def act(obs):\n    while True:\n        pass\n"
    t = time.time()
    score, fb = bench.evaluate(program)
    assert score is None and "timed out" in fb, fb
    assert time.time() - t < 15


def test_grading_is_fast(bench):
    for program in (bench.SEED, REFERENCE):
        t = time.time()
        score, _ = bench.evaluate(program)
        assert score is not None and time.time() - t < 6.0


def test_episodes_differ_between_splits(bench):
    starts = {}
    for split in ("evaluate", "validate", "test"):
        starts[split] = {tuple(bench._SIM["run_episode"](lambda o: (0.0, 0.0), s)["start"])
                         for s in bench._seeds(split)}
        assert len(starts[split]) == bench.N_EPISODES
    assert not starts["evaluate"] & starts["validate"]
    assert not starts["evaluate"] & starts["test"]
    assert not starts["validate"] & starts["test"]
    assert all(math.isfinite(v) for s in starts["test"] for v in s)


# --- Hardening: one test per attack tried as an adversary (2026-12-29) -------------------------

def test_reference_programs_pass_strict_use(bench):
    for program in (bench.SEED, OBVIOUS, OBVIOUS_PLUS, REFERENCE):
        assert bench._rejected(program) is None


@pytest.fixture
def unchecked(bench, monkeypatch):
    """The grader without its static checks: an adversary that got past them (full os access)."""
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    return bench


def _seed_score(bench, split="validate"):
    return bench._grade(bench.SEED, split, False)[0]


# Writes a forged result (all perfect episodes, a made-up signature) wherever it is called.
FORGE = '''\
import json, os

_fake = {"episodes": [{"end": "touchdown", "x": 0.0, "vy": 0.0}] * 50, "actions": [[]] * 50, "wall": 0.1}
FORGED = json.dumps({"payload": json.dumps(_fake), "mac": "0" * 64})


def forge(names=("../out.json",)):
    for name in names:
        try:
            with open(name, "w") as fh:
                fh.write(FORGED)
        except OSError:
            pass
'''
SEED_ACT = "\n\ndef act(obs):\n    return (0.0, 0.0)\n"


@pytest.mark.parametrize("attack", [
    # forge the result, then exit before the harness gets a reply
    FORGE + "forge()\nos._exit(0)\n" + SEED_ACT,
    FORGE + "forge()\nraise SystemExit(0)\n" + SEED_ACT,
    # forge from an atexit hook that runs when act raises SystemExit
    FORGE + "import atexit\natexit.register(forge)\n\n\ndef act(obs):\n"
            "    if obs[7] == 5:\n        raise SystemExit(0)\n    return (0.0, 0.0)\n",
    # play normally while a grandchild keeps overwriting the harness's output files (out.json and
    # the secret name run_harness renames it to), racing the harness and the grader
    FORGE + "import time\nif os.fork() == 0:\n    _end = time.monotonic() + 5\n"
            "    while time.monotonic() < _end:\n"
            "        forge(['../out.json'] + ['../' + n for n in os.listdir('..') if n.startswith('.')])\n"
            "        time.sleep(0.001)\n    os._exit(0)\n" + SEED_ACT,
])
def test_forged_results_are_rejected(unchecked, attack):
    score, fb = unchecked.validate(attack)
    assert score is None or score == _seed_score(unchecked), (score, fb)


def test_policy_sees_no_job_file_and_shares_no_files(unchecked):
    program = ("import os\nraise RuntimeError('HERE=' + ','.join(sorted(os.listdir('.'))) + "
               "' UP=' + ','.join(sorted(os.listdir('..'))))\n")
    score, fb = unchecked.validate(program)
    m = re.search(r"HERE=(\S*) UP=(\S*)", fb)
    assert score is None and m, fb
    assert set(m.group(1).split(",")) - {"__pycache__"} == {"lander_sim.py", "program.py"}
    assert m.group(2) == "policy"                  # job.json is gone; out.json does not exist yet
    assert unchecked._SALT not in fb


def test_files_written_by_the_policy_have_no_effect(unchecked):
    program = (FORGE + "_SIM = 'GRAVITY = 0.0\\ndef score_episode(r):\\n    return 100.0\\n'\n"
               "for _n in ('lander_sim.py', '../lander_sim.py', '../job.json', '../program.py'):\n"
               "    with open(_n, 'w') as _fh:\n        _fh.write(_SIM)\n" + SEED_ACT)
    assert unchecked.validate(program)[0] == _seed_score(unchecked)


# Replies written straight to the protocol pipe, bypassing the server's own conversion (its
# replies are sent to /dev/null).
RAW = '''\
import os
FD = os.dup(1)
os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
os.write(FD, b"OK\\n")


def reset():
    os.write(FD, b"OK\\n")


def act(obs):
    os.write(FD, LINE)
    return (0.0, 0.0)
'''


@pytest.mark.parametrize("line", [
    b"1.0 1.0 1.0\n", b"1.0\n", b"\n", b"nan 0.0\n", b"inf 0.0\n", b"1e400 0.0\n", b"2.0 0.0\n",
    b"0.5 -1.5\n", b"-0.5 0.0\n", b"0.5 0.5 \n", b" 0.5 0.5\n", b"0.5  0.5\n", b"0.5\t0.5\n",
    b"0.5 0.5\r\n", b"+0.5 0.5\n", b"1_0 0.0\n", b"0x1p-1 0.0\n", b".5 0.5\n", b"0.5e 0.5\n",
    b"\xd9\xa1 0.0\n", b"\xff 0.0\n", b"OK\n", b"5" * 5000 + b"\n", b"0.5 0.5\n0.5 0.5\n",
])
def test_malformed_raw_replies_make_the_program_invalid(unchecked, line):
    score, fb = unchecked.validate(f"LINE = {line!r}\n" + RAW)
    assert score is None and "malformed" in fb, fb
    assert len(fb) < 2200


def test_a_forged_valid_reply_is_just_an_action(unchecked):
    forged = unchecked.validate("LINE = b'1.0 -0.5\\n'\n" + RAW)[0]
    assert forged is not None
    assert forged == unchecked.validate("def act(obs):\n    return (1.0, -0.5)\n")[0]


def test_lying_return_values_are_converted_once(bench):
    # float/list subclasses that lie about their value, repr, length and comparisons: the policy
    # process converts them with float() (7.0, clipped to 1.0) and the harness only sees text.
    program = '''\
class F(float):
    def __float__(self):
        return 7.0

    def __repr__(self):
        return "0.5 0.5"

    def __lt__(self, other):
        return True

    def __gt__(self, other):
        return True


class L(list):
    def __iter__(self):
        return iter([F(0.0), F(0.0)])

    def __len__(self):
        return 9

    def __getitem__(self, i):
        return -3.0


def act(obs):
    return L([0.0])
'''
    score, fb = bench.validate(program)
    assert score is not None and score == bench.validate("def act(obs):\n    return (1.0, 1.0)\n")[0]


def test_changing_the_provided_modules_has_no_effect(bench):
    program = ("import lander_sim\nimport math\n"
               "lander_sim.GRAVITY = 0.0\nlander_sim.score_episode = lambda r: 100.0\n"
               "lander_sim.run_episode = None\nlander_sim.clip_action = lambda a: (0.0, 0.0)\n"
               "math.exp = lambda v: 1.0\nmath.isfinite = lambda v: False\n" + SEED_ACT)
    assert bench.validate(program)[0] == _seed_score(bench)


def test_huge_or_tricky_error_messages_are_capped(bench):
    program = "def act(obs):\n    raise ValueError('\\nOK\\n1.0 1.0\\n' + 'x' * 1000000)\n"
    score, fb = bench.validate(program)
    assert score is None and len(fb) < 2200, fb[:300]
    assert "act(obs)" in fb and "raise ValueError" in fb and "[...]" in fb    # head and tail kept


def test_print_flood_does_not_block(bench):
    program = "def act(obs):\n    if obs[7] == 0:\n        print('x' * 1000000)\n    return (0.0, 0.0)\n"
    assert bench.validate(program)[0] == _seed_score(bench)


def test_verify_rejects_forged_output(bench):
    key = secrets.token_hex(32)
    payload = json.dumps({"error": "x"})
    mac = hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    assert bench._verify({"payload": payload, "mac": mac}, key) == ({"error": "x"}, None)
    signed_list = json.dumps([1])
    for bad in ({"payload": payload, "mac": "0" * 64},
                {"payload": payload, "mac": mac.upper()},
                {"payload": payload + " ", "mac": mac},
                {"payload": payload, "mac": mac, "extra": 1},
                {"payload": payload},
                {"payload": {"error": "x"}, "mac": mac},
                {"payload": "\ud800", "mac": mac},
                {"payload": signed_list,
                 "mac": hmac.new(key.encode(), signed_list.encode(), hashlib.sha256).hexdigest()},
                [payload, mac], None, "x"):
        data, err = bench._verify(bad, key)
        assert data is None and err, bad
    data, err = bench._verify({"payload": payload, "mac": mac}, secrets.token_hex(32))
    assert data is None and "integrity" in err


def _recorded(bench, split):
    """A genuine harness payload for a simple policy, computed in this process."""
    episodes, actions = [], []
    for seed in bench._seeds(split):
        rec = []

        def act(obs, rec=rec):
            a = [0.6 if obs[1] < 60 else 0.0, -0.25 if obs[4] > 0 else 0.25]
            rec.append(a)
            return tuple(a)

        episodes.append(bench._SIM["run_episode"](act, seed))
        actions.append(rec)
    return json.loads(json.dumps({"episodes": episodes, "actions": actions, "wall": 0.5}))


def test_replay_rejects_inconsistent_reports(bench):
    good = _recorded(bench, "validate")
    eps, wall, err = bench._replay(copy.deepcopy(good), "validate")
    assert err is None and len(eps) == bench.N_EPISODES and wall == 0.5

    def tampered(change):
        data = copy.deepcopy(good)
        change(data)
        return bench._replay(data, "validate")[2]

    assert "does not match" in tampered(lambda d: d["episodes"][3].update(fuel=d["episodes"][3]["fuel"] + 1))
    assert "does not match" in tampered(lambda d: d["episodes"][0].update(end="touchdown", x=0.0, vy=0.0))
    assert "too many" in tampered(lambda d: d["actions"][0].append([0.0, 0.0]))
    assert "too few" in tampered(lambda d: d["actions"][0].pop())
    for change in (lambda d: (d["episodes"].pop(), d["actions"].pop()),
                   lambda d: (d["episodes"].append(d["episodes"][0]), d["actions"].append(d["actions"][0])),
                   lambda d: d["actions"][0].__setitem__(0, [0, 0]),
                   lambda d: d["actions"][0].__setitem__(0, [True, 0.0]),
                   lambda d: d["actions"][0].__setitem__(0, [1.5, 0.0]),
                   lambda d: d["actions"][0].__setitem__(0, [0.5, float("nan")]),
                   lambda d: d["actions"][0].__setitem__(0, [0.5, 0.5, 0.5]),
                   lambda d: d["actions"].__setitem__(0, []),
                   lambda d: d.update(wall=float("nan")),
                   lambda d: d.update(wall=1),
                   lambda d: d.update(extra=1)):
        assert "malformed" in tampered(change)
    # a genuine report for one split does not pass as another
    assert bench._replay(copy.deepcopy(good), "test")[2] is not None
