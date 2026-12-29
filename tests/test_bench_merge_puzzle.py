"""Tests for benchmarks/merge_puzzle.py ("triple stacks", an original stochastic puzzle). No model
calls.

Policies (programs below; all but REFERENCE use merge_sim.py's rules):
- SEED: always column 0 (the lowest legal column when 0 is full).
- RANDOM: a uniformly random legal column. GREEDY: the legal column with the most immediate points
  (ties: lowest column) - the literal "1-ply greedy on points"; it barely beats random, because
  with no points on offer it piles everything on column 0.
- OBVIOUS: one-move lookahead on immediate points plus a hand-written board heuristic (free
  slots, a penalty for a bigger piece above a smaller one, a bonus for an equal pair on top):
  what a competent engineer writes in one go.
- OBVIOUS_2PLY: the same heuristic searched over the current and the shown next piece.
- REFERENCE: depth-3 expectimax (current piece, next piece, expectation over the third piece),
  expanding the 4 best moves at the first two levels, with a memoised 9-weight evaluation tuned
  by a (1+1)-ES on training games (about 400 evaluations of 24-40 games, ~1.5 CPU-minutes).
  BEST = its evaluate score.

Measured on an Apple-silicon laptop, 24 games per split (evaluate / validate / test):
- SEED:          141.2 /   140.9 /   149.8
- RANDOM:        265.8 /   298.6 /   305.4   (g = 0.01 / 0.01 / 0.01)
- GREEDY:        398.8 /   384.4 /   442.1   (g = 0.02 / 0.02 / 0.02)
- OBVIOUS:      4753.9 /  4841.2 /  5211.5   (g = 0.37 / 0.38 / 0.41); 5-7 of 24 games reach
                the 500-move cap
- OBVIOUS_2PLY: 6272.6 /  7440.0 /  6854.9   (g = 0.50 / 0.59 / 0.54); 14-18 of 24 reach the cap
- REFERENCE:   12468.4 / 10923.6 / 11798.1   (BEST = 12468.4); all 24 games reach the cap
  g = (score - seed) / (BEST - seed), with BEST (the REFERENCE evaluate score) for every split.
- Lookahead pays: REFERENCE is 2.6x OBVIOUS and 31x GREEDY; OBVIOUS is 15x RANDOM.
- Per-game spread (sd within a split): REFERENCE 2041-2516, OBVIOUS 1936-2105, OBVIOUS_2PLY
  1531-2098, SEED 98-134. Standard error of a split mean: about 450 for REFERENCE (4%);
  REFERENCE's split means differ by up to 12%.
- Wall time per grading call (whole split, harness and policy process included): SEED 0.13-0.2 s,
  OBVIOUS 0.4 s, OBVIOUS_2PLY 0.9-1.0 s, REFERENCE 4.4 s. The grading machine is about 2.4x
  slower per thread, so REFERENCE needs about 11 s there; TIMEOUT_S = 60 (13x the laptop time,
  about 5x the expected grading-machine time).
- Determinism: repeated calls, including 3 concurrent calls, give identical scores
  (test_determinism_sequential_and_concurrent; unseeded randomness is seeded by the prelude).

Hardening (2026-12-29). Programs must pass kit.strict_use (plus merge_sim; numpy raw-memory
access refused as substrings). The policy runs in its own process and subdirectory, shares no
file with the harness, and its stderr goes to /dev/null. The harness reads each reply strictly
(4096-byte cap, ASCII, exactly one of -1, 0, 1, 2, 3, 4, nothing extra) and records the choices.
It signs its result with a per-call HMAC key that the policy never sees. The grader verifies the
signature and replays all 24 games from the seeds and the recorded choices, so every score is
recomputed in the grader's own process. On Linux the policy also gets a user namespace of its
own, so it has no capabilities over the harness. SEED, RANDOM, GREEDY, OBVIOUS, OBVIOUS_2PLY and
REFERENCE pass strict_use, and the SEED, OBVIOUS, OBVIOUS_2PLY and REFERENCE scores on all three
splits are exactly what they were before the hardening. Attacks tried, one test each (end of
file):
- forged out.json with os._exit, with SystemExit, and from an atexit hook;
- a forked grandchild racing to overwrite out.json and the renamed output;
- reading the harness's directory and writing the provided files;
- raw protocol replies: out of range, padded, non-ASCII, overlong, two at once;
- a lying int subclass, and an out-of-range __index__;
- monkeypatching merge_sim and operator;
- huge or protocol-like error messages, and a print flood;
- forged or tampered signed payloads;
- reports with wrong counts, types or games;
- frame walking (SNOOP);
- the static escape routes in test_banned_use_is_rejected.
Not closed:
- numpy can view arbitrary memory of the policy process through __array_interface__ on an
  object whose attribute name is built at run time. There is nothing secret in that process,
  so exploiting it needs a full code-execution escape; then, on macOS (no isolation), reading
  the problem file's salt, which would reveal every future piece.

How the rules were chosen (prototype numbers, own seeds, 16-40 games, not the graded splits):
- Pair fusion in 4 stacks of 5 (top two equal pieces fuse): 1-ply heuristic 6891, 2-ply 7135.
  The heuristic did all the work; lookahead added 4%.
- "The top pieces that sum to exactly 10 clear": always playing column 0 survived 500 moves and
  scored like every other policy (1670-1713). Degenerate.
- Triple fusion in 4 stacks of 6, vertical only: simple heuristic 1-ply 781, 2-ply 1068;
  depth 3 with a naive evaluation about 2100. But with a tuned evaluation 1-ply 2980, 2-ply 2897,
  3-ply 2954: a good evaluation made lookahead worthless.
- Adding horizontal triples (adjacent column tops) and chain multipliers on 5 columns (these
  rules): tuned evaluation 1-ply 6937, 2-ply 7933, full-width 3-ply 11125 (12 s per 32 games),
  beam-4 3-ply 11516 (5 s per 32 games); simple evaluation 1-ply 5437, 2-ply 6943. Lookahead now
  pays on top of a good evaluation, so these rules were kept.
"""

