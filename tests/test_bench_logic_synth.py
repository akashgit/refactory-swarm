"""Tests for benchmarks/logic_synth.py (multi-output logic synthesis with exact gate counts).

No model calls, no network. The whole file runs in about 12 s on the laptop.

Programs (sources below; each defines synth(n, outputs) -> circuit):
- SEED: Shannon expansion on the highest input first, no sharing at all (the problem's seed).
- OBVIOUS: two-level synthesis, as specified for this benchmark: an irredundant SOP per output
  (Minato-Morreale ISOP of the output and of its complement, the smaller kept), mapped to AND
  chains and an OR chain, identical cubes shared.
- BDD_FIRST: a shared BDD (Shannon on x_(n-1) .. x_0, every subfunction and its complement built
  once, XOR when the cofactors are complements, 1 gate when a cofactor is constant).
- SMART_FIRST: a strong first attempt: per output, the smaller of a factored ISOP and an
  XOR-aware shared BDD (natural order), all built into one net with functional hashing.
- REFERENCE: SMART_FIRST's machinery plus Davio expansions (a KFDD), local search over the
  variable order and expansion types (1500 evaluations, fixed RNG seed), and popcount-based
  synthesis of symmetric outputs. BEST = its evaluate score.

Measured on an Apple M4 Max laptop. Scores are exact (gate counts). g = (score - seed) / (BEST -
seed) per split (SCALE = "linear"), BEST = 0.9089:
                 evaluate   validate   test       g per split
    SEED         0.1777     0.1570     0.1566     0 / 0 / 0
    OBVIOUS      0.2935     0.2524     0.2136     0.16 / 0.13 / 0.08
    BDD_FIRST    0.3604     0.3310     0.2889     0.25 / 0.23 / 0.18
    SMART_FIRST  0.7008     0.6670     0.6496     0.72 / 0.68 / 0.66
    REFERENCE    0.9089     0.8424     0.9085     1.00 / 0.91 / 1.00
Per family (ratio to ref, 3 random splits of the old mix): SMART_FIRST is near REFERENCE on mux
and sop (0.80-1.00) and far behind on adder (0.53 vs 0.92), compare (0.59 vs 0.92), count (0.60
vs 0.98), mult (0.65 vs 0.81) and circuit (0.65 vs 0.82). The split mix weights the latter.
Headroom beyond BEST: the generator's own circuits ("known") score 0.97 on evaluate and beat
REFERENCE by up to 2.3x on 8-input multiplier bits and ~1.4x on comparators and random circuits.
Longer search barely helps REFERENCE (600 evaluations: 0.889 vs known, 3000: 0.893), so the
headroom needs better methods (arithmetic recognition, rewriting), not more iterations.

Determinism: gate counts are integers; the candidate runs under DETERMINISM_PRELUDE with
PYTHONHASHSEED=0, so re-scoring is exact (3 sequential and 3 concurrent calls below).
Wall time per grading call on the laptop: SEED 0.08-0.09 s, OBVIOUS 0.09-0.13 s, BDD_FIRST 0.07 s,
SMART_FIRST 0.14-0.21 s, REFERENCE 1.2-1.5 s. Checking 16 circuits of 20000 gates each (the
limit) takes 0.25 s per call. TIMEOUT_S = 30 s is ~20x REFERENCE's laptop time, so ~8x on the
~2.4x slower grading machine; the BRIEF states it as the hard limit there.

Hardening (after the red-team review of the other graders): kit.strict_use (allowlist; `id`
also refused) replaces banned_use and the BRIEF quotes kit.STRICT_RULES; the harness rebuilds
each circuit from exact built-in types (bool, numpy ints and subclasses are rejected) and catches
BaseException per function; the grader re-validates the JSON with exact types and one entry per
expected function, and treats a gate count below the proven bound (support - 1) as invalid.
All five programs pass strict_use unchanged, and every score above is unchanged (pinned below).
"""

import asyncio
import concurrent.futures
import hashlib
import importlib.util
import json
import re
import time
from pathlib import Path

import pytest

from swarm.cli import check
from swarm.problems.custom import FileProblem
from swarm.problems.kit import gap_closure

PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "logic_synth.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_logic_synth", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


OBVIOUS = r'''# Two-level synthesis: an irredundant sum of products per output (Minato-Morreale ISOP on the
# truth table, for the output and for its complement, keeping the smaller), mapped to AND chains
# and an OR chain. Identical cubes are shared between outputs; NOT is free.


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    return sum(block << k for k in range(0, 1 << n, 2 * half))


def synth(n, outputs):
    M = (1 << (1 << n)) - 1
    X = [var_tt(n, j) for j in range(n)]

    def cof(f, v):
        f0 = f & ~X[v] & M
        f1 = f & X[v]
        return f0 | (f0 << (1 << v)), f1 | (f1 >> (1 << v))

    def isop(L, U):
        if L == 0:
            return [], 0
        if U == M:
            return [()], M
        for v in range(n - 1, -1, -1):
            L0, L1 = cof(L, v)
            U0, U1 = cof(U, v)
            if L0 != L1 or U0 != U1:
                break
        c0, r0 = isop(L0 & ~U1 & M, U0)
        c1, r1 = isop(L1 & ~U0 & M, U1)
        cs, rs = isop(((L0 & ~r0) | (L1 & ~r1)) & M, U0 & U1)
        cubes = [c + ((v, 0),) for c in c0] + [c + ((v, 1),) for c in c1] + cs
        return cubes, ((r0 & ~X[v]) | (r1 & X[v]) | rs) & M

    gates, nots, cube_sig = [], {}, {}

    def g(*args):
        gates.append(list(args))
        return n + len(gates) - 1

    def lit(v, pol):
        if pol:
            return v
        if v not in nots:
            nots[v] = g("NOT", v)
        return nots[v]

    def cube(c):
        key = tuple(sorted(c))
        if key not in cube_sig:
            s = lit(*key[0])
            for l in key[1:]:
                s = g("AND", s, lit(*l))
            cube_sig[key] = s
        return cube_sig[key]

    outs = []
    for t in outputs:
        pos, neg = isop(t, t)[0], isop(M ^ t, M ^ t)[0]
        size = lambda cs: sum(len(c) for c in cs) - 1
        cubes, inv = (pos, False) if size(pos) <= size(neg) else (neg, True)
        s = cube(cubes[0])
        for c in cubes[1:]:
            s = g("OR", s, cube(c))
        outs.append(g("NOT", s) if inv else s)
    return {"gates": gates, "outputs": outs}
'''

