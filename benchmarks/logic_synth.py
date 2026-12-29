"""Benchmark: logic synthesis. Build each boolean function from as few 2-input gates as possible.

    uv run swarm check benchmarks/logic_synth.py

Task: program.py defines `synth(n, outputs) -> circuit`. It is called once per function: n inputs
(6 to 10) and 1 to 4 outputs given as truth tables (ints of 2^n bits). The circuit uses AND, OR,
XOR (cost 1 each) and NOT (free); its cost is the number of AND/OR/XOR gates the outputs depend
on. The grader simulates the circuit on all 2^n inputs: a function with any wrong output bit
scores 0. Otherwise it scores ref / cost, where ref is the smallest circuit we know for it.
Split score = mean over the split's 16 functions. Gate counts are exact, so scores are
identical on every machine and every call.

Functions come from `make_split(seed)` in SIM_SRC (given to agents as logic_sim.py): 8
structured families (adders, comparators, popcount/threshold, multiplexers, sparse SOPs, random
multi-level circuits, multipliers, small adders mixed with random logic), with inputs permuted
and complemented. The three splits use different 64-bit seeds derived from a hash, which agents
never see.
    evaluate  visible split (in functions.json; per-function results in the feedback)
    validate  hidden split A (score only)
    test      hidden split B (score only)

ref: for every function, the smallest of the generator's own circuit ("known"), long offline
runs of REFERENCE (local search over variable order and expansion types, 2 x 4000 evaluations)
and the baseline programs in tests/test_bench_logic_synth.py. The values are fixed below (REF).

Grading. (1) kit.strict_use (import allowlist, no I/O, clocks, introspection or `id`) rejects
the source. (2) A fresh process (kit.run_harness: wrapper, session kill, DETERMINISM_PRELUDE,
Linux isolation where available) runs synth() on each function of the split, rebuilds every
circuit from exact built-in types (no bool, numpy ints or subclasses), and returns one entry per
function as JSON; any exception in synth, BaseException included, fails only that function.
(3) This process re-validates the JSON with exact types (one entry per expected function,
operands in range), simulates and counts each circuit with the trusted code in SIM_SRC, treats a
gate count below the proven bound (support - 1) as invalid, and averages over the 16 expected
functions. The candidate sees the truth tables it must build (that is the input) but not the
generator seeds, the ref values of hidden functions or anything else.

Measured numbers (seed / baselines / reference, wall times, determinism) are in
tests/test_bench_logic_synth.py. BEST is the evaluate score of REFERENCE there.
"""

from __future__ import annotations

import functools
import hashlib
import json
import textwrap
import threading

from swarm.problems.kit import DETERMINISM_PRELUDE, STRICT_RULES, run_harness, strict_use

NAME = "logic_synth"
TIMEOUT_S = 30
SCALE = "linear"   # scores are mean ratios in (0, ~1]
BEST = 0.9089   # evaluate score of REFERENCE in tests/test_bench_logic_synth.py