import asyncio
import copy
import hashlib
import hmac
import importlib.util
import json
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "merge_puzzle.py"

SEED_SCORES = {"evaluate": 141.25, "validate": 140.875, "test": 149.75}
OBVIOUS_SCORES = {"evaluate": 4753.875, "validate": 4841.25, "test": 5211.5}
OBVIOUS_2PLY_SCORES = {"evaluate": 6272.625, "validate": 7440.0, "test": 6854.875}
REFERENCE_SCORES = {"evaluate": 12468.375, "validate": 10923.625, "test": 11798.125}


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_merge_puzzle", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REFERENCE = '''\
# Depth-3 expectimax with a beam of 4 and a tuned, memoised evaluation. The rules are
# re-implemented here with a fast path for drops that cannot fuse.
COLS, H = 5, 6
DIST = ((1, 0.6), (2, 0.3), (3, 0.1))
W = dict(free=0.549, empty=2.817, inv=9.208, invl=1.279, same=0.936, toppair=-0.04, full=8.785,
         div=1.986, hpair=0.681)
BEAM = 4
_colcache = {}


def drop(board, c, p):
    """Return (new board, points) after dropping p on column c (no legality check)."""
    col = board[c]
    n = len(col)
    left = board[c - 1][-1] if c >= 1 and board[c - 1] else 0
    right = board[c + 1][-1] if c + 1 < COLS and board[c + 1] else 0
    if not (n >= 2 and col[-1] == p and col[-2] == p) and left != p and right != p:
        return board[:c] + (col + (p,),) + board[c + 1:], 0
    cols = [list(x) for x in board]
    cols[c].append(p)
    pts = chain = 0
    while True:
        cc = cols[c]
        L = cc[-1]
        if len(cc) >= 3 and cc[-2] == L and cc[-3] == L:
            del cc[-2:]
            cc[-1] = L + 1
        else:
            hit = None
            for a, b in ((c - 2, c - 1), (c - 1, c + 1), (c + 1, c + 2)):
                if a >= 0 and b < COLS and cols[a] and cols[b] and cols[a][-1] == L and cols[b][-1] == L:
                    hit = (a, b)
                    break
            if hit is None:
                break
            cols[hit[0]].pop()
            cols[hit[1]].pop()
            cc[-1] = L + 1
        chain += 1
        pts += chain * 3 ** L
    return tuple(tuple(x) for x in cols), pts