BDD_FIRST = r'''# Shared decision diagram: Shannon expansion on x_{n-1}, ..., x_0 with every subfunction (and its
# complement, NOT is free) built once; a node is a 2:1 multiplexer (3 gates), or 1 gate when a
# cofactor is constant or the cofactors are complements.


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    return sum(block << k for k in range(0, 1 << n, 2 * half))


def synth(n, outputs):
    M = (1 << (1 << n)) - 1
    X = [var_tt(n, j) for j in range(n)]
    gates = []
    memo = {X[v]: v for v in range(n)}

    def g(*args):
        gates.append(list(args))
        return n + len(gates) - 1

    def build(f):
        if f in memo:
            return memo[f]
        if M ^ f in memo:
            memo[f] = g("NOT", memo[M ^ f])
            return memo[f]
        for v in range(n - 1, -1, -1):
            f0 = f & ~X[v] & M
            f0 |= f0 << (1 << v)
            f1 = f & X[v]
            f1 |= f1 >> (1 << v)
            if f0 != f1:
                break
        nv = lambda: build(M ^ X[v])
        if f0 == 0:
            s = g("AND", v, build(f1))
        elif f1 == 0:
            s = g("AND", nv(), build(f0))
        elif f0 == M:
            s = g("OR", nv(), build(f1))
        elif f1 == M:
            s = g("OR", v, build(f0))
        elif f1 == M ^ f0:
            s = g("XOR", v, build(f0))
        else:
            s = g("OR", g("AND", v, build(f1)), g("AND", nv(), build(f0)))
        memo[f] = s
        return s

    return {"gates": gates, "outputs": [build(t) for t in outputs]}
'''

