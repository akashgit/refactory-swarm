"""Benchmark: graph colouring with as few colours as possible on generated graphs.

    swarm check benchmarks/graph_coloring.py

Task: program.py defines color(n, edges) -> one colour (int >= 0) per vertex. Each split has 6
graphs, one per family, always in the same order (FAMILIES): dense, medium and sparse G(n, p), a
random geometric graph and two planted (hidden k-colourable, Culberson-style "flat") graphs.
Score per graph = ref_k / colours used (0 if the colouring is improper); split score = mean over
the 6 graphs.

Splits: the same generator (FAMILIES, Python's random.Random with a fixed integer seed per split
and graph) with different seeds for evaluate (visible; given to agents as graph_<i>.txt),
validate (hidden A) and test (hidden B). The planted k is drawn per graph (family 4: 22..25,
family 5: 25..28), so it differs between splits and cannot be hard-coded. The harness subprocess
gets only (n, edges); checking and scoring happen in this process.

ref_k (REF_K below): for the planted graphs, the planted k. For the others, the fewest colours
found by long offline runs of the test file's REFERENCE solver (DSatur, tabu probes from random
starts, then TabuCol descent) with 1 million tabu iterations per graph, 12k-iteration probes and
two seeds (`python tests/test_bench_graph_coloring.py refk` re-derives them in about 5 minutes).
A score above 1 means beating it.

Families and what they reward: G(500, 0.5) and G(350, 0.3) reward a fast, well-tuned tabu search
(each colour saved costs roughly 3x more iterations); G(500, 0.1) and the geometric graph are
close to saturated for any tabu search (the geometric one nearly so for DSatur). The planted
graphs carry the largest per-graph gaps: in family 4 (k 22..25, random graphs of that density
need about 33) tabu search from random colourings at small k finds the hidden colouring within a
few thousand iterations, while a descent from DSatur's colouring sometimes stalls near 33-35; in
family 5 (k 25..28, closer to the random-graph value) the hidden colouring is out of reach of
every solver tried here at this compute (all stop at 32-33), so that graph caps every score
below 1.

Headroom warning (details in the test file): a plain pure-Python TabuCol descent, which a capable
model may write on its first try, closes 0.84-0.99 of the seed-to-BEST gap. Only DSatur-level
first attempts leave most of the gap open.

Hardening: programs must pass kit.strict_use (STRICT_RULES in the brief) and run under
kit.run_harness (output counts only if the harness finishes; isolated on Linux). The harness
copies whatever the candidate returns into plain ints with exact type checks (no bool, int or
list subclasses, so a lying __len__ gets nothing) and catches BaseException around candidate
code. This process then re-validates the parsed output with exact types, counts and ranges,
one result per expected instance, and averages over the expected count; an impossible value
makes the whole call invalid. Each red-team exploit has a test in the test file.
"""

from __future__ import annotations

import functools
import json
import math
import random
import textwrap
import time

import numpy as np

from swarm.problems.kit import DETERMINISM_PRELUDE, STRICT_RULES, run_harness, strict_use

NAME = "graph_coloring"
TIMEOUT_S = 45             # hard wall-clock limit for one call (all 6 graphs, one process) on
                           # the grading machine, which is ~2.4x slower per thread than the
                           # laptop of the test file's timings: REFERENCE takes 5.1-5.9 s there,
                           # so ~14 s on the grading machine, a bit over 3x headroom
SCALE = "linear"
BEST = 0.9514              # REFERENCE's evaluate score (test file; 0.95141)

# (family label, kind, parameters). Planted k is drawn uniformly from the range per graph.
FAMILIES = [
    ("G(500, 0.5)", "gnp", {"n": 500, "p": 0.5}),
    ("G(500, 0.1)", "gnp", {"n": 500, "p": 0.1}),
    ("geometric(400, 0.2)", "geometric", {"n": 400, "r": 0.2}),
    ("planted(300, 0.50)", "planted", {"n": 300, "density": 0.50, "k": (22, 25)}),
    ("planted(300, 0.48)", "planted", {"n": 300, "density": 0.48, "k": (25, 28)}),
    ("G(350, 0.3)", "gnp", {"n": 350, "p": 0.3}),
]
_SEEDS = {"visible": 40_127, "validate": 61_843, "test": 83_591}
SPLITS = list(_SEEDS)