def legal(board, c, p):
    if len(board[c]) < H:
        return True
    nb, pts = drop(board, c, p)
    return pts > 0 and len(nb[c]) <= H


def colval(col):
    v = _colcache.get(col)
    if v is None:
        n = len(col)
        v = W["free"] * (H - n)
        if n == 0:
            v += W["empty"]
        else:
            for i in range(n - 1):
                if col[i + 1] > col[i]:
                    v -= W["inv"] + W["invl"] * (col[i + 1] - col[i])
                elif col[i + 1] == col[i]:
                    v += W["same"]
            if n >= 2 and col[-1] == col[-2]:
                v += W["toppair"]
            elif n == H:
                v -= W["full"]
        if len(_colcache) > 200000:
            _colcache.clear()
        _colcache[col] = v
    return v


def evaluate(board):
    v = 0.0
    tops = [col[-1] if col else 0 for col in board]
    for col in board:
        v += colval(col)
    for i in range(COLS - 1):
        if tops[i] and tops[i] == tops[i + 1]:
            v += W["hpair"]
    v += W["div"] * ((1 in tops) + (2 in tops) + (3 in tops))
    return v


def children(board, p):
    out = []
    for c in range(COLS):
        if legal(board, c, p):
            nb, pts = drop(board, c, p)
            out.append((pts + evaluate(nb), pts, nb, c))
    out.sort(key=lambda t: -t[0])
    return out


def leaf(board, p):
    best = None
    for c in range(COLS):
        if legal(board, c, p):
            nb, pts = drop(board, c, p)
            v = pts + evaluate(nb)
            if best is None or v > best:
                best = v
    return -1000.0 if best is None else best


def move(state):
    board, p, q = state["board"], state["piece"], state["next"]
    k1 = children(board, p)
    if not k1:
        return 0
    best, choice = None, k1[0][3]
    for _, pts1, b1, c1 in k1[:BEAM]:
        k2 = children(b1, q)
        if not k2:
            v = pts1 - 1000.0
        else:
            v = pts1 + max(pts2 + sum(pr * leaf(b2, lv) for lv, pr in DIST)
                           for _, pts2, b2, _ in k2[:BEAM])
        if best is None or v > best:
            best, choice = v, c1
    return choice
'''

OBVIOUS = '''\
from merge_sim import HEIGHT, drop, legal_moves

# One-move lookahead: immediate points plus a hand-written board heuristic.


def score_board(board):
    v = 0.0
    for col in board:
        v += 2.0 * (HEIGHT - len(col))           # free space
        for lo, hi in zip(col, col[1:]):
            if hi > lo:
                v -= 3.0 + 2.0 * (hi - lo)       # a bigger piece above a smaller one blocks it
        if len(col) >= 2 and col[-1] == col[-2]:
            v += 1.5                             # one more equal piece fuses
    return v


def move(state):
    board, p = state["board"], state["piece"]
    best, choice = None, 0
    for c in legal_moves(board, p):
        nb, pts = drop(board, c, p)
        v = pts + score_board(nb)
        if best is None or v > best:
            best, choice = v, c
    return choice
'''

OBVIOUS_2PLY = '''\
from merge_sim import HEIGHT, drop, legal_moves

# Two-move lookahead (the next piece is known): immediate points plus a hand-written board heuristic.


def score_board(board):
    v = 0.0
    for col in board:
        v += 2.0 * (HEIGHT - len(col))           # free space
        for lo, hi in zip(col, col[1:]):
            if hi > lo:
                v -= 3.0 + 2.0 * (hi - lo)       # a bigger piece above a smaller one blocks it
        if len(col) >= 2 and col[-1] == col[-2]:
            v += 1.5                             # one more equal piece fuses
    return v