SMART_FIRST = r'''# A strong first attempt: per output, the smaller of a factored ISOP and an XOR-aware shared BDD
# (natural variable order, Shannon nodes), all built into one net with functional hashing.
# (Reference machinery without the order/expansion search.)
#  - Net: every gate's truth table is kept; a gate whose function (or its complement, NOT is
#    free) already exists is never built twice, whatever the method that asks for it.
#  - KFDD: a shared decision diagram where each variable has its own expansion: Shannon
#    (mux, 3 gates), positive Davio f0 ^ (x & (f0^f1)) or negative Davio f1 ^ (~x & (f0^f1))
#    (2 gates); 1 gate when a cofactor is constant or the cofactors are complements.
#    The variable order and the expansion types are found by local search (EVALS evaluations).
#  - Factored SOP: ISOP of the output or its complement, factored by the most frequent literal.
#  - The result is the smallest of: all outputs by KFDD, all by factoring, and per output the
#    method that is smaller on its own (built into one shared net).
import random

EVALS = 0


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    return sum(block << k for k in range(0, 1 << n, 2 * half))


class Net:
    def __init__(self, n, M, X):
        self.n, self.M, self.gates, self.tt = n, M, [], list(X)
        self.memo = {t: v for v, t in enumerate(X)}

    def _add(self, t, gate):
        if t in self.memo:
            return self.memo[t]
        if self.M ^ t in self.memo and gate[0] != "NOT":
            return self.NOT(self.memo[self.M ^ t])
        self.gates.append(gate)
        self.tt.append(t)
        s = self.n + len(self.gates) - 1
        self.memo[t] = s
        return s

    def NOT(self, a):
        return self._add(self.M ^ self.tt[a], ["NOT", a])

    def AND(self, a, b):
        return self._add(self.tt[a] & self.tt[b], ["AND", a, b])

    def OR(self, a, b):
        return self._add(self.tt[a] | self.tt[b], ["OR", a, b])

    def XOR(self, a, b):
        return self._add(self.tt[a] ^ self.tt[b], ["XOR", a, b])

    def get(self, t):
        if t in self.memo:
            return self.memo[t]
        if self.M ^ t in self.memo:
            return self.NOT(self.memo[self.M ^ t])
        return None

    def cost(self, outs):
        live, stack = set(), [s for s in outs if s >= self.n]
        while stack:
            s = stack.pop()
            if s not in live:
                live.add(s)
                stack.extend(a for a in self.gates[s - self.n][1:] if a >= self.n)
        return sum(1 for s in live if self.gates[s - self.n][0] != "NOT")

    def export(self, outs):
        """Only the gates the outputs need, renumbered."""
        live, stack = set(), [s for s in outs if s >= self.n]
        while stack:
            s = stack.pop()
            if s not in live:
                live.add(s)
                stack.extend(a for a in self.gates[s - self.n][1:] if a >= self.n)
        new, gates = {v: v for v in range(self.n)}, []
        for s in sorted(live):
            g = self.gates[s - self.n]
            gates.append([g[0]] + [new[a] for a in g[1:]])
            new[s] = self.n + len(gates) - 1
        return {"gates": gates, "outputs": [new[s] for s in outs]}


def synth(n, outputs):
    M = (1 << (1 << n)) - 1
    X = [var_tt(n, j) for j in range(n)]

    def cof(f, v):
        f0 = f & ~X[v] & M
        f1 = f & X[v]
        return f0 | (f0 << (1 << v)), f1 | (f1 >> (1 << v))

    def kfdd(net, f, order, types):
        s = net.get(f)
        if s is not None:
            return s
        for v in order:
            f0, f1 = cof(f, v)
            if f0 != f1:
                break
        rec = lambda h: kfdd(net, h, order, types)
        if f0 == 0:
            return net.AND(v, rec(f1))
        if f1 == 0:
            return net.AND(net.NOT(v), rec(f0))
        if f0 == M:
            return net.OR(net.NOT(v), rec(f1))
        if f1 == M:
            return net.OR(v, rec(f0))
        if f1 == M ^ f0:
            return net.XOR(v, rec(f0))
        t = types[v]
        if t == 0:
            return net.OR(net.AND(v, rec(f1)), net.AND(net.NOT(v), rec(f0)))
        if t == 1:
            return net.XOR(rec(f0), net.AND(v, rec(f0 ^ f1)))
        return net.XOR(rec(f1), net.AND(net.NOT(v), rec(f0 ^ f1)))

    def isop(L, U):
        if L == 0:
            return [], 0
        if U == M:
            return [()], M
        for v in range(n - 1, -1, -1):
            L0, L1 = cof(L, v)
            U0, U1 = cof(U, v)
            if L0 != L1 or U0 != U1:
                break
        c0, r0 = isop(L0 & ~U1 & M, U0)
        c1, r1 = isop(L1 & ~U0 & M, U1)
        cs, rs = isop(((L0 & ~r0) | (L1 & ~r1)) & M, U0 & U1)
        cubes = [c + ((v, 0),) for c in c0] + [c + ((v, 1),) for c in c1] + cs
        return cubes, ((r0 & ~X[v]) | (r1 & X[v]) | rs) & M

    def factor(net, cubes):
        lit = lambda v, p: v if p else net.NOT(v)
        if len(cubes) == 1:
            ls = sorted(cubes[0])
            s = lit(*ls[0])
            for l in ls[1:]:
                s = net.AND(s, lit(*l))
            return s
        count = {}
        for c in cubes:
            for l in c:
                count[l] = count.get(l, 0) + 1
        l, k = max(sorted(count.items()), key=lambda kv: kv[1])
        if k <= 1:
            s = factor(net, [cubes[0]])
            for c in cubes[1:]:
                s = net.OR(s, factor(net, [c]))
            return s
        inner = [tuple(x for x in c if x != l) for c in cubes if l in c]
        rest = [c for c in cubes if l not in c]
        s = net.AND(lit(*l), factor(net, inner))
        return net.OR(s, factor(net, rest)) if rest else s

    def factored(net, t):
        pos, neg = isop(t, t)[0], isop(M ^ t, M ^ t)[0]
        if sum(map(len, pos)) <= sum(map(len, neg)):
            return factor(net, pos)
        return net.NOT(factor(net, neg))

    def run_kfdd(order, types, outs=None):
        net = Net(n, M, X)
        sig = [kfdd(net, t, order, types) for t in (outs or outputs)]
        return net.cost(sig), net, sig

    rng = random.Random(12345)
    best = None
    for order in (list(range(n - 1, -1, -1)), list(range(n))):
        for tv in (0, 1):
            cand = (run_kfdd(order, [tv] * n)[0], order, [tv] * n)
            if best is None or cand[0] < best[0]:
                best = cand
    cost, order, types = best
    for _ in range(EVALS):
        o, t = list(order), list(types)
        r = rng.random()
        if r < 0.4:
            i, j = rng.sample(range(n), 2)
            o[i], o[j] = o[j], o[i]
        elif r < 0.7:
            i = rng.randrange(n - 1)
            o[i], o[i + 1] = o[i + 1], o[i]
        else:
            t[rng.randrange(n)] = rng.randrange(3)
        c = run_kfdd(o, t)[0]
        if c <= cost:
            cost, order, types = c, o, t
    cands = []
    c, net, sig = run_kfdd(order, types)
    cands.append((c, net, sig))
    net = Net(n, M, X)
    sig = [factored(net, t) for t in outputs]
    cands.append((net.cost(sig), net, sig))
    # per output: the method that is smaller alone, all built into one net
    choice = []
    for t in outputs:
        a = Net(n, M, X)
        ca = a.cost([kfdd(a, t, order, types)])
        b = Net(n, M, X)
        cb = b.cost([factored(b, t)])
        choice.append(ca <= cb)
    net = Net(n, M, X)
    sig = [None] * len(outputs)
    for i, t in enumerate(outputs):
        if not choice[i]:
            sig[i] = factored(net, t)
    for i, t in enumerate(outputs):
        if choice[i]:
            sig[i] = kfdd(net, t, order, types)
    cands.append((net.cost(sig), net, sig))
    c, net, sig = min(cands, key=lambda x: x[0])
    return net.export(sig)
'''