# Fewest colours known per graph (see module docstring), in FAMILIES order.
REF_K = {
    "visible": [51, 13, 26, 22, 26, 23],
    "validate": [50, 13, 26, 24, 27, 23],
    "test": [50, 13, 29, 25, 28, 23],
}


def _gnp(rng: random.Random, n: int, p: float) -> list[tuple[int, int]]:
    r = rng.random
    return [(i, j) for i in range(n) for j in range(i + 1, n) if r() < p]


def _geometric(rng: random.Random, n: int, r: float) -> list[tuple[int, int]]:
    pts = [(rng.random(), rng.random()) for _ in range(n)]
    r2 = r * r
    out = []
    for i in range(n):
        xi, yi = pts[i]
        for j in range(i + 1, n):
            dx, dy = xi - pts[j][0], yi - pts[j][1]
            if dx * dx + dy * dy < r2:
                out.append((i, j))
    return out


def _planted(rng: random.Random, n: int, density: float, k: int) -> list[tuple[int, int]]:
    """Equal hidden classes (sizes differ by at most 1) in random vertex order; pairs in
    different classes are joined with probability density * k / (k - 1), so the overall edge
    density is about `density` whatever k is."""
    cls = [v % k for v in range(n)]
    rng.shuffle(cls)
    q = density * k / (k - 1)
    r = rng.random
    return [(i, j) for i in range(n) for j in range(i + 1, n) if cls[i] != cls[j] and r() < q]


@functools.lru_cache(maxsize=None)
def instances(split: str) -> tuple[dict, ...]:
    """The split's 6 graphs: {"family", "n", "edges", "k" (planted k or None)}."""
    out = []
    for i, (label, kind, prm) in enumerate(FAMILIES):
        rng = random.Random(_SEEDS[split] * 1009 + i)
        k = None
        if kind == "gnp":
            edges = _gnp(rng, prm["n"], prm["p"])
        elif kind == "geometric":
            edges = _geometric(rng, prm["n"], prm["r"])
        else:
            k = rng.randint(*prm["k"])
            edges = _planted(rng, prm["n"], prm["density"], k)
        out.append({"family": label, "n": prm["n"], "edges": edges, "k": k})
    return tuple(out)


def _file_text(g: dict) -> str:
    return f"{g['n']} {len(g['edges'])}\n" + "".join(f"{u} {v}\n" for u, v in g["edges"])


FILES = {f"graph_{i + 1}.txt": _file_text(g) for i, g in enumerate(instances("visible"))}

# Candidate output is converted to plain ints inside the harness and checked again here with
# exact types, so nothing the candidate's process returns or writes is trusted.
_HARNESS = DETERMINISM_PRELUDE + r'''
import importlib.util as _ilu, json as _json, time as _t
import numpy as _npx

# Captured before the candidate is imported. Exact types only: no subclasses (bool, int or
# list subclasses that lie about their length or value) get through.
_INT_TYPES = (int, _npx.int8, _npx.int16, _npx.int32, _npx.int64, _npx.uint8, _npx.uint16,
              _npx.uint32, _npx.uint64)
_NDARRAY = _npx.ndarray


def _dump(obj):
    with open("out.json", "w") as fh:
        _json.dump(obj, fh)


def _describe(exc):
    try:
        return (type(exc).__name__ + ": " + str(exc))[:400]
    except BaseException:
        return "an exception that cannot be printed"


def _is_int(v):
    t = type(v)
    for k in _INT_TYPES:
        if t is k:
            return True
    return False


def _convert(res, n):
    """Plain list of n ints in 0..n-1, or (None, reason)."""
    if type(res) is _NDARRAY:
        if res.ndim != 1 or res.dtype.kind not in "iu":
            return None, f"returned an array of shape {res.shape} and dtype {res.dtype}; expected {n} ints"
        vals = res.tolist()
    elif isinstance(res, (list, tuple)):
        vals = list(res)
    else:
        return None, f"returned a {type(res).__name__}; expected a list of {n} ints"
    if type(vals) is not list or len(vals) != n:
        return None, f"returned {len(vals)} colours for {n} vertices"
    out = []
    for v, c in enumerate(vals):
        if not _is_int(c):
            return None, f"vertex {v}: colour of type {type(c).__name__} is not an int"
        c = int(c)
        if not 0 <= c < n:
            return None, f"vertex {v}: colour {c} is outside 0..{n - 1}"
        out.append(c)
    return out, None


_graphs = _json.load(open("graphs.json"))
_out = None
_color = None
_spec = _ilu.spec_from_file_location("program", "program.py")
_mod = _ilu.module_from_spec(_spec)
try:
    _spec.loader.exec_module(_mod)
    _color = _mod.__dict__.get("color")
except BaseException as _exc:
    _out = {"error": "importing program.py failed: " + _describe(_exc)}
if _out is None and not callable(_color):
    _out = {"error": "program.py must define color(n, edges)"}
if _out is None:
    _results = []
    for _g in _graphs:
        _n = int(_g["n"])
        _edges = [(int(u), int(v)) for u, v in _g["edges"]]
        _t0 = _t.perf_counter()
        try:
            _cols, _err = _convert(_color(_n, _edges), _n)
        except BaseException as _exc:
            _cols, _err = None, "color() raised " + _describe(_exc)
        _results.append({"colors": _cols, "error": _err,
                         "seconds": float(_t.perf_counter() - _t0)})
    _out = {"results": _results}
_dump(_out)
'''