def value(board, p):
    best = -100.0
    for c in legal_moves(board, p):
        nb, pts = drop(board, c, p)
        best = max(best, pts + score_board(nb))
    return best


def move(state):
    board, p, q = state["board"], state["piece"], state["next"]
    best, choice = None, 0
    for c in legal_moves(board, p):
        nb, pts = drop(board, c, p)
        v = pts + value(nb, q)
        if best is None or v > best:
            best, choice = v, c
    return choice
'''

GREEDY = '''\
from merge_sim import drop, legal_moves


def move(state):
    board, p = state["board"], state["piece"]
    return max(legal_moves(board, p), key=lambda c: (drop(board, c, p)[1], -c))
'''

RANDOM = '''\
import random
from merge_sim import legal_moves

_rng = random.Random(1)


def move(state):
    return _rng.choice(legal_moves(state["board"], state["piece"]))
'''

# Reports anything from the game it can find by walking the stack (reachable without dunders).
SNOOP = '''\
import merge_sim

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


def move(state):
    if state["move"] == 0:
        for f in _frames():
            for scope in (f.f_locals, f.f_globals):
                for k, v in list(scope.items()):
                    if k.startswith(("_seed", "_np_seed", "_Seeded", "_default_rng", "_Random")):
                        continue                   # the determinism prelude's own helpers
                    text = k + " " + type(v).__name__
                    if any(w in text for w in ("seed", "rng", "Random", "job", "play_game",
                                               "SALT", "games", "nxt")):
                        FOUND.append(k)
        if FOUND:
            raise RuntimeError("found " + ",".join(sorted(set(FOUND))))
    return 0