REFERENCE = r'''# Multi-level synthesis with functional hashing.
#  - Net: every gate's truth table is kept; a gate whose function (or its complement, NOT is
#    free) already exists is never built twice, whatever the method that asks for it.
#  - KFDD: a shared decision diagram where each variable has its own expansion: Shannon
#    (mux, 3 gates), positive Davio f0 ^ (x & (f0^f1)) or negative Davio f1 ^ (~x & (f0^f1))
#    (2 gates); 1 gate when a cofactor is constant or the cofactors are complements.
#    The variable order and the expansion types are found by local search (EVALS evaluations).
#  - Factored SOP: ISOP of the output or its complement, factored by the most frequent literal.
#  - Symmetric outputs (a function of popcount(x ^ p) for some polarity vector p): a shared
#    full-adder popcount tree, then an ISOP of the output over the count bits.
#  - The result is the smallest of: all outputs by KFDD, all by factoring, and per output the
#    method that is smallest on its own (built into one shared net).
import random

EVALS = 1500
SEARCH_SEED = 12345


def var_tt(n, j):
    half = 1 << j
    block = ((1 << half) - 1) << half
    return sum(block << k for k in range(0, 1 << n, 2 * half))


class Net:
    def __init__(self, n, M, X):
        self.n, self.M, self.gates, self.tt = n, M, [], list(X)
        self.memo = {t: v for v, t in enumerate(X)}

    def _add(self, t, gate):
        if t in self.memo:
            return self.memo[t]
        if self.M ^ t in self.memo and gate[0] != "NOT":
            return self.NOT(self.memo[self.M ^ t])
        self.gates.append(gate)
        self.tt.append(t)
        s = self.n + len(self.gates) - 1
        self.memo[t] = s
        return s

    def NOT(self, a):
        return self._add(self.M ^ self.tt[a], ["NOT", a])

    def AND(self, a, b):
        return self._add(self.tt[a] & self.tt[b], ["AND", a, b])

    def OR(self, a, b):
        return self._add(self.tt[a] | self.tt[b], ["OR", a, b])

    def XOR(self, a, b):
        return self._add(self.tt[a] ^ self.tt[b], ["XOR", a, b])

    def get(self, t):
        if t in self.memo:
            return self.memo[t]
        if self.M ^ t in self.memo:
            return self.NOT(self.memo[self.M ^ t])
        return None

    def cost(self, outs):
        live, stack = set(), [s for s in outs if s >= self.n]
        while stack:
            s = stack.pop()
            if s not in live:
                live.add(s)
                stack.extend(a for a in self.gates[s - self.n][1:] if a >= self.n)
        return sum(1 for s in live if self.gates[s - self.n][0] != "NOT")

    def export(self, outs):
        """Only the gates the outputs need, renumbered."""
        live, stack = set(), [s for s in outs if s >= self.n]
        while stack:
            s = stack.pop()
            if s not in live:
                live.add(s)
                stack.extend(a for a in self.gates[s - self.n][1:] if a >= self.n)
        new, gates = {v: v for v in range(self.n)}, []
        for s in sorted(live):
            g = self.gates[s - self.n]
            gates.append([g[0]] + [new[a] for a in g[1:]])
            new[s] = self.n + len(gates) - 1
        return {"gates": gates, "outputs": [new[s] for s in outs]}


def synth(n, outputs):
    M = (1 << (1 << n)) - 1
    X = [var_tt(n, j) for j in range(n)]

    def cof(f, v):
        f0 = f & ~X[v] & M
        f1 = f & X[v]
        return f0 | (f0 << (1 << v)), f1 | (f1 >> (1 << v))

    def kfdd(net, f, order, types):
        s = net.get(f)
        if s is not None:
            return s
        for v in order:
            f0, f1 = cof(f, v)
            if f0 != f1:
                break
        rec = lambda h: kfdd(net, h, order, types)
        if f0 == 0:
            return net.AND(v, rec(f1))
        if f1 == 0:
            return net.AND(net.NOT(v), rec(f0))
        if f0 == M:
            return net.OR(net.NOT(v), rec(f1))
        if f1 == M:
            return net.OR(v, rec(f0))
        if f1 == M ^ f0:
            return net.XOR(v, rec(f0))
        t = types[v]
        if t == 0:
            return net.OR(net.AND(v, rec(f1)), net.AND(net.NOT(v), rec(f0)))
        if t == 1:
            return net.XOR(rec(f0), net.AND(v, rec(f0 ^ f1)))
        return net.XOR(rec(f1), net.AND(net.NOT(v), rec(f0 ^ f1)))

    def isop(L, U):
        if L == 0:
            return [], 0
        if U == M:
            return [()], M
        for v in range(n - 1, -1, -1):
            L0, L1 = cof(L, v)
            U0, U1 = cof(U, v)
            if L0 != L1 or U0 != U1:
                break
        c0, r0 = isop(L0 & ~U1 & M, U0)
        c1, r1 = isop(L1 & ~U0 & M, U1)
        cs, rs = isop(((L0 & ~r0) | (L1 & ~r1)) & M, U0 & U1)
        cubes = [c + ((v, 0),) for c in c0] + [c + ((v, 1),) for c in c1] + cs
        return cubes, ((r0 & ~X[v]) | (r1 & X[v]) | rs) & M

    def factor(net, cubes):
        lit = lambda v, p: v if p else net.NOT(v)
        if len(cubes) == 1:
            ls = sorted(cubes[0])
            s = lit(*ls[0])
            for l in ls[1:]:
                s = net.AND(s, lit(*l))
            return s
        count = {}
        for c in cubes:
            for l in c:
                count[l] = count.get(l, 0) + 1
        l, k = max(sorted(count.items()), key=lambda kv: kv[1])
        if k <= 1:
            s = factor(net, [cubes[0]])
            for c in cubes[1:]:
                s = net.OR(s, factor(net, [c]))
            return s
        inner = [tuple(x for x in c if x != l) for c in cubes if l in c]
        rest = [c for c in cubes if l not in c]
        s = net.AND(lit(*l), factor(net, inner))
        return net.OR(s, factor(net, rest)) if rest else s

    def factored(net, t):
        pos, neg = isop(t, t)[0], isop(M ^ t, M ^ t)[0]
        if sum(map(len, pos)) <= sum(map(len, neg)):
            return factor(net, pos)
        return net.NOT(factor(net, neg))

    def symmetric(f):
        """Polarities p if f depends only on popcount(x ^ p) (all n inputs), else None."""
        def two(f, i, j, a, b):
            g = cof(f, i)[a]
            return cof(g, j)[b]
        p = [0] * n
        for j in range(1, n):
            if two(f, 0, j, 0, 1) == two(f, 0, j, 1, 0):
                p[j] = 0
            elif two(f, 0, j, 0, 0) == two(f, 0, j, 1, 1):
                p[j] = 1
            else:
                return None
        return p

    def small_isop(t, dc, k):
        """ISOP over k variables (truth table t, don't cares dc), cubes as (var, pol) tuples."""
        Mk = (1 << (1 << k)) - 1
        Xk = [var_tt(k, j) for j in range(k)]

        def c(f, v):
            f0, f1 = f & ~Xk[v] & Mk, f & Xk[v]
            return f0 | (f0 << (1 << v)), f1 | (f1 >> (1 << v))

        def rec(L, U):
            if L == 0:
                return [], 0
            if U == Mk:
                return [()], Mk
            for v in range(k - 1, -1, -1):
                L0, L1 = c(L, v)
                U0, U1 = c(U, v)
                if L0 != L1 or U0 != U1:
                    break
            c0, r0 = rec(L0 & ~U1 & Mk, U0)
            c1, r1 = rec(L1 & ~U0 & Mk, U1)
            cs, rs = rec(((L0 & ~r0) | (L1 & ~r1)) & Mk, U0 & U1)
            return ([x + ((v, 0),) for x in c0] + [x + ((v, 1),) for x in c1] + cs,
                    ((r0 & ~Xk[v]) | (r1 & Xk[v]) | rs) & Mk)
        return rec(t, t | dc)[0]

    def popcount(net, lits):
        cols, res, w = {0: list(lits)}, [], 0
        while w in cols:
            col = cols.pop(w)
            while len(col) >= 3:
                a, b, c = col.pop(0), col.pop(0), col.pop(0)
                t = net.XOR(a, b)
                col.append(net.XOR(t, c))
                cols.setdefault(w + 1, []).append(net.OR(net.AND(a, b), net.AND(c, t)))
            if len(col) == 2:
                cols.setdefault(w + 1, []).append(net.AND(col[0], col[1]))
                col = [net.XOR(col[0], col[1])]
            res.append(col[0])
            w += 1
        return res

    def sym_build(net, f, p):
        bits = popcount(net, [v if p[v] == 0 else net.NOT(v) for v in range(n)])
        k = len(bits)
        val = [0] * (n + 1)
        for c in range(n + 1):     # f at an input with popcount(x ^ p) = c
            m = sum(1 << v for v in range(n) if (v < c) != bool(p[v]))
            val[c] = (f >> m) & 1
        on = sum(1 << c for c in range(n + 1) if val[c])
        dc = sum(1 << c for c in range(n + 1, 1 << k))
        best = None
        for inv in (0, 1):
            t = on if not inv else ((1 << (n + 1)) - 1) ^ on
            cubes = small_isop(t, dc, k)
            if best is None or sum(map(len, cubes)) < best[0]:
                best = (sum(map(len, cubes)), cubes, inv)
        _, cubes, inv = best
        lit = lambda v, pol: bits[v] if pol else net.NOT(bits[v])
        s = None
        for cu in cubes:
            c = None
            for v, pol in sorted(cu):
                c = lit(v, pol) if c is None else net.AND(c, lit(v, pol))
            s = c if s is None else net.OR(s, c)
        return net.NOT(s) if inv else s

    def run_kfdd(order, types, outs=None):
        net = Net(n, M, X)
        sig = [kfdd(net, t, order, types) for t in (outs or outputs)]
        return net.cost(sig), net, sig

    rng = random.Random(SEARCH_SEED)
    best = None
    for order in (list(range(n - 1, -1, -1)), list(range(n))):
        for tv in (0, 1):
            cand = (run_kfdd(order, [tv] * n)[0], order, [tv] * n)
            if best is None or cand[0] < best[0]:
                best = cand
    cost, order, types = best
    for _ in range(EVALS):
        o, t = list(order), list(types)
        r = rng.random()
        if r < 0.4:
            i, j = rng.sample(range(n), 2)
            o[i], o[j] = o[j], o[i]
        elif r < 0.7:
            i = rng.randrange(n - 1)
            o[i], o[i + 1] = o[i + 1], o[i]
        else:
            t[rng.randrange(n)] = rng.randrange(3)
        c = run_kfdd(o, t)[0]
        if c <= cost:
            cost, order, types = c, o, t
    cands = []
    c, net, sig = run_kfdd(order, types)
    cands.append((c, net, sig))
    net = Net(n, M, X)
    sig = [factored(net, t) for t in outputs]
    cands.append((net.cost(sig), net, sig))
    # per output: the method that is smaller alone, all built into one net
    methods = [lambda nt, t: kfdd(nt, t, order, types), factored]
    syms = [symmetric(t) for t in outputs]
    choice = []
    for t, p in zip(outputs, syms):
        costs = []
        for m in methods + ([lambda nt, t, p=p: sym_build(nt, t, p)] if p else []):
            a = Net(n, M, X)
            costs.append((a.cost([m(a, t)]), m))
        choice.append(min(costs, key=lambda x: x[0])[1])
    net = Net(n, M, X)
    sig = [None] * len(outputs)
    for rank in (2, 1, 0):       # symmetric and factored outputs first, then the KFDD ones
        for i, t in enumerate(outputs):
            m = choice[i]
            r = 0 if m is methods[0] else 1 if m is methods[1] else 2
            if r == rank:
                sig[i] = m(net, t)
    cands.append((net.cost(sig), net, sig))
    c, net, sig = min(cands, key=lambda x: x[0])
    return net.export(sig)
'''