SIM_SRC = r'''"""logic_synth: the function generator, the circuit checker and the gate count. The grader uses
exactly this code.

    import json, logic_sim as L
    fns = L.read_functions(open("functions.json").read())   # the visible split
    fn = fns[0]                        # {"n", "outputs" (truth tables as ints), "family", "known"}
    gates, err = L.check_circuit(fn["n"], fn["outputs"], circuit)   # err is None if correct
    L.make_split(777)                  # 16 functions like a graded split (any seed you like)

Truth tables: an int with 2^n bits; bit m is the output for the input assignment x_j = (m >> j) & 1.
Circuits: {"gates": [[op, a] or [op, a, b], ...], "outputs": [signal, ...]}. Signals 0..n-1 are
the inputs x_0..x_{n-1}; gate k (0-based) is signal n + k and may only use earlier signals.
op is "AND", "OR", "XOR" (cost 1 each) or "NOT" (one operand, cost 0). Cost = number of
AND/OR/XOR gates that some output depends on. "known" is the size of the circuit the generator
built the function from (an upper bound on the optimum, often far from it).
"""
import json
import random

OPS = {"AND": 2, "OR": 2, "XOR": 2, "NOT": 1}
MAX_GATES = 20000
FAMILIES = ("adder", "compare", "count", "mux", "sop", "circuit", "mult", "mixed")
WEIGHTS = {"adder": 2, "compare": 2, "count": 2, "mux": 1, "sop": 1, "circuit": 3, "mult": 2,
           "mixed": 3}     # functions per family in a split (16)


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    tt = 0
    for k in range(0, 1 << n, 2 * half):
        tt |= block << k
    return tt


def full_mask(n):
    return (1 << (1 << n)) - 1


def check_circuit(n, outputs, circuit):
    """Simulate `circuit` on all 2^n inputs. Returns (cost, None) if every output matches its
    truth table, else (None, reason)."""
    if type(circuit) is not dict:
        return None, "the circuit must be a dict with 'gates' and 'outputs'"
    gates, outs = circuit.get("gates"), circuit.get("outputs")
    if type(gates) not in (list, tuple) or type(outs) not in (list, tuple):
        return None, "'gates' and 'outputs' must be lists"
    if len(gates) > MAX_GATES:
        return None, f"{len(gates)} gates; the limit is {MAX_GATES}"
    if len(outs) != len(outputs):
        return None, f"{len(outs)} outputs, expected {len(outputs)}"
    mask = full_mask(n)
    val = [var_tt(n, j) for j in range(n)]
    for k, g in enumerate(gates):
        if (type(g) not in (list, tuple) or not g or type(g[0]) is not str or g[0] not in OPS
                or len(g) != OPS[g[0]] + 1):
            return None, f"gate {k}: expected [op, a] for NOT or [op, a, b] for AND/OR/XOR, got {g!r:.60}"
        for a in g[1:]:
            if type(a) is not int or not 0 <= a < n + k:
                return None, f"gate {k}: operand {a!r:.20} is not an earlier signal (0..{n + k - 1})"
        op = g[0]
        if op == "NOT":
            val.append(mask ^ val[g[1]])
        elif op == "AND":
            val.append(val[g[1]] & val[g[2]])
        elif op == "OR":
            val.append(val[g[1]] | val[g[2]])
        else:
            val.append(val[g[1]] ^ val[g[2]])
    for i, (s, want) in enumerate(zip(outs, outputs)):
        if type(s) is not int or not 0 <= s < len(val):
            return None, f"output {i}: {s!r:.20} is not a signal"
        if val[s] != want:
            wrong = bin(val[s] ^ want).count("1")
            return None, f"output {i} is wrong on {wrong} of {1 << n} input assignments"
    live, stack = set(), [s for s in outs if s >= n]
    while stack:
        s = stack.pop()
        if s in live:
            continue
        live.add(s)
        stack.extend(a for a in gates[s - n][1:] if a >= n)
    return sum(1 for s in live if gates[s - n][0] != "NOT"), None


class _Builder:
    """Builds a function from gates, hashing on truth tables (NOT is free, so f and ~f are one
    signal). cost(outputs) is the size of the circuit built: an upper bound on the optimum."""

    def __init__(self, n, rng):
        self.n, self.mask, self.rng = n, full_mask(n), rng
        self.x = [var_tt(n, j) for j in range(n)]
        self.made = {min(t, self.mask ^ t): () for t in self.x}   # canonical tt -> operands

    def _new(self, t, a, b):
        key = min(t, self.mask ^ t)
        if key not in self.made:
            self.made[key] = (min(a, self.mask ^ a), min(b, self.mask ^ b))
        return t

    def cost(self, outs):
        """Gates in the cone of `outs` of the circuit built so far."""
        seen, stack = set(), [min(t, self.mask ^ t) for t in outs]
        while stack:
            k = stack.pop()
            if k in seen or not self.made[k]:
                continue
            seen.add(k)
            stack.extend(self.made[k])
        return len(seen)

    def AND(self, a, b):
        return self._new(a & b, a, b)

    def OR(self, a, b):
        return self._new(a | b, a, b)

    def XOR(self, a, b):
        return self._new(a ^ b, a, b)

    def NOT(self, a):
        return self.mask ^ a

    def inputs(self, k):
        """k distinct inputs in random order, each negated with probability 1/2."""
        idx = self.rng.sample(range(self.n), k)
        return [self.x[j] if self.rng.random() < 0.5 else self.NOT(self.x[j]) for j in idx]

    def maj(self, a, b, c):
        t = self.XOR(a, b)
        return self.OR(self.AND(a, b), self.AND(c, t)), t

    def add(self, a, b, cin=None):
        """Ripple-carry sum bits of equal-length bit lists a, b (LSB first); returns k+1 bits."""
        out, c = [], cin
        for x, y in zip(a, b):
            if c is None:
                out.append(self.XOR(x, y))
                c = self.AND(x, y)
            else:
                nc, t = self.maj(x, y, c)
                out.append(self.XOR(t, c))
                c = nc
        return out + [c]

    def cube_sop(self, lits, ncubes, width):
        cubes = []
        for _ in range(ncubes):
            ls = self.rng.sample(lits, min(width(), len(lits)))
            ls = [l if self.rng.random() < 0.5 else self.NOT(l) for l in ls]
            t = ls[0]
            for l in ls[1:]:
                t = self.AND(t, l)
            cubes.append(t)
        return cubes

    def or_all(self, ts):
        t = ts[0]
        for u in ts[1:]:
            t = self.OR(t, u)
        return t


def _family(b, fam):
    rng, n = b.rng, b.n
    if fam == "adder":                      # top sum bits of a k-bit adder, n = 2k
        x = b.inputs(n)
        s = b.add(x[:n // 2], x[n // 2:])
        m = rng.randint(1, 4)
        return s[-m:]
    if fam == "compare":                    # a < b, a == b, a > b (k-bit, n = 2k)
        x = b.inputs(n)
        a, c = x[:n // 2], x[n // 2:]
        lt, eq = None, None
        for i in range(n // 2 - 1, -1, -1):  # MSB first
            e = b.NOT(b.XOR(a[i], c[i]))
            l = b.AND(b.NOT(a[i]), c[i])
            lt = l if lt is None else b.OR(lt, b.AND(eq, l))
            eq = e if eq is None else b.AND(eq, e)
        gt = b.NOT(b.OR(lt, eq))
        outs = [lt, eq, gt]
        return rng.sample(outs, rng.randint(1, 3))
    if fam == "count":                      # bits of popcount(x), or popcount(x) >= t
        cols, res, w = {0: b.inputs(n)}, [], 0
        while w in cols:
            col = cols.pop(w)
            while len(col) >= 3:
                p, q, r = col.pop(), col.pop(), col.pop()
                c, t = b.maj(p, q, r)
                col.insert(0, b.XOR(t, r))
                cols.setdefault(w + 1, []).append(c)
            if len(col) == 2:
                cols.setdefault(w + 1, []).append(b.AND(col[0], col[1]))
                col = [b.XOR(col[0], col[1])]
            res.append(col[0])
            w += 1
        if rng.random() < 0.5:
            return rng.sample(res, min(len(res), rng.randint(1, 4)))
        t, g = rng.randint(2, n - 2), None   # g None: constant true
        for i, r in enumerate(res):
            if (t >> i) & 1:
                g = r if g is None else b.AND(r, g)
            elif g is not None:
                g = b.OR(r, g)
        return [g]
    if fam == "mux":                        # 4:1 multiplexers sharing two select inputs
        x = b.inputs(n)
        s0, s1, rest = x[0], x[1], x[2:]
        outs = []
        for _ in range(rng.randint(1, 3)):
            data = []
            for _ in range(4):
                k = rng.randint(1, 2)
                ls = rng.sample(rest, k)
                t = ls[0]
                for l in ls[1:]:
                    t = (b.AND if rng.random() < 0.5 else b.XOR)(t, l)
                data.append(t)
            m0 = b.OR(b.AND(b.NOT(s0), data[0]), b.AND(s0, data[1]))
            m1 = b.OR(b.AND(b.NOT(s0), data[2]), b.AND(s0, data[3]))
            outs.append(b.OR(b.AND(b.NOT(s1), m0), b.AND(s1, m1)))
        return outs
    if fam == "sop":                        # sparse SOPs sharing a pool of cubes
        pool = b.cube_sop(b.x, rng.randint(5, 10), lambda: rng.randint(2, 5))
        return [b.or_all(rng.sample(pool, rng.randint(2, min(6, len(pool)))))
                for _ in range(rng.randint(1, 3))]
    if fam == "circuit":                    # random multi-level AND/OR/XOR circuit
        nodes = b.inputs(n)
        unused = list(nodes)
        for _ in range(rng.randint(2 * n, 4 * n)):
            a = unused.pop(0) if unused else nodes[-1 - min(len(nodes) - 1, int(rng.expovariate(0.15)))]
            c = nodes[-1 - min(len(nodes) - 1, int(rng.expovariate(0.08)))]
            if c == a:
                c = nodes[rng.randrange(len(nodes))]
            op = rng.choices((b.AND, b.OR, b.XOR), (0.4, 0.3, 0.3))[0]
            t = op(a if rng.random() < 0.7 else b.NOT(a), c)
            nodes.append(t)
            unused.append(t)
        return nodes[-rng.randint(1, 4):]
    if fam == "mult":                       # middle/high bits of a k x k multiplier, n = 2k
        x = b.inputs(n)
        k = n // 2
        a, c = x[:k], x[k:]
        acc = [b.AND(a[i], c[0]) for i in range(k)]
        res = [acc[0]]
        acc = acc[1:]
        for j in range(1, k):
            row = [b.AND(a[i], c[j]) for i in range(k)]
            # add row (k bits) to acc (k-1 bits, zero-extended)
            out, carry = [], None
            for i in range(k):
                y = row[i]
                xx = acc[i] if i < len(acc) else None
                if xx is None and carry is None:
                    out.append(y)
                elif xx is None:
                    out.append(b.XOR(y, carry)); carry = b.AND(y, carry)
                elif carry is None:
                    out.append(b.XOR(xx, y)); carry = b.AND(xx, y)
                else:
                    nc, t = b.maj(xx, y, carry)
                    out.append(b.XOR(t, carry)); carry = nc
            out.append(carry)
            res.append(out[0])
            acc = out[1:]
        res += acc
        m = rng.randint(1, 4)
        lo = rng.randint(1, len(res) - m)
        return res[lo:lo + m]
    if fam == "mixed":                      # a small adder or comparator combined with random logic
        x = b.inputs(n)
        k = rng.randint(2, 3)
        s = b.add(x[:k], x[k:2 * k])
        rest = x[2 * k:]
        outs = []
        for t in rng.sample(s, rng.randint(1, min(3, len(s)))):
            other = b.cube_sop(rest, rng.randint(1, 3), lambda: rng.randint(1, 3))
            r = b.or_all(other) if len(rest) else t
            outs.append(rng.choice((b.XOR, b.AND, b.OR))(t, r))
        return outs
    raise ValueError(fam)


_N = {"adder": (8, 10), "compare": (8, 10), "count": (7, 8, 9, 10), "mux": (6, 7, 8, 9, 10),
      "sop": (6, 7, 8, 9, 10), "circuit": (6, 7, 8, 9, 10), "mult": (6, 8), "mixed": (7, 8, 9, 10)}


def support(n, t):
    mask = full_mask(n)
    out = []
    for j in range(n):
        v = var_tt(n, j)
        sh = 1 << j
        if ((t & ~v & mask) << sh) != (t & v):
            out.append(j)
    return out


def make_function(seed, family=None):
    rng = random.Random(seed)
    for attempt in range(100):
        fam = family or rng.choice(FAMILIES)
        n = rng.choice(_N[fam])
        b = _Builder(n, rng)
        outs = _family(b, fam)
        mask = b.mask
        # keep outputs that are distinct up to complement and not constants or literals
        keep, seen = [], set()
        for t in outs:
            if t in (0, mask) or t in seen or len(support(n, t)) < 3:
                continue
            seen.update((t, mask ^ t))
            keep.append(t)
        sup = set().union(*(support(n, t) for t in keep)) if keep else set()
        if keep and len(sup) == n:
            return {"n": n, "outputs": keep, "family": fam, "known": b.cost(keep)}
    raise RuntimeError("generator failed")


def make_split(seed):
    """The 16 functions of a split, in random order."""
    rng = random.Random(seed)
    fns = [make_function(rng.getrandbits(62), f) for f in FAMILIES for _ in range(WEIGHTS[f])]
    rng.shuffle(fns)
    return fns


def write_functions(fns):
    return json.dumps([{"n": f["n"], "family": f["family"], "known": f["known"],
                        "outputs": [format(t, "x") for t in f["outputs"]]} for f in fns], indent=1)


def read_functions(text):
    return [dict(f, outputs=[int(t, 16) for t in f["outputs"]]) for f in json.loads(text)]
'''