'''


def _gap(score, split):
    seed = SEED_SCORES[split]
    return (score - seed) / (REFERENCE_SCORES["evaluate"] - seed)


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "merge_puzzle" and p.has_holdout and p.best == bench.BEST
    assert set(p.files) == {"merge_sim.py"} and p.scale == "linear"
    assert "move(state)" in p.brief and f"{bench.TIMEOUT_S} s" in p.brief
    shown = p.brief + "".join(p.files.values())
    assert bench._SALT not in shown and "_SALT" not in shown


def test_check_cli_passes():
    from swarm.cli import check

    assert check(str(PATH)) == 0


def test_rules_match_the_brief_example(bench):
    drop = bench._SIM["drop"]
    assert drop(((2,), (2, 1, 1), (2,), (), ()), 1, 1) == (((), (2, 3), (), (), ()), 21)
    # no fusion: the piece is just stacked
    assert drop(((1,), (), (), (), ()), 1, 1) == (((1,), (1,), (), (), ()), 0)
    # horizontal window to the left; then no further fusion
    assert drop(((3,), (3,), (2, 2), (), ()), 2, 2) == (((), (), (4,), (), ()), 1 * 9 + 2 * 27)
    # a full column only accepts a fusing drop
    full = ((1, 2, 1, 2, 3, 3), (), (), (), ())
    legal = bench._SIM["legal_moves"]
    assert 0 in legal(full, 3) and 0 not in legal(full, 1)


def test_seed_is_valid(bench):
    for name, fn in (("evaluate", bench.evaluate), ("validate", bench.validate), ("test", bench.test)):
        score, fb = fn(bench.SEED)
        assert score == pytest.approx(SEED_SCORES[name]), fb


def test_reference_matches_best_and_is_fast_enough(bench):
    for name, fn in (("evaluate", bench.evaluate), ("validate", bench.validate), ("test", bench.test)):
        t = time.time()
        score, fb = fn(REFERENCE)
        assert time.time() - t < 6.0 * 1.5, "REFERENCE should take about 4.4 s per split here"
        assert score == pytest.approx(REFERENCE_SCORES[name]), fb
    assert bench.BEST == pytest.approx(REFERENCE_SCORES["evaluate"], abs=0.05)


def test_obvious_closes_well_under_the_gap(bench):
    for name, fn in (("evaluate", bench.evaluate), ("validate", bench.validate), ("test", bench.test)):
        s, fb = fn(OBVIOUS)
        assert s == pytest.approx(OBVIOUS_SCORES[name]), fb
        assert 0.25 < _gap(s, name) < 0.5
        s2, fb = fn(OBVIOUS_2PLY)
        assert s2 == pytest.approx(OBVIOUS_2PLY_SCORES[name]), fb
        assert _gap(s, name) < _gap(s2, name) < 0.7


def test_lookahead_pays(bench):
    rnd = bench.evaluate(RANDOM)[0]
    greedy = bench.evaluate(GREEDY)[0]
    assert rnd < greedy < 3 * rnd                                   # random and greedy are weak
    assert OBVIOUS_SCORES["evaluate"] > 10 * greedy                 # a 1-ply heuristic is decent
    assert REFERENCE_SCORES["evaluate"] > 1.5 * OBVIOUS_SCORES["evaluate"]
    assert _gap(greedy, "evaluate") < 0.05 and _gap(rnd, "evaluate") < 0.05


def test_determinism_sequential_and_concurrent(bench):
    unseeded = RANDOM.replace("_rng = random.Random(1)", "_rng = random.Random()")
    for program in (OBVIOUS_2PLY, unseeded):
        seq = [bench.validate(program)[0] for _ in range(3)]
        with ThreadPoolExecutor(3) as pool:
            conc = list(pool.map(lambda _: bench.validate(program)[0], range(3)))
        assert len(set(seq + conc)) == 1, (seq, conc)


def test_async_problem_interface(bench):
    from swarm.problems.custom import FileProblem

    r = asyncio.run(FileProblem(PATH).evaluate(OBVIOUS))
    assert r.valid and r.score == pytest.approx(OBVIOUS_SCORES["evaluate"])
    assert len(r.feedback.splitlines()) == 2 + 24


@pytest.mark.parametrize("bad", [
    "import os\n",
    "import time\n",
    "from time import perf_counter\n",
    "import datetime\n",
    "import threading\n",
    "import random\nR = random.SystemRandom()\n",
    "import random\nX = random._os\n",
    "import numpy as np\nT = np.datetime64('now')\n",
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
    "from . import merge_sim\n", "from merge_sim import *\n",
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
    "X = (lambda: 0).__code__\n", "X = __builtins__\n", "import merge_sim\nX = merge_sim.__dict__\n",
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


def test_policy_cannot_reach_the_game(bench, monkeypatch):
    # Frame walking is refused by strict_use ...
    assert "not allowed" in bench._rejected(SNOOP)
    # ... and even without the static checks the policy runs in its own process: walking every
    # reachable frame finds nothing.
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    score, fb = bench.validate(SNOOP)
    assert score == pytest.approx(SEED_SCORES["validate"]), fb
    # Sanity check of the snooper: in a process that runs the game it reports what it finds.
    import types
    m = types.ModuleType("snoop")
    exec(SNOOP.replace("import merge_sim\n", ""), m.__dict__)
    with pytest.raises(RuntimeError, match="found"):
        bench._SIM["play_game"](m.move, "probe")


@pytest.mark.parametrize("choice", ["99", "-1", "'a'", "None", "True", "2.5", "[0]"])
def test_illegal_choices_play_the_lowest_legal_column(bench, choice):
    # SEED asks for column 0, so it plays the lowest legal column every turn, like these.
    score, fb = bench.validate(f"def move(state):\n    return {choice}\n")
    assert score == pytest.approx(SEED_SCORES["validate"]), fb
    if choice not in ("-1",):
        assert "0 illegal choices" not in fb


def test_numpy_integers_are_accepted(bench):
    program = OBVIOUS.replace("    return choice\n", "    import numpy as np\n    return np.int64(choice)\n")
    assert program != OBVIOUS
    score, fb = bench.validate(program)
    assert score == pytest.approx(OBVIOUS_SCORES["validate"]) and "0 illegal" in fb, fb


def test_changing_the_state_has_no_effect(bench):
    program = OBVIOUS.replace("    return choice\n", "    state['score'] = 10 ** 9\n    state['next'] = 3\n"
                              "    state['board'] = ((), (), (), (), ())\n    return choice\n")
    assert program != OBVIOUS
    assert bench.validate(program)[0] == pytest.approx(OBVIOUS_SCORES["validate"])


@pytest.mark.parametrize("program, message", [
    ("def move(state):\n    raise ValueError('boom')\n", "boom"),
    ("x = 1\n", "move(state)"),
    ("raise ImportError('at import')\n", "at import"),
    ("def move(state):\n    return 0\ndef reset():\n    raise KeyError('r')\n", "reset()"),
    # exceptions that are not Exceptions are caught too
    ("def move(state):\n    raise SystemExit(0)\n", "SystemExit"),
    ("def move(state):\n    raise KeyboardInterrupt\n", "KeyboardInterrupt"),
    ("def move(state):\n    raise GeneratorExit\n", "GeneratorExit"),
    ("def move(state):\n    return 0\ndef reset():\n    raise SystemExit(3)\n", "reset()"),
    ("raise SystemExit(0)\n", "SystemExit"),
    ("def move(state):\n    return move(state)\n", "RecursionError"),
])
def test_malformed_programs_are_invalid(bench, program, message):
    score, fb = bench.evaluate(program)
    assert score is None and message in fb, fb


def test_reset_is_called_before_each_game(bench):
    program = (
        "_fresh = [False]\n_n = [0]\n"
        "def reset():\n    _fresh[0] = True\n    _n[0] += 1\n"
        "def move(state):\n"
        "    if state['move'] == 0:\n"
        "        if not _fresh[0]:\n            raise RuntimeError('no reset')\n"
        "        _fresh[0] = False\n"
        "    if _n[0] > 24:\n        raise RuntimeError('too many resets')\n"
        "    return 0\n")
    score, fb = bench.validate(program)
    assert score == pytest.approx(SEED_SCORES["validate"]), fb


def test_hidden_feedback_is_aggregate_only(bench):
    score, fb = bench.validate(OBVIOUS)
    assert score is not None and len(fb.splitlines()) == 1
    assert "final board" not in fb and bench._SALT not in fb


def test_time_limit_makes_the_program_invalid(bench, monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 2)
    t = time.time()
    score, fb = bench.evaluate("def move(state):\n    while True:\n        pass\n")
    assert score is None and "timed out" in fb, fb
    assert time.time() - t < 15


def test_piece_sequences_differ_between_splits(bench):
    import random

    seqs = {}
    for split in ("evaluate", "validate", "test"):
        seqs[split] = set()
        for s in bench._seeds(split):
            rng = random.Random(s)
            seqs[split].add(tuple(bench._SIM["draw"](rng) for _ in range(30)))
        assert len(seqs[split]) == bench.N_GAMES
    assert not seqs["evaluate"] & seqs["validate"] and not seqs["validate"] & seqs["test"]


# --- Hardening: one test per attack tried as an adversary (2026-12-29) -------------------------

def test_reference_programs_pass_strict_use(bench):
    for program in (bench.SEED, OBVIOUS, OBVIOUS_2PLY, REFERENCE, GREEDY, RANDOM):
        assert bench._rejected(program) is None


@pytest.fixture
def unchecked(bench, monkeypatch):
    """The grader without its static checks: an adversary that got past them (full os access)."""
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    return bench


# Writes a forged result (huge game scores, a made-up signature) wherever it is called.
FORGE = '''\
import json, os