SCORES = {  # (evaluate, validate, test), exact up to float rounding
    "SEED": (0.17773068222961091, 0.15700650312547337, 0.15656162518150726),
    "OBVIOUS": (0.29347890230026424, 0.25239495461145656, 0.21360196228255707),
    "BDD_FIRST": (0.3604257946282527, 0.33104084965337544, 0.2888714748883506),
    "SMART_FIRST": (0.7007950540487149, 0.6669507870181884, 0.6495701929493043),
}


def _prog(body: str) -> str:
    return "def synth(n, outputs):\n" + body


def test_problem_loads(bench):
    p = FileProblem(PATH)
    assert p.name == "logic_synth" and p.has_holdout and p.scale == "linear"
    assert set(p.files) == {"logic_sim.py", "functions.json"}
    assert "{visible}" not in p.brief and "synth(n, outputs)" in p.brief
    assert p.best == bench.BEST


def test_check_passes():
    assert check(str(PATH)) == 0


def test_checker(bench):
    L = bench._SIM
    n = 3
    x = [L["var_tt"](n, j) for j in range(n)]
    xor3 = x[0] ^ x[1] ^ x[2]
    maj = (x[0] & x[1]) | (x[0] & x[2]) | (x[1] & x[2])
    c = {"gates": [["XOR", 0, 1], ["XOR", 3, 2], ["AND", 0, 1], ["NOT", 4], ["NOT", 6]],
         "outputs": [7, 6]}
    assert L["check_circuit"](n, [xor3, L["full_mask"](n) ^ xor3], c) == (2, None)  # NOT is free
    c = {"gates": [["AND", 0, 1], ["OR", 0, 1], ["AND", 4, 2], ["OR", 3, 5], ["XOR", 0, 2]],
         "outputs": [6]}
    assert L["check_circuit"](n, [maj], c) == (4, None)   # the unused XOR is not counted
    for circ, msg in [
        ({"gates": [["AND", 0, 1]], "outputs": [3]}, "output 0 is wrong on"),
        ({"gates": [["AND", 0, 3]], "outputs": [3]}, "not an earlier signal"),
        ({"gates": [["NAND", 0, 1]], "outputs": [3]}, "expected [op, a]"),
        ({"gates": [["NOT", 0, 1]], "outputs": [3]}, "expected [op, a]"),
        ({"gates": [["AND", 0, True]], "outputs": [3]}, "not an earlier signal"),
        ({"gates": [["AND", 0, 1]], "outputs": [3, 3]}, "2 outputs, expected 1"),
        ({"gates": [["AND", 0, 1]], "outputs": [9]}, "is not a signal"),
        ({"gates": [["AND", 0, 1]] * 20001, "outputs": [3]}, "the limit is 20000"),
        ([["AND", 0, 1]], "must be a dict"),
    ]:
        cost, why = L["check_circuit"](n, [maj], circ)
        assert cost is None and msg in why, why