_SIM: dict = {}
exec(compile(SIM_SRC, "logic_sim.py", "exec"), _SIM)   # our own code, also used to grade
MAX_GATES = _SIM["MAX_GATES"]


def _seed_of(name: str) -> int:
    return int(hashlib.sha256(f"logic_synth/{name}/2026-12".encode()).hexdigest()[:16], 16)


SPLIT_SEEDS = {name: _seed_of(name) for name in ("evaluate", "validate", "test")}

# Gate count to match, per function in split order: the smallest circuit found offline (see the
# module docstring). A program that beats it scores above 1 on that function.
REF = {
    "evaluate": [13, 21, 18, 28, 13, 19, 14, 15, 15, 32, 18, 16, 9, 16, 29, 23],
    "validate": [49, 25, 24, 8, 59, 11, 19, 18, 17, 21, 13, 13, 24, 18, 8, 23],
    "test": [8, 8, 20, 20, 17, 58, 16, 14, 22, 13, 16, 35, 8, 19, 19, 26],
}

_lock = threading.Lock()


@functools.lru_cache(maxsize=None)
def _split_cached(name: str) -> tuple:
    return tuple(_SIM["make_split"](SPLIT_SEEDS[name]))


def _split(name: str) -> tuple:
    with _lock:
        return _split_cached(name)