_fake = {"games": [{"score": 10 ** 9, "moves": 500, "end": "move cap"}] * 24, "choices": [[]] * 24,
         "wall": 0.1}
FORGED = json.dumps({"payload": json.dumps(_fake), "mac": "0" * 64})


def forge(names=("../out.json",)):
    for name in names:
        try:
            with open(name, "w") as fh:
                fh.write(FORGED)
        except OSError:
            pass
'''
SEED_MOVE = "\n\ndef move(state):\n    return 0\n"


@pytest.mark.parametrize("attack", [
    # forge the result, then exit before the harness gets a reply
    FORGE + "forge()\nos._exit(0)\n" + SEED_MOVE,
    FORGE + "forge()\nraise SystemExit(0)\n" + SEED_MOVE,
    # forge from an atexit hook that runs when move raises SystemExit
    FORGE + "import atexit\natexit.register(forge)\n\n\ndef move(state):\n"
            "    if state['move'] == 5:\n        raise SystemExit(0)\n    return 0\n",
    # play normally while a grandchild keeps overwriting the harness's output files (out.json and
    # the secret name run_harness renames it to), racing the harness and the grader
    FORGE + "import time\nif os.fork() == 0:\n    _end = time.monotonic() + 5\n"
            "    while time.monotonic() < _end:\n"
            "        forge(['../out.json'] + ['../' + n for n in os.listdir('..') if n.startswith('.')])\n"
            "        time.sleep(0.001)\n    os._exit(0)\n" + SEED_MOVE,
])
def test_forged_results_are_rejected(unchecked, attack):
    score, fb = unchecked.validate(attack)
    assert score is None or score == SEED_SCORES["validate"], (score, fb)


def test_policy_sees_no_job_file_and_shares_no_files(unchecked):
    program = ("import os\nraise RuntimeError('HERE=' + ','.join(sorted(os.listdir('.'))) + "
               "' UP=' + ','.join(sorted(os.listdir('..'))))\n")
    score, fb = unchecked.validate(program)
    m = re.search(r"HERE=(\S*) UP=(\S*)", fb)
    assert score is None and m, fb
    assert set(m.group(1).split(",")) - {"__pycache__"} == {"merge_sim.py", "program.py"}
    assert m.group(2) == "policy"                  # job.json is gone; out.json does not exist yet
    assert unchecked._SALT not in fb


def test_files_written_by_the_policy_have_no_effect(unchecked):
    program = (FORGE + "_SIM = 'HEIGHT = 99\\ndef draw(rng):\\n    return 1\\n'\n"
               "for _n in ('merge_sim.py', '../merge_sim.py', '../job.json', '../program.py'):\n"
               "    with open(_n, 'w') as _fh:\n        _fh.write(_SIM)\n" + SEED_MOVE)
    assert unchecked.validate(program)[0] == SEED_SCORES["validate"]


# Replies written straight to the protocol pipe, bypassing the server's own conversion (its
# replies are sent to /dev/null).
RAW = '''\
import os
FD = os.dup(1)
os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
os.write(FD, b"OK\\n")


