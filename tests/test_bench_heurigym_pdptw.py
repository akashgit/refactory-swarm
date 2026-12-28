"""HeuriGym PDPTW benchmark: the problem loads, the seed is valid but scores 0, a standard LNS
scores far higher, banned imports and time overruns are rejected, and the verifier catches each
kind of infeasibility. The first run downloads the 30 instances (about 100 KB)."""

import asyncio
import importlib.util
from pathlib import Path

import pytest

from swarm.problem import get_problem

PATH = Path(__file__).parent.parent / "benchmarks" / "heurigym_pdptw.py"


def ev(p, program, which="evaluate"):
    return asyncio.run(getattr(p, which)(program))


@pytest.fixture(scope="module")
def problem():
    return get_problem(str(PATH))


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_heurigym_pdptw", PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_loads(problem, bench):
    assert problem.name == "heurigym_pdptw" and problem.best == 1.0 and problem.has_holdout
    assert sorted(problem.files) == sorted(f"{n}.pdptw" for n in bench.SPLITS["visible"])
    names = [n for split in bench.SPLITS.values() for n in split]
    assert len(names) == len(set(names)) == len(bench.REFERENCE) == 30
    for name in names:
        inst = bench.parse(bench._text(name))
        assert len(inst["nodes"]) % 2 == 1 and inst["vehicles"] >= 3


def test_seed_valid_and_weak(problem):
    r = ev(problem, problem.seed)
    assert r.valid and r.score < 0.2, r.feedback
    assert "only 10 vehicles are available" in r.feedback      # lc101: a concrete reason
    v = ev(problem, problem.seed, "validate")
    assert v.valid and v.score < 0.2


def test_strong_beats_seed(problem):
    seed = ev(problem, problem.seed)
    r = ev(problem, STRONG)
    assert r.valid and r.score > 0.9 and r.score > seed.score + 0.5, r.feedback
    assert "feasible on 6/6" in r.feedback


def test_banned_use_rejected(problem):
    r = ev(problem, "import os\n\ndef solve(instance, time_limit):\n    return []\n")
    assert not r.valid and "os" in r.feedback
    r = ev(problem, "def solve(instance, time_limit):\n    return open('x').read()\n")
    assert not r.valid and "open" in r.feedback


def test_overrun_and_hang_score_zero(bench, monkeypatch):
    monkeypatch.setattr(bench, "PER_INSTANCE_S", 0.2)
    monkeypatch.setattr(bench, "GRACE_S", 0.1)
    slow = "import time\n\ndef solve(instance, time_limit):\n    time.sleep(0.6)\n    return []\n"
    s, fb = bench._grade(slow, ["lc101"], detail=True)
    assert s == 0.0 and "over the 0.2 s limit" in fb
    hang = "def solve(instance, time_limit):\n    while True:\n        pass\n"
    s, fb = bench._grade(hang, ["lc101"], detail=True)
    assert s == 0.0 and "timed out" in fb


def _tiny(**kw):
    def node(x, y, demand=0.0, early=0.0, late=100.0, service=1.0, pickup=0, delivery=0):
        return dict(x=x, y=y, demand=demand, early=early, late=late, service=service,
                    pickup=pickup, delivery=delivery)
    nodes = {1: node(0, 0, service=0.0), 2: node(3, 4, 5, delivery=3), 3: node(6, 8, -5, pickup=2),
             4: node(0, 1, 5, delivery=5), 5: node(0, 2, -5, pickup=4)}
    inst = {"vehicles": kw.pop("vehicles", 2), "capacity": kw.pop("capacity", 10.0), "depot": 1,
            "nodes": nodes}
    for (v, key), value in kw.get("set", {}).items():
        nodes[v][key] = value
    return inst


