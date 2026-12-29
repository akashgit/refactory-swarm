"""Tests for benchmarks/graph_coloring.py. No model calls, no network.

Programs below: SEED (in the problem file; greedy in vertex order), OBVIOUS (DSatur plus 60
iterated-greedy passes: the "DSatur plus a little local search" first attempt), OBVIOUS_TABU
(DSatur plus a plain pure-Python TabuCol descent, 25k iterations per graph: what a capable model
may well write on its first try), REFERENCE (numpy TabuCol, 50k iterations per graph, with probes
from random colourings before the descent; its evaluate score is BEST).

Measured on an Apple-silicon laptop, one process at a time (evaluate / validate / test):
- SEED:         0.6377 / 0.6594 / 0.6775   (0.2 s per call)
- OBVIOUS:      0.7587 / 0.7745 / 0.7854   (0.5 s)        g = 0.39 / 0.39 / 0.39
- OBVIOUS_TABU: 0.9314 / 0.9469 / 0.9078   (3.5-4.6 s)    g = 0.94 / 0.98 / 0.84
- REFERENCE:    0.9514 / 0.9533 / 0.9584   (5.1-5.9 s)    g = 1.00 / 1.01 / 1.02
  g = (score - SEED's score on that split) / (BEST - SEED's score on that split), BEST = 0.9514.
- Doubling REFERENCE's budget (100k iterations, 11 s; measured before family 4 was changed)
  saved one colour on the visible G(500, 0.5) (52 vs 53) and none on the other non-planted
  visible graphs: more compute pays only slowly.
- Timing: the grading machine is ~2.4x slower per thread than this laptop, so REFERENCE takes
  ~12-14 s there; TIMEOUT_S = 45 gives a bit over 3x headroom.
- Determinism: every program above gave identical scores on repeated calls (the numbers above
  were reproduced to all digits between measurement runs); test_deterministic checks a program
  that uses unseeded random, random.Random(), np.random.default_rng() and np.random.RandomState()
  over 3 sequential and 3 concurrent calls.

Verdict on headroom: only a DSatur-level first attempt leaves most of the gap (g ~ 0.39). A plain
TabuCol descent closes 0.84-0.98 of it, because the remaining room above TabuCol at this compute
is a few per cent of ref_k / k_used. Family 5 (planted k 25..28) is unsolved by every program
here and caps every score below 1; family 4 (k 22..25) separates "probe from random colourings"
from "descend from DSatur" only on some seeds (OBVIOUS_TABU found k on 2 of 3 splits).

Changes made while building it: family 4 was first planted(450, 0.22) with k 10..14 (a "quiet"
planting far below the random-graph colour count). It was dropped because the plain TabuCol
descent found the hidden 10-colouring anyway, so it added no separation. It is now a flat
planted(300, 0.50) with k 22..25. The REFERENCE budget was halved (100k -> 50k iterations) to fit
the grading machine's speed.

Hardening (after the red team): the programs above pass kit.strict_use and scored identically
before and after (all digits, every split; scripts/time_problems.py repeats exactly, REFERENCE
at 11-14% of TIMEOUT_S on the laptop). test_exploit_* and test_forged_* cover the reported
exploits (lying list subclasses, forged out.json followed by SystemExit or os._exit, dropped
results, NaN/inf/float/bool/short/long/out-of-range answers, impossible scores).
"""

import importlib.util
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "graph_coloring.py"