FILES = {"logic_sim.py": SIM_SRC, "functions.json": _SIM["write_functions"](_split("evaluate"))}

SEED = r'''# Correct but naive: Shannon expansion of every output on its highest variable first, without
# sharing anything (each subfunction is rebuilt every time it occurs).


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    return sum(block << k for k in range(0, 1 << n, 2 * half))


def synth(n, outputs):
    M = (1 << (1 << n)) - 1
    X = [var_tt(n, j) for j in range(n)]
    gates = []

    def g(*args):
        gates.append(list(args))
        return n + len(gates) - 1

    def build(f):
        for v in range(n - 1, -1, -1):
            f0 = f & ~X[v] & M
            f0 |= f0 << (1 << v)
            f1 = f & X[v]
            f1 |= f1 >> (1 << v)
            if f0 != f1:
                break
        if f0 == 0 and f1 == M:
            return v
        if f0 == M and f1 == 0:
            return g("NOT", v)
        if f0 == 0:
            return g("AND", v, build(f1))
        if f1 == 0:
            return g("AND", g("NOT", v), build(f0))
        if f0 == M:
            return g("OR", g("NOT", v), build(f1))
        if f1 == M:
            return g("OR", v, build(f0))
        return g("OR", g("AND", v, build(f1)), g("AND", g("NOT", v), build(f0)))

    return {"gates": gates, "outputs": [build(t) for t in outputs]}
'''