@pytest.mark.parametrize("routes, kw, expect", [
    ([[1, 2, 3, 1], [1, 4, 5, 1]], {}, None),
    ([[1, 1], [1, 2, 3, 4, 5, 1]], {"vehicles": 1}, None),
    ([[1, 2, 3, 1], [1, 4, 5, 1]], {"vehicles": 1}, "vehicles are available"),
    ([[1, 3, 2, 1], [1, 4, 5, 1]], {}, "without its pickup"),
    ([[1, 2, 3, 1], [1, 2, 4, 5, 1]], {"vehicles": 3}, "more than once"),
    ([[1, 2, 3, 1]], {}, "not visited"),
    ([[1, 2, 3, 1, 4, 5, 1]], {}, "mid-route"),
    ([[1, 2, 3, 1], [1, 4, 5, 1]], {"set": {(3, "late"): 5.0}}, "time window"),
    ([[1, 2, 4, 3, 5, 1]], {"vehicles": 1, "capacity": 8.0}, "exceeds capacity"),
    ([[1, 2, 3, 1], [1, 4, 5.5, 1]], {}, "node ids"),
    ([[2, 3, 1], [1, 4, 5, 1]], {}, "start and end at the depot"),
])
def test_verifier(bench, routes, kw, expect):
    cost, _, why = bench._verify(_tiny(**kw), routes)
    if expect is None:
        assert cost is not None, why
    else:
        assert cost is None and expect in why, why


def test_verifier_cost(bench):
    cost, used, _ = bench._verify(_tiny(), [[1, 2, 3, 1], [1, 4, 5, 1]])
    assert used == 2 and cost == pytest.approx(5 + 5 + 10 + 1 + 1 + 2)