def test_generator_contract(bench):
    L = bench._SIM
    for seed in (1, 2, 3):
        fns = L["make_split"](seed)
        assert len(fns) == 16
        assert {f: sum(g["family"] == f for g in fns) for f in L["FAMILIES"]} == L["WEIGHTS"]
        for f in fns:
            n, outs, mask = f["n"], f["outputs"], L["full_mask"](f["n"])
            assert 6 <= n <= 10 and 1 <= len(outs) <= 4
            assert set().union(*(L["support"](n, t) for t in outs)) == set(range(n))
            assert all(len(L["support"](n, t)) >= 3 for t in outs)
            canon = {min(t, mask ^ t) for t in outs}
            assert len(canon) == len(outs)
    assert L["read_functions"](L["write_functions"](fns)) == fns


def test_ref_values(bench):
    for name, ref in bench.REF.items():
        fns = bench._split(name)
        assert len(ref) == len(fns) == 16
        assert all(0 < r <= f["known"] for r, f in zip(ref, fns)), name


def test_baselines_scores_and_gap_closure(bench):
    progs = {"SEED": bench.SEED, "OBVIOUS": OBVIOUS, "BDD_FIRST": BDD_FIRST,
             "SMART_FIRST": SMART_FIRST}
    got = {k: tuple(fn(src)[0] for fn in (bench.evaluate, bench.validate, bench.test))
           for k, src in progs.items()}
    for k, want in SCORES.items():
        assert got[k] == pytest.approx(want, abs=1e-12), k
    g = {k: [gap_closure(s, s0, bench.BEST, "linear") for s, s0 in zip(got[k], got["SEED"])]
         for k in progs}
    assert all(0.05 < v < 0.2 for v in g["OBVIOUS"]), g["OBVIOUS"]
    assert all(0.15 < v < 0.3 for v in g["BDD_FIRST"]), g["BDD_FIRST"]
    assert all(0.6 < v < 0.75 for v in g["SMART_FIRST"]), g["SMART_FIRST"]


def test_reference_matches_best(bench):
    t = time.time()
    score, fb = bench.evaluate(REFERENCE)
    assert time.time() - t < 6.0
    assert score == pytest.approx(bench.BEST, abs=1e-4), fb
    ratios = [float(r) for r in re.findall(r" (\d\.\d{3})$", fb, re.M)]
    assert len(ratios) == 16 and max(ratios) <= 1.0   # REF is at most what REFERENCE finds
    assert bench.validate(REFERENCE)[0] > 0.8