def _visible_list() -> str:
    rows = []
    for i, f in enumerate(_split("evaluate")):
        rows.append(f"  #{i:<2d} {f['family']:8s} n = {f['n']:2d}, {len(f['outputs'])} output"
                    f"{'s' if len(f['outputs']) > 1 else ' '}, ref {REF['evaluate'][i]:3d} gates")
    return "\n".join(rows)


_RULES = textwrap.fill(STRICT_RULES + " The name id is also refused.", 96)

BRIEF = f"""\
Synthesise small logic circuits: build each given boolean function from as few 2-input gates as
possible.

program.py defines `synth(n, outputs)`. It is called once per function and returns a circuit:
- n: the number of inputs x_0 .. x_(n-1) (6 <= n <= 10).
- outputs: a list of 1 to 4 truth tables, one per output. A truth table is a Python int of 2^n
  bits: bit m is the output's value when x_j = (m >> j) & 1 for every j.
- Return {{"gates": [...], "outputs": [...]}}. Signals 0 .. n-1 are the inputs; gate k (0-based)
  in "gates" is signal n + k. A gate is ["AND", a, b], ["OR", a, b], ["XOR", a, b] or ["NOT", a],
  where a and b are earlier signals (ints < n + k). "outputs" lists one signal per truth table,
  in the same order. At most {MAX_GATES} gates per circuit. Use exactly these types: a dict, lists
  (or tuples), str op names and plain Python ints (not bool, numpy integers or subclasses).
- Cost = the number of AND, OR and XOR gates that at least one output depends on. NOT is free,
  and gates no output uses are not counted. There are no constant signals.

Scoring. The grader simulates your circuit on all 2^n input assignments. If any output differs
from its truth table anywhere (or synth raises, or returns a malformed circuit), that function
scores 0. Otherwise it scores ref / cost, where ref is the gate count of the smallest circuit we
know for that function (found offline by long runs of strong programs; it is not proven
optimal, so beating it is possible and then the function scores above 1). The score of a split
is the mean over its 16 functions. Higher is better. Gate counts are exact: the same program
always gets the same score.

Functions. Every split has 16 functions from 8 families (count per split in brackets). In all
of them the inputs are randomly permuted and each is complemented with probability 1/2:
- adder (2): the top 1-4 sum bits (carry out included) of a k-bit + k-bit adder, n = 2k = 8 or 10.
- compare (2): 1-3 of a < b, a == b, a > b for k-bit unsigned a, b, n = 2k = 8 or 10.
- count (2): 1-4 bits of popcount(x), or one threshold popcount(x) >= t, n = 7-10.
- mux (1): 1-3 4:1 multiplexers sharing two select inputs; each data input is a literal or an
  AND/XOR of two literals of the other inputs, n = 6-10.
- sop (1): 1-3 sums of 2-6 cubes drawn from a shared pool of 5-10 random cubes of 2-5 literals,
  n = 6-10.
- circuit (3): the last 1-4 nodes of a random multi-level AND/OR/XOR circuit of 2n-4n gates,
  n = 6-10.
- mult (2): 1-4 consecutive product bits (not the lowest) of a k x k-bit multiplier, n = 2k = 6
  or 8.
- mixed (3): 1-3 sum bits of a 2- or 3-bit adder, each ANDed, ORed or XORed with a small random
  sum of products of the remaining inputs, n = 7-10.
Every function depends on all n inputs, outputs are distinct up to complement, and no output is
a constant or a single literal. The order of functions in a split is random, and synth is not
told the family. The visible split (the score you are shown) is:
{{visible}}
The final choice is made on hidden splits drawn from the same generator with different seeds:
different functions from the same families. Do not specialise to these 16 truth tables.

Your scratch directory has `functions.json` (the visible split: n, family, the truth tables in
hex, and "known", the size of the circuit the generator built the function from) and
`logic_sim.py`, the exact generator and checker used by the grader (read_functions,
check_circuit(n, outputs, circuit) -> (cost, error), make_split(seed) for as many extra
training splits as you like). program.py cannot import them when graded.

program.py rules: Python 3.12. synth's result must depend only on its arguments and your code.
{_RULES}

Limit (hard, on the grading machine): one grading call runs synth on all 16 functions in a
single process and must finish within {TIMEOUT_S} s in total, or the whole split scores nothing.
The grading machine is slower than a typical laptop; size your search with your own evaluate
calls, which run there, and leave a wide margin (hidden splits may hold harder functions).

The seed is a Shannon expansion without any sharing: each output is split on its highest input,
x ? f1 : f0 as (x AND f1) OR (NOT x AND f0), recursively, rebuilding every subfunction each
time it occurs. It is correct but large.
""".replace("{visible}", _visible_list())