# A standard heuristic (regret insertion + LNS with a request bank), written for this test.
STRONG = '''\
import math
import random
import time


def solve(instance, time_limit):
    """Regret insertion + large neighbourhood search with a request bank (after Ropke & Pisinger
    2006, simplified): at most V routes, unserved requests cost a large penalty, random / related
    / worst / route removal, greedy or regret-2 reinsertion with noise, simulated annealing."""
    t_end = time.perf_counter() + time_limit * 0.92
    rng = random.Random(0)
    raw, depot = instance["nodes"], instance["depot"]
    ids = [depot] + sorted(v for v in raw if v != depot)
    idx = {v: i for i, v in enumerate(ids)}
    n = len(ids)
    X = [raw[v]["x"] for v in ids]
    Y = [raw[v]["y"] for v in ids]
    E = [raw[v]["early"] for v in ids]
    L = [raw[v]["late"] + 1e-7 for v in ids]
    S = [raw[v]["service"] for v in ids]
    Q = [raw[v]["demand"] for v in ids]
    E[0], L[0], S[0] = 0.0, float("inf"), 0.0
    cap = instance["capacity"] + 1e-9
    V = instance["vehicles"]
    D = [[round(((X[j] - X[i]) ** 2 + (Y[i] - Y[j]) ** 2) ** 0.5, 2) for j in range(n)]
         for i in range(n)]
    P = [i for i in range(1, n) if raw[ids[i]]["pickup"] == 0]
    DEL = {i: idx[raw[ids[i]]["delivery"]] for i in P}
    INF = float("inf")
    PEN = 10000.0

    class Route:
        __slots__ = ("seq", "A", "Z", "W", "cost")

        def __init__(self, seq, fresh=True):
            self.seq = seq
            if fresh:
                self.update()

        def update(self):
            seq = self.seq
            m = len(seq)
            A = [0.0] * m
            W = [0.0] * m
            t = 0.0
            w = 0.0
            for k in range(1, m):
                a, b = seq[k - 1], seq[k]
                t = t + S[a] + D[a][b]
                if t < E[b]:
                    t = E[b]
                A[k] = t
                w += Q[b]
                W[k] = w
            Z = [INF] * m
            z = INF
            for k in range(m - 2, -1, -1):
                a, b = seq[k], seq[k + 1]
                z2 = z - D[a][b] - S[a]
                z = L[a] if L[a] < z2 else z2
                Z[k] = z
            self.A, self.Z, self.W = A, Z, W
            self.cost = sum(D[seq[k]][seq[k + 1]] for k in range(m - 1))

    def best_insert(r, p):
        """Cheapest feasible insertion of pair (p, DEL[p]) into route r: (delta, i, j)."""
        d = DEL[p]
        seq, A, Z, W = r.seq, r.A, r.Z, r.W
        m = len(seq)
        Ep, Lp, Sp, Qp = E[p], L[p], S[p], Q[p]
        Ed, Ld, Sd = E[d], L[d], S[d]
        Dp, Dd = D[p], D[d]
        best = (INF, -1, -1)
        bd = INF
        for i in range(m - 1):
            vi = seq[i]
            if A[i] > Lp:
                break
            if W[i] + Qp > cap:
                continue
            tp = A[i] + S[vi] + D[vi][p]
            if tp > Lp:
                continue
            if tp < Ep:
                tp = Ep
            vn = seq[i + 1]
            dp = D[vi][p] + Dp[vn] - D[vi][vn]
            if dp >= bd:
                continue
            # d directly after p
            td = tp + Sp + Dp[d]
            if td < Ed:
                td = Ed
            if td <= Ld:
                tn = td + Sd + Dd[vn]
                if tn < E[vn]:
                    tn = E[vn]
                if tn <= Z[i + 1]:
                    c = D[vi][p] + Dp[d] + Dd[vn] - D[vi][vn]
                    if c < bd:
                        bd = c
                        best = (c, i, i)
            # d later
            t = tp + Sp + Dp[vn]
            if t < E[vn]:
                t = E[vn]
            j = i + 1
            while j < m - 1:
                vj = seq[j]
                if t > Z[j] or W[j] + Qp > cap or t > Ld:
                    break
                td = t + S[vj] + D[vj][d]
                if td <= Ld:
                    if td < Ed:
                        td = Ed
                    vn2 = seq[j + 1]
                    tn = td + Sd + Dd[vn2]
                    if tn < E[vn2]:
                        tn = E[vn2]
                    if tn <= Z[j + 1]:
                        c = dp + D[vj][d] + Dd[vn2] - D[vj][vn2]
                        if c < bd:
                            bd = c
                            best = (c, i, j)
                vn2 = seq[j + 1]
                t2 = t + S[vj] + D[vj][vn2]
                if t2 < E[vn2]:
                    t2 = E[vn2]
                t = t2
                j += 1
        return best

    def do_insert(r, p, i, j):
        seq = r.seq
        seq.insert(j + 1, DEL[p])
        seq.insert(i + 1, p)
        r.update()

    def insert_all(routes, bank, regret, noise):
        bank = list(bank)
        rng.shuffle(bank)
        nr = len(routes)
        cache = {p: [best_insert(routes[k], p) for k in range(nr)] for p in bank}
        left = []
        while bank:
            choice, choice_val, choice_route = None, -INF, None
            for p in bank:
                opts = cache[p]
                if regret:
                    b1 = b2 = INF
                    k1 = -1
                    for k in range(nr):
                        c = opts[k][0]
                        if c < b1:
                            b2, b1, k1 = b1, c, k
                        elif c < b2:
                            b2 = c
                    if k1 < 0:
                        continue
                    val = (b2 - b1 if b2 < INF else 1e6 - b1)
                else:
                    k1 = min(range(nr), key=lambda k: opts[k][0])
                    b1 = opts[k1][0]
                    if b1 == INF:
                        continue
                    val = -b1
                if noise:
                    val *= 1.0 + noise * (rng.random() - 0.5)
                if val > choice_val:
                    choice, choice_val, choice_route = p, val, k1
            if choice is None:
                left = bank
                break
            c, i, j = cache[choice][choice_route]
            r = routes[choice_route]
            do_insert(r, choice, i, j)
            bank.remove(choice)
            for p in bank:
                cache[p][choice_route] = best_insert(r, p)
        return left

    def total(routes, bank):
        return sum(r.cost for r in routes) + PEN * len(bank)

    def copy(routes):
        out = []
        for r in routes:
            c = Route(r.seq[:], False)
            c.A, c.Z, c.W, c.cost = r.A, r.Z, r.W, r.cost
            out.append(c)
        return out

    def where(routes):
        loc = {}
        for k, r in enumerate(routes):
            for v in r.seq[1:-1]:
                if v in DEL:
                    loc[v] = k
        return loc

    def remove(routes, reqs):
        by = {}
        loc = where(routes)
        for p in reqs:
            if p in loc:
                by.setdefault(loc[p], set()).update((p, DEL[p]))
        for k, gone in by.items():
            r = routes[k]
            r.seq = [v for v in r.seq if v not in gone]
            r.update()

    # relatedness for Shaw removal
    def related(a, b):
        da, db = DEL[a], DEL[b]
        return (D[a][b] + D[da][db]) + 0.2 * (abs(E[a] - E[b]) + abs(E[da] - E[db]))

    # ---- initial solution: V empty routes, regret insertion
    routes = [Route([0, 0]) for _ in range(V)]
    bank = insert_all(routes, P, regret=True, noise=0.0)
    if bank:
        routes2 = [Route([0, 0]) for _ in range(V)]
        bank2 = insert_all(routes2, sorted(P, key=lambda p: L[p]), regret=False, noise=0.0)
        if len(bank2) < len(bank):
            routes, bank = routes2, bank2
    cur_routes, cur_bank = routes, list(bank)
    cur = total(cur_routes, cur_bank)
    best_routes, best_bank, best = copy(cur_routes), list(cur_bank), cur
    npairs = len(P)
    T0 = 0.02 * (sum(r.cost for r in cur_routes) / max(1, npairs)) * 3
    T = T0
    it = 0
    start = time.perf_counter()
    while True:
        now = time.perf_counter()
        if now > t_end:
            break
        frac = (now - start) / max(1e-9, t_end - start)
        T = T0 * (1 - frac) + 1e-3
        routes = copy(cur_routes)
        bank = list(cur_bank)
        served = [p for p in P if p not in set(bank)]
        if not served:
            break
        q = rng.randint(2, max(3, min(25, int(0.3 * npairs))))
        q = min(q, len(served))
        op = rng.random()
        if op < 0.35:
            reqs = rng.sample(served, q)
        elif op < 0.7:
            seed = rng.choice(served)
            reqs = sorted(served, key=lambda p: related(seed, p))[:q]
        elif op < 0.9:
            loc = where(routes)
            gain = []
            for p in served:
                r = routes[loc[p]]
                seq = r.seq
                d = DEL[p]
                ip, idd = seq.index(p), seq.index(d)
                g = D[seq[ip - 1]][p] + D[p][seq[ip + 1]] - D[seq[ip - 1]][seq[ip + 1]]
                g += D[seq[idd - 1]][d] + D[d][seq[idd + 1]] - D[seq[idd - 1]][seq[idd + 1]]
                gain.append((-g * (0.7 + 0.6 * rng.random()), p))
            gain.sort()
            reqs = [p for _, p in gain[:q]]
        else:
            nonempty = [r for r in routes if len(r.seq) > 2]
            r = min(nonempty, key=lambda r: len(r.seq) + rng.random() * 6)
            reqs = [v for v in r.seq if v in DEL]
        remove(routes, reqs)
        bank = insert_all(routes, list(set(bank) | set(reqs)), regret=rng.random() < 0.5,
                          noise=0.3 if rng.random() < 0.5 else 0.0)
        val = total(routes, bank)
        if val < cur - 1e-9 or rng.random() < math.exp(-(val - cur) / T):
            cur_routes, cur_bank, cur = routes, bank, val
            if val < best - 1e-9:
                best_routes, best_bank, best = copy(routes), list(bank), val
        it += 1
    out = [[ids[v] for v in r.seq] for r in best_routes if len(r.seq) > 2]
    for p in best_bank:      # infeasible leftovers: serve them anyway (plan will be infeasible)
        out.append([depot, ids[p], ids[DEL[p]], depot])
    return out
'''