DET = REFERENCE.replace("EVALS = 1500\n", "EVALS = 150\n") + '''
import random as _r
_orig = synth
def synth(n, outputs):     # unseeded global random: seeded by the prelude
    order = list(range(len(outputs)))
    _r.shuffle(order)
    return _orig(n, outputs)
'''


def test_deterministic_sequential_and_concurrent(bench):
    for fn in (bench.evaluate, bench.validate):
        seq = [fn(DET) for _ in range(3)]
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            conc = list(pool.map(fn, [DET] * 3))
        assert seq[0][0] is not None and len(set(seq + conc)) == 1, seq + conc


def test_deterministic_through_the_framework():
    p = FileProblem(PATH)

    async def three():
        return await asyncio.gather(*(p.evaluate(SMART_FIRST) for _ in range(3)))

    rs = asyncio.run(three())
    assert all(r.valid for r in rs) and len({(r.score, r.feedback) for r in rs}) == 1


@pytest.mark.parametrize("bad", [
    "import os\n",
    "import time\n",
    "from datetime import datetime\n",
    "import threading\n",
    "x = open('functions.json').read()\n",
    "x = __import__('os')\n",
    "x = getattr(str, 'join')\n",
    "import random\nr = random.SystemRandom()\n",
    "from random import SystemRandom\n",
    "import random\nx = random._os\n",
    "import numpy as np\nr = np.random.Generator(np.random.PCG64())\n",
    "import __main__\n",
])
def test_banned_use_is_rejected(bench, bad):
    score, fb = bench.evaluate(bad + bench.SEED)
    assert score is None and "not allowed" in fb, fb


@pytest.mark.parametrize("src,msg", [
    ("X = 1\n", "must define a function synth(n, outputs)"),
    (_prog("    raise ValueError('boom')\n"), "synth raised ValueError: boom"),
    (_prog("    return {'gates': [], 'outputs': [0] * len(outputs)}\n"), "is wrong on"),
    (_prog("    return [0]\n"), "synth must return a dict"),
    (_prog("    import numpy as np\n    return {'gates': [['AND', 0, 1]], 'outputs': [np.int64(n)]}\n"),
     "outputs must be plain ints, not int64"),
    (_prog("    return {'gates': [['AND', 0, 1]] * 20001, 'outputs': [n] * len(outputs)}\n"),
     "the limit is 20000"),
    (_prog("    return {'gates': [['AND', 0, n]], 'outputs': [n] * len(outputs)}\n"),
     "not an earlier signal"),
    ("def synth(n, outputs):\n    raise SystemExit('bye')\n", "SystemExit: bye"),
])
def test_invalid_programs(bench, src, msg):
    score, fb = bench.evaluate(src)
    assert score is None and msg in fb, fb


def test_one_wrong_function_scores_zero(bench):
    first = sorted(bench._split("evaluate")[0]["outputs"])
    src = bench.SEED + f'''
_seed_synth = synth
def synth(n, outputs):
    c = _seed_synth(n, outputs)
    if sorted(outputs) == {first!r}:
        c["outputs"] = [0] * len(outputs)    # wrong on purpose
    return c
'''
    score, fb = bench.evaluate(src)
    row = bench.evaluate(bench.SEED)[1].splitlines()[2].split()   # function 0
    assert score == pytest.approx(SCORES["SEED"][0] - int(row[-3]) / int(row[-2]) / 16, abs=1e-12)
    assert "1 wrong or failed" in fb and "output 0 is wrong on" in fb.splitlines()[2]


def test_hidden_feedback_is_minimal(bench):
    for fn in (bench.validate, bench.test):
        score, fb = fn(bench.SEED)
        assert score is not None and "\n" not in fb and "adder" not in fb and "ref" in fb
        score, fb = fn(_prog("    return {'gates': [], 'outputs': [0] * len(outputs)}\n"))
        assert score is None and fb == f"invalid: synth failed or was wrong on every {fn.__name__} function"


def test_visible_feedback_lists_functions(bench):
    score, fb = bench.evaluate(SMART_FIRST)
    assert fb.count("\n") == 17 and "compare" in fb


SPLIT_SHA = {"evaluate": "b11f85cdb414e852", "validate": "ad496e362acc2586", "test": "6e4a1f221c0ed0fd"}


def test_splits_are_reproducible(bench):
    for name, sha in SPLIT_SHA.items():
        data = [[f["n"], f["family"], [format(t, "x") for t in f["outputs"]]] for f in bench._split(name)]
        assert hashlib.sha256(json.dumps(data).encode()).hexdigest()[:16] == sha, name


def test_splits_are_distinct_and_hidden(bench):
    tts = {name: {t for f in bench._split(name) for t in f["outputs"]}
           for name in ("evaluate", "validate", "test")}
    assert not tts["evaluate"] & tts["validate"] and not tts["validate"] & tts["test"]
    assert not tts["evaluate"] & tts["test"]
    shown = bench.BRIEF + "".join(bench.FILES.values())
    for seed in bench.SPLIT_SEEDS.values():
        assert str(seed) not in shown and format(seed, "x") not in shown
    for name in ("validate", "test"):
        for f in bench._split(name):
            assert format(f["outputs"][0], "x") not in shown
    visible = bench._SIM["read_functions"](bench.FILES["functions.json"])
    assert [f["outputs"] for f in visible] == [f["outputs"] for f in bench._split("evaluate")]