def _rejected(program: str) -> str | None:
    return strict_use(program, names={"id"})


# Runs synth on every function of the job and rebuilds each circuit from exact built-in types
# (dict, list/tuple, str, int; no bool, numpy ints or subclasses) before serialising it, so
# nothing the candidate defines runs after its own call. Every function gets exactly one entry.
_HARNESS = DETERMINISM_PRELUDE + r"""
import importlib.util, json
_spec = importlib.util.spec_from_file_location("program", "program.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
_synth = getattr(_mod, "synth", None)
if not callable(_synth):
    raise SystemExit("program.py must define a function synth(n, outputs) returning a circuit")


def _plain(c):
    if type(c) is not dict:
        raise TypeError("synth must return a dict {'gates': [...], 'outputs': [...]}, not %s"
                        % type(c).__name__)
    gates, outs = c.get("gates"), c.get("outputs")
    if type(gates) not in (list, tuple) or type(outs) not in (list, tuple):
        raise TypeError("'gates' and 'outputs' must be lists")
    if len(gates) > MAX_GATES_:
        raise ValueError("%d gates; the limit is MAX_GATES_" % len(gates))
    pg = []
    for k, g in enumerate(gates):
        if type(g) not in (list, tuple) or len(g) not in (2, 3) or type(g[0]) is not str:
            raise TypeError("gate %d: expected a list [op, a] or [op, a, b] with op a str" % k)
        for a in g[1:]:
            if type(a) is not int:
                raise TypeError("gate %d: operands must be plain ints, not %s" % (k, type(a).__name__))
        pg.append([str.__str__(g[0])] + [int.__index__(a) for a in g[1:]])
    po = []
    for s in outs:
        if type(s) is not int:
            raise TypeError("outputs must be plain ints, not %s" % type(s).__name__)
        po.append(int.__index__(s))
    return {"gates": pg, "outputs": po}


_parts = []
for _f in json.load(open("functions.json")):
    try:
        _c = _synth(_f["n"], [int(_t, 16) for _t in _f["outputs"]])
    except BaseException as _e:
        _parts.append(json.dumps({"error": ("synth raised %s: %s" % (
            type(_e).__name__, BaseException.__str__(_e)))[:300]}))
        continue
    try:
        _parts.append(json.dumps({"circuit": _plain(_c)}))
    except BaseException as _e:
        _parts.append(json.dumps({"error": ("invalid circuit: %s" % BaseException.__str__(_e))[:300]}))
with open("out.json", "w") as _w:
    _w.write("[" + ",".join(_parts) + "]")
""".replace("MAX_GATES_", str(MAX_GATES))