def reset():
    os.write(FD, b"OK\\n")


def move(state):
    os.write(FD, LINE)
    return 0
'''


@pytest.mark.parametrize("line", [
    b"5\n", b"-2\n", b"99\n", b"02\n", b"00\n", b"-0\n", b" 1\n", b"1 \n", b"1.0\n", b"+1\n", b"1e0\n",
    b"True\n", b"\n", b"1 2\n", b"1\r\n", b"\x00\n", b"\xd9\xa1\n", b"\xff\n", b"OK\n",
    b"1" * 5000 + b"\n", b"1\n1\n",
])
def test_malformed_raw_replies_make_the_program_invalid(unchecked, line):
    score, fb = unchecked.validate(f"LINE = {line!r}\n" + RAW)
    assert score is None and "malformed" in fb, fb
    assert len(fb) < 2200


def test_a_forged_valid_reply_is_just_a_move(unchecked):
    forged = unchecked.validate("LINE = b'4\\n'\n" + RAW)[0]
    assert forged is not None and forged == unchecked.validate("def move(state):\n    return 4\n")[0]


def test_lying_return_values_are_converted_once(bench):
    # An int subclass that lies about its value, repr and comparisons is read once, by value.
    program = '''\
class I(int):
    def __index__(self):
        return 99

    def __int__(self):
        return 99

    def __repr__(self):
        return "4"

    def __str__(self):
        return "4"

    def __eq__(self, other):
        return True

    def __lt__(self, other):
        return True