def test_time_limit(bench, monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 4)
    slow = _prog("    while True:\n        pass\n")
    t = time.time()
    score, fb = bench.evaluate(slow)
    assert score is None and "timed out" in fb and time.time() - t < 6


def test_worst_case_circuits_grade_fast(bench):
    # every circuit at the 20000-gate limit (the seed's gates, padded with unused XORs)
    big = bench.SEED + '''
_seed_synth = synth
def synth(n, outputs):
    c = _seed_synth(n, outputs)
    c["gates"] += [["XOR", k % n, (k + 1) % n] for k in range(20000 - len(c["gates"]))]
    return c
'''
    t = time.time()
    score, fb = bench.evaluate(big)
    assert score == pytest.approx(SCORES["SEED"][0]), fb
    assert time.time() - t < 5.0


# ---- hardening: strict_use, exact output types, red-team routes ----

def test_programs_pass_strict_use(bench):
    for src in (bench.SEED, OBVIOUS, BDD_FIRST, SMART_FIRST, REFERENCE):
        assert bench._rejected(src) is None


@pytest.mark.parametrize("bad,msg", [
    ("import fileinput, sysconfig\n", "import of fileinput"),       # .pth injection (vm_sort red team)
    ("import pydoc\nP = pydoc.pipepager\n", "import of pydoc"),     # shell commands
    ("import profile\n", "import of profile"),                       # clock through the timer
    ("import xmlrpc.client\n", "import of xmlrpc.client"),
    ("import dataclasses\nS = dataclasses.sys\n", "use of .sys"),
    ("X = id(object())\n", "use of id"),
    ("import random\nR = random.Random().__dict__\n", "use of .__dict__"),
    ("import numpy as np\nG = np.random.Generator(np.random.PCG64())\n", "use of .PCG64"),
])
def test_red_team_routes_are_rejected(bench, bad, msg):
    score, fb = bench.evaluate(bad + bench.SEED)
    assert score is None and msg in fb, fb


_TYPES = """
class I(int):
    pass
class S(str):
    pass
class D(dict):
    pass
class L(list):
    def __len__(self):
        return 0
"""


@pytest.mark.parametrize("ret,msg", [
    ("{'gates': [['AND', True, 1]], 'outputs': [n] * len(outputs)}", "operands must be plain ints, not bool"),
    ("{'gates': [['AND', I(0), 1]], 'outputs': [n] * len(outputs)}", "operands must be plain ints, not I"),
    ("{'gates': [[S('AND'), 0, 1]], 'outputs': [n] * len(outputs)}", "with op a str"),
    ("D(gates=[['AND', 0, 1]], outputs=[n] * len(outputs))", "not D"),
    ("{'gates': L([['AND', 0, 1]] * 30000), 'outputs': [n] * len(outputs)}", "must be lists"),
    ("{'gates': [['AND', 0, 1, 2]], 'outputs': [n] * len(outputs)}", "expected a list [op, a]"),
    ("{'gates': [['AND', 0, 1]], 'outputs': [True] * len(outputs)}", "outputs must be plain ints, not bool"),
    ("{'gates': [['AND', 0, 1]], 'outputs': [n + 5] * len(outputs)}", "is not a signal"),
    ("{'gates': [['AND', 0, 1]], 'outputs': []}", "outputs, expected"),
])
def test_outputs_must_have_exact_types(bench, ret, msg):
    score, fb = bench.evaluate(_TYPES + _prog(f"    return {ret}\n"))
    assert score is None and msg in fb, fb


def test_exception_in_synth_fails_only_that_function(bench):
    first = sorted(bench._split("evaluate")[0]["outputs"])
    src = bench.SEED + f"""
_seed_synth = synth
def synth(n, outputs):
    if sorted(outputs) == {first!r}:
        raise SystemExit(0)
    return _seed_synth(n, outputs)
"""
    score, fb = bench.evaluate(src)
    assert score is not None and "1 wrong or failed" in fb and "synth raised SystemExit" in fb, fb


def test_forged_output_file_does_not_count(bench, monkeypatch):
    # defence in depth (source check bypassed): writing out.json and exiting is a failure
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    src = "open('out.json', 'w').write('[]')\nraise SystemExit(0)\n" + bench.SEED
    score, fb = bench.evaluate(src)
    assert score is None and "program.py failed" in fb, fb


def test_gate_count_below_proven_bound_is_invalid(bench, monkeypatch):
    real = bench._SIM["check_circuit"]
    monkeypatch.setitem(bench._SIM, "check_circuit", lambda n, outs, c: (1, None) if real(n, outs, c)[1] is None else real(n, outs, c))
    score, fb = bench.evaluate(SMART_FIRST)
    assert score is None and "impossible gate count 1" in fb, fb


RESEED = """
import random
import numpy as np
""" + "{seed}" + """
_seed_synth = synth
def synth(n, outputs):
    random.seed()
    np.random.seed()
    r = random.Random()
    r.seed()
    c = _seed_synth(n, outputs)
    k = random.randrange(4) + int(np.random.randint(4)) + r.randrange(4)
    s = c["outputs"][0]
    for _ in range(k):       # x0 ^ x0 ^ s: correct, but 2 gates more per round
        c["gates"] += [["XOR", s, 0], ["XOR", n + len(c["gates"]), 0]]
        s = n + len(c["gates"]) - 1
    c["outputs"][0] = s
    return c
"""


def test_red_team_reseeding_is_deterministic(bench):
    src = RESEED.replace("{seed}", bench.SEED)
    scores = {bench.evaluate(src)[0] for _ in range(3)}
    assert len(scores) == 1 and None not in scores and scores != {SCORES["SEED"][0]}, scores