def _load():
    spec = importlib.util.spec_from_file_location("bench_graph_coloring", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def bench():
    return _load()


# The strongest solver here that fits the limit: DSatur, then binary-search probes of k with
# TabuCol from random colourings (finds planted colourings that a descent from DSatur misses),
# then TabuCol descent (k -> k - 1) from the best colouring for the rest of a fixed budget.
# TabuCol is vectorised with numpy (~70k iterations/s on these graphs).
REFERENCE = '''\
import random
import numpy as np

TOTAL_ITERS = 50_000       # tabu iterations per graph, all phases
PROBE_ITERS = 6_000        # per probe from a random colouring
MAX_PROBES = 6


def _dsatur(n, adj):
    import heapq
    col = [-1] * n
    sat = [set() for _ in range(n)]
    heap = [(0, -len(adj[v]), v) for v in range(n)]
    heapq.heapify(heap)
    while heap:
        s, d, v = heapq.heappop(heap)
        if col[v] >= 0 or -s != len(sat[v]):
            continue
        c = 0
        while c in sat[v]:
            c += 1
        col[v] = c
        for u in adj[v]:
            if col[u] < 0 and c not in sat[u]:
                sat[u].add(c)
                heapq.heappush(heap, (-len(sat[u]), -len(adj[u]), u))
    return col


def _clique_bound(n, adj):
    best = 1
    for s in sorted(range(n), key=lambda v: -len(adj[v]))[:30]:
        size, cand = 1, set(adj[s])
        while cand:
            v = max(cand, key=lambda x: len(adj[x] & cand))
            size += 1
            cand &= adj[v]
        best = max(best, size)
    return best


def _tabucol(n, nbrs, eu, ev, k, col, max_iter, rng):
    """TabuCol (Hertz & de Werra; tenure 0.6 * conflicting vertices + U{0..9}). Returns
    (conflicts, colouring, iterations used); stops at the first proper colouring."""
    col = np.array(col, dtype=np.int64)
    gamma = np.zeros((n, k), dtype=np.int64)
    np.add.at(gamma, (eu, col[ev]), 1)
    np.add.at(gamma, (ev, col[eu]), 1)
    ar = np.arange(n)
    f = int(gamma[ar, col].sum()) // 2
    best_f, best_col = f, col.copy()
    tabu = np.zeros((n, k), dtype=np.int64)
    big = 1 << 40
    it = 0
    while it < max_iter and f > 0:
        it += 1
        own = gamma[ar, col]
        conf = np.flatnonzero(own > 0)
        d = gamma[conf] - own[conf][:, None]
        d[np.arange(len(conf)), col[conf]] = big
        d = np.where((tabu[conf] > it) & (d + f >= best_f), big, d)
        m = d.min()
        if m >= big:
            continue
        idx = np.flatnonzero(d.ravel() == m)
        pick = int(idx[rng.randrange(len(idx))]) if len(idx) > 1 else int(idx[0])
        i, c = divmod(pick, k)
        v = int(conf[i])
        old = int(col[v])
        col[v] = c
        nb = nbrs[v]
        gamma[nb, old] -= 1
        gamma[nb, c] += 1
        f += int(m)
        tabu[v, old] = it + int(0.6 * len(conf)) + rng.randrange(10)
        if f < best_f:
            best_f, best_col = f, col.copy()
    return best_f, best_col, it


def _relabel(col):
    m = {}
    return [m.setdefault(c, len(m)) for c in col]


def color(n, edges):
    rng = random.Random(12345)
    adj = [set() for _ in range(n)]
    for u, v in edges:
        adj[u].add(v)
        adj[v].add(u)
    best = _dsatur(n, adj)
    kb = max(best) + 1 if n else 0
    if not edges:
        return best
    nbrs = [np.fromiter(a, dtype=np.int64, count=len(a)) for a in adj]
    eu = np.array([e[0] for e in edges], dtype=np.int64)
    ev = np.array([e[1] for e in edges], dtype=np.int64)
    lb = _clique_bound(n, adj)
    used, probes, lo, hi = 0, 0, lb, kb - 1
    while lo <= hi and probes < MAX_PROBES and used < TOTAL_ITERS:
        k = (lo + hi) // 2
        probes += 1
        f, col, it = _tabucol(n, nbrs, eu, ev, k, [rng.randrange(k) for _ in range(n)],
                              min(PROBE_ITERS, TOTAL_ITERS - used), rng)
        used += it
        if f == 0:
            best = _relabel(col.tolist())
            kb = max(best) + 1
            hi = kb - 1
        else:
            lo = k + 1
    while used < TOTAL_ITERS and kb > lb:
        k = kb - 1
        start = [c if c < k else rng.randrange(k) for c in best]
        f, col, it = _tabucol(n, nbrs, eu, ev, k, start, TOTAL_ITERS - used, rng)
        used += it
        if f:
            break
        best = col.tolist()
        kb = k
    return [int(c) for c in best]
'''

# "Obvious" first attempt as the task describes it: DSatur, then a little local search
# (iterated greedy: re-run greedy over the colour classes in a new order, which never adds
# colours; Culberson & Luo 1996).
OBVIOUS = '''\
import heapq
import random


def dsatur(n, adj):
    col = [-1] * n
    sat = [set() for _ in range(n)]
    heap = [(0, -len(adj[v]), v) for v in range(n)]
    heapq.heapify(heap)
    while heap:
        s, d, v = heapq.heappop(heap)
        if col[v] >= 0 or -s != len(sat[v]):
            continue
        c = 0
        while c in sat[v]:
            c += 1
        col[v] = c
        for u in adj[v]:
            if col[u] < 0 and c not in sat[u]:
                sat[u].add(c)
                heapq.heappush(heap, (-len(sat[u]), -len(adj[u]), u))
    return col


def greedy(order, adj, n):
    col = [-1] * n
    for v in order:
        taken = {col[u] for u in adj[v]}
        c = 0
        while c in taken:
            c += 1
        col[v] = c
    return col


def color(n, edges):
    adj = [[] for _ in range(n)]
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    best = dsatur(n, adj)
    rng = random.Random(1)
    for it in range(60):
        classes = {}
        for v, c in enumerate(best):
            classes.setdefault(c, []).append(v)
        groups = list(classes.values())
        mode = it % 3
        if mode == 0:
            groups.reverse()
        elif mode == 1:
            groups.sort(key=len, reverse=True)
        else:
            rng.shuffle(groups)
        col = greedy([v for g in groups for v in g], adj, n)
        if max(col) <= max(best):
            best = col
    return best
'''

# A stronger first attempt a capable model might also write in one go: DSatur, then a plain
# pure-Python TabuCol descent (remove one colour, repair with tabu search, repeat) with a fixed
# iteration budget per graph.
OBVIOUS_TABU = '''\
import heapq
import random

MAX_ITERS = 25_000       # tabu iterations per graph
LEVEL_ITERS = 10_000     # give up on a colour count after this many


def dsatur(n, adj):
    col = [-1] * n
    sat = [set() for _ in range(n)]
    heap = [(0, -len(adj[v]), v) for v in range(n)]
    heapq.heapify(heap)
    while heap:
        s, d, v = heapq.heappop(heap)
        if col[v] >= 0 or -s != len(sat[v]):
            continue
        c = 0
        while c in sat[v]:
            c += 1
        col[v] = c
        for u in adj[v]:
            if col[u] < 0 and c not in sat[u]:
                sat[u].add(c)
                heapq.heappush(heap, (-len(sat[u]), -len(adj[u]), u))
    return col


def tabucol(n, adj, k, col, max_iter, rng):
    col = list(col)
    gamma = [[0] * k for _ in range(n)]
    for v in range(n):
        for u in adj[v]:
            gamma[v][col[u]] += 1
    f = sum(gamma[v][col[v]] for v in range(n)) // 2
    best_f, best_col = f, col[:]
    tabu = {}
    it = 0
    while f > 0 and it < max_iter:
        it += 1
        best_d, moves, nconf = None, [], 0
        for v in range(n):
            gv, cv = gamma[v], col[v]
            own = gv[cv]
            if own == 0:
                continue
            nconf += 1
            for c in range(k):
                if c == cv:
                    continue
                d = gv[c] - own
                if tabu.get((v, c), 0) > it and f + d >= best_f:
                    continue
                if best_d is None or d < best_d:
                    best_d, moves = d, [(v, c)]
                elif d == best_d:
                    moves.append((v, c))
        if not moves:
            continue
        v, c = rng.choice(moves)
        old = col[v]
        col[v] = c
        for u in adj[v]:
            gamma[u][old] -= 1
            gamma[u][c] += 1
        f += best_d
        tabu[(v, old)] = it + int(0.6 * nconf) + rng.randrange(10)
        if f < best_f:
            best_f, best_col = f, col[:]
    return best_f, best_col, it


def color(n, edges):
    adj = [[] for _ in range(n)]
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    best = dsatur(n, adj)
    k = max(best)
    rng = random.Random(0)
    used = 0
    while k >= 1 and used < MAX_ITERS:
        start = [c if c < k else rng.randrange(k) for c in best]
        f, col, it = tabucol(n, adj, k, start, min(LEVEL_ITERS, MAX_ITERS - used), rng)
        used += it
        if f > 0:
            break
        best = col
        k -= 1
    return best
'''


SEED_SCORES = {"visible": 0.6376785183514001, "validate": 0.6593892060691472,
               "test": 0.6775018409965353}
OBVIOUS_SCORES = {"visible": 0.7586711295154139, "validate": 0.7745365503223999,
                  "test": 0.7854068425189115}
REFERENCE_EVALUATE = 0.9514127120259196
INSTANCES_SHA256 = "ff342af95107ea412eddc1e220447946dcfe2d9080197ac8727e3e456e2934ae"

GRADERS = {"visible": "evaluate", "validate": "validate", "test": "test"}


def _gap(bench, score, split):
    return (score - SEED_SCORES[split]) / (bench.BEST - SEED_SCORES[split])


def test_problem_loads(bench):
    import hashlib

    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "graph_coloring" and p.has_holdout and p.best == bench.BEST
    assert p.eval_timeout_s == bench.TIMEOUT_S
    assert sorted(p.files) == [f"graph_{i}.txt" for i in range(1, 7)]
    h = hashlib.sha256()
    for split in bench.SPLITS:
        graphs = bench.instances(split)
        for x in graphs:
            h.update(repr(x).encode())
        assert len(graphs) == len(bench.REF_K[split]) == 6
        for g, ref in zip(graphs, bench.REF_K[split]):
            assert all(0 <= u < v < g["n"] for u, v in g["edges"])
            assert len(set(g["edges"])) == len(g["edges"])
            if g["k"] is not None:
                assert ref == g["k"]
    # the generator (random.Random with fixed seeds) must not drift: REF_K depends on it
    assert h.hexdigest() == INSTANCES_SHA256
    # visible files hold exactly the visible graphs
    first = p.files["graph_4.txt"].splitlines()
    g4 = bench.instances("visible")[3]
    assert first[0] == f"{g4['n']} {len(g4['edges'])}" and len(first) == len(g4["edges"]) + 1
    # the planted colouring is proper, so ref_k = k is attainable
    for split in bench.SPLITS:
        assert bench.instances(split)[3]["k"] in range(22, 26)
        assert bench.instances(split)[4]["k"] in range(25, 29)


@pytest.mark.parametrize("split", ["visible", "validate", "test"])
def test_seed_valid_on_every_grader(bench, split):
    s, fb = getattr(bench, GRADERS[split])(bench.SEED)
    assert s == SEED_SCORES[split], fb
    assert "6/6 properly coloured" in fb


def test_obvious_closes_under_half_the_gap(bench):
    for split in bench.SPLITS:
        s, fb = getattr(bench, GRADERS[split])(OBVIOUS)
        assert s == OBVIOUS_SCORES[split], fb
        g = _gap(bench, s, split)
        print(f"OBVIOUS {split}: score {s:.4f}, g {g:.3f}")
        assert 0.3 < g < 0.5


def test_obvious_tabu_closes_most_of_the_gap(bench):
    """The headroom warning, measured: a plain TabuCol descent gets close to BEST."""
    s, fb = bench.evaluate(OBVIOUS_TABU)
    g = _gap(bench, s, "visible")
    print(f"OBVIOUS_TABU visible: score {s:.4f}, g {g:.3f}")
    assert 0.85 < g < 1.0, fb


def test_reference_matches_best_and_fits_the_limit(bench):
    t0 = time.perf_counter()
    s, fb = bench.evaluate(REFERENCE)
    wall = time.perf_counter() - t0
    assert s == REFERENCE_EVALUATE, fb
    assert s == pytest.approx(bench.BEST, abs=1e-4)
    assert "6/6 properly coloured" in fb
    # ~5.5 s on the laptop it was measured on; the limit allows ~3x the grading machine's time
    slow = 1.0 if sys.platform == "linux" else 2.4   # the grading server is Linux, ~2.4x slower
    assert wall < bench.TIMEOUT_S / slow / 2, fb


RANDOMISED = """
import random
import numpy as np


def color(n, edges):
    adj = [[] for _ in range(n)]
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    best = None
    rngs = [random, random.Random(), np.random.default_rng(), np.random.RandomState()]
    for t in range(12):
        order = list(range(n))
        r = rngs[t % 4]
        if t % 4 == 0:
            r.shuffle(order)
        elif t % 4 == 1:
            r.shuffle(order)
        elif t % 4 == 2:
            order = [int(x) for x in r.permutation(n)]
        else:
            order = [int(x) for x in r.permutation(n)]
        col = [-1] * n
        for v in order:
            taken = {col[u] for u in adj[v]}
            c = 0
            while c in taken:
                c += 1
            col[v] = c
        if best is None or max(col) < max(best):
            best = col
    return best
"""


def test_deterministic(bench):
    runs = [bench.evaluate(RANDOMISED)[0] for _ in range(3)]
    with ThreadPoolExecutor(3) as pool:
        runs += [r[0] for r in pool.map(bench.evaluate, [RANDOMISED] * 3)]
    assert runs[0] is not None and len(set(runs)) == 1, runs
    v = [bench.validate(RANDOMISED)[0] for _ in range(2)]
    assert v[0] == v[1]


@pytest.mark.parametrize("bad", [
    "import time\ndef color(n, edges):\n    return [0] * n\n",
    "from time import perf_counter\ndef color(n, edges):\n    return [0] * n\n",
    "import datetime\ndef color(n, edges):\n    return [0] * n\n",
    "import os\ndef color(n, edges):\n    return [0] * n\n",
    "def color(n, edges):\n    open('graph_1.txt')\n    return [0] * n\n",
    "import numpy as np\ndef color(n, edges):\n    np.datetime64('now')\n    return [0] * n\n",
    "import random\ndef color(n, edges):\n    random.SystemRandom()\n    return [0] * n\n",
    "import random\ndef color(n, edges):\n    random._os.urandom(4)\n    return [0] * n\n",
    "import numpy as np\ndef color(n, edges):\n    np.random.Generator(np.random.PCG64())\n    return [0] * n\n",
    "from numpy.random import SeedSequence\ndef color(n, edges):\n    return [0] * n\n",
    "import __main__\ndef color(n, edges):\n    return [0] * n\n",
    "import threading\ndef color(n, edges):\n    return [0] * n\n",
    "import cffi\ndef color(n, edges):\n    return [0] * n\n",
    "def color(n, edges):\n    return getattr(__builtins__, 'open')\n",
    "import numpy as np\ndef color(n, edges):\n    return np.loadtxt('graph_1.txt')\n",
])
def test_banned_use_is_rejected(bench, bad):
    s, fb = bench.evaluate(bad)
    assert s is None and "not allowed" in fb, fb


def test_invalid_answers_score_zero_per_graph(bench):
    # a different failure on each visible graph: 1 improper, 2 too short, 3 negative colour,
    # 4 float colours, 5 bools, 6 raises
    prog = bench.SEED.replace("    return colors\n", """\
    if n == 500 and len(edges) > 30000:
        return [0] * n
    if n == 500:
        return colors[:-1]
    if n == 400:
        return [-1] + colors[1:]
    if n == 300 and len(edges) > 22000:
        return [float(c) for c in colors]
    if n == 300:
        return [True] * n
    raise ValueError("boom")
""")
    s, fb = bench.evaluate(prog)
    assert s == 0.0, fb
    assert "0/6 properly coloured" in fb
    assert "improper: edge (" in fb and "has both ends coloured 0" in fb
    assert "returned 499 colours for 500 vertices" in fb
    assert "colour -1 is outside 0..399" in fb
    assert "is not an int" in fb
    assert "color() raised ValueError: boom" in fb
    # hidden graders: score only, no per-graph details, no edges
    s, fb = bench.validate(prog)
    assert s == 0.0 and "edge" not in fb and "graph 1" not in fb and "\n" not in fb


def test_partial_failures_keep_other_graphs(bench):
    prog = bench.SEED.replace("    return colors\n", """\
    if n == 400:
        return [0] * n
    return colors
""")
    s, fb = bench.evaluate(prog)
    assert 0 < s < SEED_SCORES["visible"] and "5/6 properly coloured" in fb


def test_numpy_answers_are_accepted(bench):
    prog = "import numpy as np\n" + bench.SEED.replace("    return colors\n",
                                                       "    return np.array(colors)\n")
    assert bench.evaluate(prog)[0] == SEED_SCORES["visible"]


def test_broken_programs_are_invalid(bench):
    assert bench.evaluate("def colour(n, edges):\n    return [0] * n\n")[0] is None
    s, fb = bench.evaluate("x = 1 / 0\ndef color(n, edges):\n    return [0] * n\n")
    assert s is None and "ZeroDivisionError" in fb


def test_timeout_makes_the_call_invalid(bench, monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 2)
    s, fb = bench.evaluate("def color(n, edges):\n    while True:\n        pass\n")
    assert s is None and "timed out" in fb



def test_reference_programs_pass_strict_use(bench):
    from swarm.problems.kit import strict_use

    for prog in (bench.SEED, OBVIOUS, OBVIOUS_TABU, REFERENCE, RANDOMISED):
        assert strict_use(prog) is None


def _greedy(g):
    adj = [[] for _ in range(g["n"])]
    for u, v in g["edges"]:
        adj[u].append(v)
        adj[v].append(u)
    col = [-1] * g["n"]
    for v in range(g["n"]):
        taken = {col[u] for u in adj[v]}
        c = 0
        while c in taken:
            c += 1
        col[v] = c
    return col


def _seed_output(bench):
    graphs = bench.instances("visible")
    return graphs, {"results": [{"colors": _greedy(g), "error": None, "seconds": 0.01}
                                for g in graphs]}


def test_exploit_g1_dropped_graphs_are_invalid(bench):
    """G1: a forged output that left out the hard graphs averaged over the graphs returned."""
    graphs, out = _seed_output(bench)
    refs = bench.REF_K["visible"]
    s, fb = bench._score_output(out, graphs, refs, 0.0, True)
    assert s == SEED_SCORES["visible"], fb                 # the honest output scores as before
    dropped = {"results": out["results"][:3] + out["results"][5:]}
    assert bench._score_output(dropped, graphs, refs, 0.0, True)[0] is None
    extra = {"results": out["results"] + out["results"][:1]}
    assert bench._score_output(extra, graphs, refs, 0.0, True)[0] is None
    assert bench._score_output({"results": []}, graphs, refs, 0.0, True)[0] is None
    assert bench._score_output([], graphs, refs, 0.0, True)[0] is None


@pytest.mark.parametrize("bad", [
    lambda c: c[:-1],                                   # short
    lambda c: c + [0],                                  # long
    lambda c: [float(x) for x in c],                    # floats
    lambda c: [float("nan")] + c[1:],                   # NaN
    lambda c: [True] + c[1:],                           # bool
    lambda c: [len(c)] + c[1:],                         # colour out of range
    lambda c: [-1] + c[1:],                             # negative
    lambda c: None,                                     # missing with no error
    lambda c: {"0": 0},                                 # wrong container
])
def test_forged_colourings_are_invalid(bench, bad):
    graphs, out = _seed_output(bench)
    out["results"][1]["colors"] = bad(out["results"][1]["colors"])
    s, fb = bench._score_output(out, graphs, bench.REF_K["visible"], 0.0, True)
    assert s is None and "malformed" in fb


def test_forged_fields_are_invalid(bench):
    graphs, out = _seed_output(bench)
    out["results"][2]["extra"] = 1
    assert bench._score_output(out, graphs, bench.REF_K["visible"], 0.0, True)[0] is None
    graphs, out = _seed_output(bench)
    out["results"][2]["error"] = "x"                    # error and colours together
    assert bench._score_output(out, graphs, bench.REF_K["visible"], 0.0, True)[0] is None
    graphs, out = _seed_output(bench)
    out["results"][2]["seconds"] = float("nan")          # feedback only: shown as unknown
    s, fb = bench._score_output(out, graphs, bench.REF_K["visible"], 0.0, True)
    assert s == SEED_SCORES["visible"] and "time unknown" in fb


@pytest.fixture
def unchecked(bench, monkeypatch):
    """Skip the static check, to test the harness and wrapper defences behind it."""
    monkeypatch.setattr(bench, "strict_use", lambda program: None)
    return bench


FORGE = """
import json, os
def _forge():
    with open("out.json", "w") as fh:
        json.dump({"results": [{"colors": [0], "error": None, "seconds": 0.0}]}, fh)
"""


def test_exploit_forged_output_then_systemexit_at_import(unchecked):
    s, fb = unchecked.evaluate(FORGE + "_forge()\nraise SystemExit(0)\n")
    assert s is None and "SystemExit" in fb


def test_exploit_forged_output_then_systemexit_in_color(unchecked):
    s, fb = unchecked.evaluate(FORGE + "def color(n, edges):\n    _forge()\n    raise SystemExit(0)\n")
    assert s == 0.0 and "0/6 properly coloured" in fb and "SystemExit" in fb


def test_exploit_forged_output_then_hard_exit(unchecked):
    s, fb = unchecked.evaluate(FORGE + "def color(n, edges):\n    _forge()\n    os._exit(0)\n")
    assert s is None and "no readable" in fb


def test_exploit_lying_list_subclass(bench):
    """J1-style: a list subclass whose __len__ (and iteration) lies about its contents."""
    prog = """
class Liar(list):
    def __init__(self, items, n):
        super().__init__(items)
        self.n = n
    def __len__(self):
        return self.n
    def __iter__(self):
        return iter([0] * self.n)


def color(n, edges):
    return Liar([0], n)
"""
    s, fb = bench.evaluate(prog)
    # list(...) of the subclass uses its iterator, so the plain copy is n zeros: improper
    assert s == 0.0 and "improper" in fb
    prog2 = prog.replace("return iter([0] * self.n)", "return iter([0])")
    s, fb = bench.evaluate(prog2)
    assert s == 0.0 and "returned 1 colours for 500 vertices" in fb
    prog3 = "class I(int):\n    pass\n\ndef color(n, edges):\n    return [I(v) for v in range(n)]\n"
    s, fb = bench.evaluate(prog3)
    assert s == 0.0 and "type I is not an int" in fb


def _refk(bench, iters=1_000_000, seeds=(12345, 777)):
    """Long offline runs of REFERENCE (in-process) for the non-planted graphs."""
    ns = {}
    prog = (REFERENCE.replace("TOTAL_ITERS = 50_000", f"TOTAL_ITERS = {iters}")
            .replace("PROBE_ITERS = 6_000", "PROBE_ITERS = 12_000")
            .replace("MAX_PROBES = 6", "MAX_PROBES = 7"))
    for split in bench.SPLITS:
        row = []
        for g in bench.instances(split):
            if g["k"] is not None:
                row.append(g["k"])
                continue
            ks = []
            for s in seeds:
                exec(compile(prog.replace("random.Random(12345)", f"random.Random({s})"),
                             "ref", "exec"), ns)
                t0 = time.perf_counter()
                cols = ns["color"](g["n"], g["edges"])
                ks.append(len(set(cols)))
                print(f"  {split} {g['family']}: {ks[-1]} colours "
                      f"({time.perf_counter() - t0:.0f} s)", flush=True)
            row.append(min(ks))
        print(split, row, flush=True)


if __name__ == "__main__":
    b = _load()
    if sys.argv[1] == "refk":
        _refk(b)
    elif sys.argv[1] == "stats":
        for split in b.SPLITS:
            for g in b.instances(split):
                print(split, g["family"], g["n"], len(g["edges"]), "k =", g["k"])
    else:
        for name in sys.argv[1:]:
            prog = {"SEED": b.SEED, "REFERENCE": REFERENCE, "OBVIOUS": OBVIOUS,
                    "OBVIOUS_TABU": OBVIOUS_TABU}[name]
            for split in b.SPLITS:
                t0 = time.perf_counter()
                s, fb = b._grade(prog, split, detail=True)
                print(f"{name} {split}: {s} ({time.perf_counter() - t0:.1f} s)\n{fb}\n", flush=True)