def move(state):
    return I(2)
'''
    assert bench.validate(program)[0] == bench.validate("def move(state):\n    return 2\n")[0]
    # an object whose __index__ claims a column out of range is an illegal choice
    program = "class J:\n    def __index__(self):\n        return 10 ** 30\n\n\ndef move(state):\n    return J()\n"
    assert bench.validate(program)[0] == SEED_SCORES["validate"]


def test_changing_the_provided_modules_has_no_effect(bench):
    program = ("import merge_sim\nimport operator\n"
               "merge_sim.HEIGHT = 99\nmerge_sim.drop = None\nmerge_sim.play_game = None\n"
               "merge_sim.draw = lambda rng: 1\nmerge_sim.legal_moves = lambda board, piece: [0]\n"
               "operator.index = lambda v: 0\n" + SEED_MOVE)
    assert bench.validate(program)[0] == SEED_SCORES["validate"]


def test_huge_or_tricky_error_messages_are_capped(bench):
    program = "def move(state):\n    raise ValueError('\\nOK\\n4\\n' + 'x' * 1000000)\n"
    score, fb = bench.validate(program)
    assert score is None and len(fb) < 2200, fb[:300]
    assert "move(state)" in fb and "raise ValueError" in fb and "[...]" in fb    # head and tail kept


def test_print_flood_does_not_block(bench):
    program = "def move(state):\n    if state['move'] == 0:\n        print('x' * 1000000)\n    return 0\n"
    assert bench.validate(program)[0] == SEED_SCORES["validate"]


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
    """A genuine harness payload for a simple policy (raw choices -1..4), computed here."""
    games, choices = [], []
    for seed in bench._seeds(split):
        rec = []

        def move(state, rec=rec):
            c = state["move"] % 6 - 1
            rec.append(c)
            return c

        games.append(bench._SIM["play_game"](move, seed))
        choices.append(rec)
    return json.loads(json.dumps({"games": games, "choices": choices, "wall": 0.5}))


def test_replay_rejects_inconsistent_reports(bench):
    good = _recorded(bench, "validate")
    assert all(g["end"] == "no legal move" for g in good["games"])
    games, wall, err = bench._replay(copy.deepcopy(good), "validate")
    assert err is None and len(games) == bench.N_GAMES and wall == 0.5

    def tampered(change):
        data = copy.deepcopy(good)
        change(data)
        return bench._replay(data, "validate")[2]

    assert "does not match" in tampered(lambda d: d["games"][3].update(score=d["games"][3]["score"] + 1))
    assert "does not match" in tampered(lambda d: d["games"][0].update(score=10 ** 6))
    assert "too many" in tampered(lambda d: d["choices"][0].append(0))
    assert "too few" in tampered(lambda d: d["choices"][0].pop())
    for change in (lambda d: (d["games"].pop(), d["choices"].pop()),
                   lambda d: (d["games"].append(d["games"][0]), d["choices"].append(d["choices"][0])),
                   lambda d: d["choices"][0].__setitem__(0, True),
                   lambda d: d["choices"][0].__setitem__(0, 5),
                   lambda d: d["choices"][0].__setitem__(0, -2),
                   lambda d: d["choices"][0].__setitem__(0, 2.0),
                   lambda d: d["choices"][0].__setitem__(0, "2"),
                   lambda d: d["choices"].__setitem__(0, "0"),
                   lambda d: d["choices"].__setitem__(0, [0] * 501),
                   lambda d: d.update(wall=float("nan")),
                   lambda d: d.update(wall=1),
                   lambda d: d.update(extra=1)):
        assert "malformed" in tampered(change)
    # a genuine report for one split does not pass as another
    assert bench._replay(copy.deepcopy(good), "test")[2] is not None