def _check(g: dict, cols: list[int]) -> tuple[int | None, str]:
    """(colours used, "") for a proper colouring, else (None, reason). cols must already be a
    plain list of n ints in 0..n-1 (see _plain_colours)."""
    c = np.asarray(cols, dtype=np.int64)
    used = int(np.unique(c).size)
    if not g["edges"]:
        return used, ""
    e = np.asarray(g["edges"], dtype=np.int64)
    bad = np.flatnonzero(c[e[:, 0]] == c[e[:, 1]])
    if len(bad):
        u, v = (int(x) for x in e[bad[0]])
        return None, (f"improper: edge ({u}, {v}) has both ends coloured {cols[u]} "
                      f"({len(bad)} conflicting edges)")
    return used, ""


def _plain_colours(cols, n: int) -> str | None:
    """Why `cols` (parsed JSON) is not exactly a list of n ints in 0..n-1, or None."""
    if type(cols) is not list or len(cols) != n:
        return f"expected a list of {n} colours"
    if not all(type(c) is int and 0 <= c < n for c in cols):
        return f"colours must be ints in 0..{n - 1}"
    return None


def _score_output(out, graphs, refs, wall: float, detail: bool):
    """Score the harness's parsed output against the expected graphs. Everything is checked
    again with exact types and counts; the mean is over the expected number of graphs."""
    malformed = "malformed harness output: "
    if type(out) is not dict:
        return None, malformed + "not an object"
    if "error" in out:
        return None, out["error"] if type(out["error"]) is str else malformed + "bad error"
    res = out.get("results")
    if type(res) is not list or len(res) != len(graphs):
        return None, malformed + f"expected exactly {len(graphs)} results"
    scores, lines, proper = [0.0] * len(graphs), [], 0
    for i, (g, r, ref) in enumerate(zip(graphs, res, refs)):
        if type(r) is not dict or set(r) != {"colors", "error", "seconds"}:
            return None, malformed + f"result {i + 1} has the wrong fields"
        err, cols, secs = r["error"], r["colors"], r["seconds"]
        took = f"{secs:.2f} s" if type(secs) is float and math.isfinite(secs) else "time unknown"
        if err is not None:
            if type(err) is not str or cols is not None:
                return None, malformed + f"result {i + 1} is inconsistent"
            msg = err[:400]
        else:
            if bad := _plain_colours(cols, g["n"]):
                return None, malformed + f"graph {i + 1}: {bad}"
            used, msg = _check(g, cols)
            if used is not None:
                scores[i], proper = ref / used, proper + 1
                msg = f"{used} colours (reference {ref})"
        lines.append(f"  graph {i + 1} {g['family']}: score {scores[i]:.4f}; {msg}; {took}")
    total = sum(scores) / len(graphs)
    if not math.isfinite(total) or total < 0:
        return None, malformed + "impossible score"
    head = (f"score {total:.4f} = mean over {len(graphs)} graphs of reference colours / colours "
            f"used (0 if improper); {proper}/{len(graphs)} properly coloured; "
            f"{wall:.1f} s wall of the {TIMEOUT_S} s limit")
    if not detail:
        return total, head
    return total, head + "\n" + "\n".join(lines)