def _entry(res):
    """(circuit, None) or (None, error) from one harness entry; anything malformed is an error."""
    if type(res) is not dict or len(res) != 1:
        return None, "malformed harness entry"
    if "error" in res:
        return None, res["error"] if type(res["error"]) is str else "malformed harness entry"
    c = res.get("circuit")
    if type(c) is not dict or set(c) != {"gates", "outputs"}:
        return None, "malformed harness entry"
    return c, None


def _grade(program: str, name: str):
    why = _rejected(program)
    if why:
        return None, f"rejected: {why}"
    hidden = name != "evaluate"
    fns, ref = _split(name), REF[name]
    job = json.dumps([{"n": f["n"], "outputs": [format(t, "x") for t in f["outputs"]]} for f in fns])
    got, err = run_harness(program, _HARNESS, {"functions.json": job}, timeout_s=TIMEOUT_S - 2,
                           read="out.json")
    if err:
        if err.startswith("timed out"):
            return None, f"timed out: synth on the {len(fns)} functions took over {TIMEOUT_S} s"
        return None, f"program.py failed: {err}"
    if type(got) is not list or len(got) != len(fns):
        return None, "program.py failed: malformed harness output"
    ratios, rows, failed = [], [], 0
    for i, (f, r, res) in enumerate(zip(fns, ref, got)):
        circuit, why = _entry(res)
        cost = None
        if circuit is not None:
            cost, why = _SIM["check_circuit"](f["n"], f["outputs"], circuit)
        if cost is not None:
            # proven bound: an output that depends on s inputs needs at least s - 1 binary gates
            lb = max(len(_SIM["support"](f["n"], t)) for t in f["outputs"]) - 1
            if type(cost) is not int or cost < lb:
                cost, why = None, f"impossible gate count {cost!r} (lower bound {lb})"
        head = f"{i:2d} {f['family']:8s} {f['n']:2d} {len(f['outputs']):4d} {r:4d}"
        if why:
            failed += 1
            ratios.append(0.0)
            rows.append(f"{head}     -  0      {why}")
        else:
            ratios.append(r / cost)
            rows.append(f"{head} {cost:5d}  {ratios[-1]:.3f}")
    if failed == len(fns):
        if hidden:
            return None, f"invalid: synth failed or was wrong on every {name} function"
        return None, "invalid: every function failed\n" + "\n".join(rows)
    score = sum(ratios) / len(fns)
    if hidden:
        return score, (f"score {score:.6g} = mean ref/cost over {len(fns)} hidden functions; "
                       f"{failed} wrong or failed")
    head = (f"score {score:.6g} = mean over {len(fns)} functions of ref / your_cost (0 if wrong); "
            f"{failed} wrong or failed" + (f"; BEST = {BEST:g}" if BEST else ""))
    return score, "\n".join([head, " # family    n outs  ref  cost  ratio", *rows])


def evaluate(program: str):
    return _grade(program, "evaluate")


def validate(program: str):
    return _grade(program, "validate")


def test(program: str):
    return _grade(program, "test")