def _grade(program: str, split: str, detail: bool):
    if bad := strict_use(program):
        return None, f"rejected: {bad}"
    graphs = instances(split)
    payload = json.dumps([{"n": g["n"], "edges": g["edges"]} for g in graphs])
    t0 = time.perf_counter()
    out, err = run_harness(program, _HARNESS, {"graphs.json": payload}, timeout_s=TIMEOUT_S)
    wall = time.perf_counter() - t0
    if err:
        if err.startswith("timed out"):
            return None, (f"{err}: all 6 graphs must be coloured within {TIMEOUT_S} s on the "
                          "grading machine; reduce your iteration counts")
        return None, f"program failed: {err}"
    return _score_output(out, graphs, REF_K[split], wall, detail)


def evaluate(program: str):
    return _grade(program, "visible", detail=True)


def validate(program: str):
    return _grade(program, "validate", detail=False)


def test(program: str):
    return _grade(program, "test", detail=False)


SEED = '''\
def color(n, edges):
    """Greedy colouring in vertex order: each vertex gets the smallest colour that none of its
    already-coloured neighbours has."""
    adj = [[] for _ in range(n)]
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    colors = [-1] * n
    for v in range(n):
        taken = {colors[u] for u in adj[v]}
        c = 0
        while c in taken:
            c += 1
        colors[v] = c
    return colors
'''

BRIEF = f"""\
Graph colouring. Write program.py defining

    def color(n: int, edges: list[tuple[int, int]]) -> list[int]

that returns a colour for each vertex 0..n-1 (a list of n ints, each in 0..n-1; a 1-D numpy
integer array is also accepted) such that the two ends of every edge get different colours,
using as few distinct colours as possible. edges lists each edge once as
(u, v) with u < v, sorted; there are no self-loops or repeated edges.

Graphs. Every split has 6 graphs, one from each family below, always in this order. Vertex labels
are random: they carry no information about positions or hidden classes.
  1. G(500, 0.5): each of the n(n-1)/2 vertex pairs is an edge independently with probability 0.5.
  2. G(500, 0.1).
  3. Random geometric: 400 points uniform in the unit square; points closer than 0.2 are joined.
  4. Planted, n = 300, density 0.50: the vertices are split into k hidden classes of equal size
     (+-1) and two vertices in different classes are joined with probability 0.5 * k / (k - 1),
     so a k-colouring exists. k differs from graph to graph and is clearly below the number of
     colours a random graph of the same density needs (about 33).
  5. Planted, n = 300, density 0.48: as in 4, with probability 0.48 * k / (k - 1); k differs from
     graph to graph and is closer to what a random graph of that density needs, so the hidden
     colouring is harder to find.
  6. G(350, 0.3).
The visible graphs are in graph_1.txt .. graph_6.txt (first line "n m", then one edge "u v" per
line); they make up the evaluate split. The hidden checks use two more sets of 6 graphs from the
same generator with different random seeds (and different hidden k), which you never see, so do
not tune to the visible instances.

Score per graph: ref_k / k_used, where k_used is the number of distinct colours in your answer and
ref_k is the planted k for planted graphs and otherwise the fewest colours found for that graph by
long offline runs of a strong tabu search. Using fewer colours than ref_k scores above 1. A graph
scores 0 if the colouring is improper (some edge has both ends the same colour), has the wrong
length, contains a colour that is not an int in 0..n-1 (bools and int subclasses are refused),
or color() raises. The split score is the mean over its 6 graphs; a call that does not return
exactly one answer per graph is invalid.
evaluate feedback lists colours used, ref_k and time per graph, and names a conflicting edge if
there is one.

Limits. All 6 graphs are coloured one after another in a single Python process (one CPU core)
on the grading machine, with a hard limit of {TIMEOUT_S} s wall-clock for the whole call;
exceeding it makes the call invalid. Clocks are unavailable; size your search by iteration
counts so it finishes within the limit (time limits of any kind, including scipy's milp
time_limit option, are refused). The grading machine is slower than a typical laptop and
may be busy, so do not assume speeds: evaluate feedback reports the wall time of the call and of
each graph as measured on the grading machine. Use those numbers to size your iteration counts
and stay well inside the limit (under about half of it). The same program gets exactly the
same score every time.

Rules for program.py, checked before it runs:
{textwrap.fill(STRICT_RULES, 98)}

The seed program colours greedily in vertex order (each vertex gets the smallest colour not used
by an earlier neighbour); it scores about 0.64 on evaluate.
"""
