"""benchmarks/ale_ahc039.py: generator exactness, scorer rules, seed, a stronger solution, bans.

Needs network on first use (downloads the pinned ALE-Bench ahc039.zip into the swarm cache)."""

import asyncio
import hashlib
import importlib.util
import random
from pathlib import Path

import pytest

from swarm.cli import check
from swarm.problem import get_problem

PATH = Path(__file__).parent.parent / "benchmarks" / "ale_ahc039.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("ale_ahc039_under_test", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def problem():
    return get_problem(str(PATH))


# sha256 of tools/in/{0000,0001,0099}.txt in AtCoder's official AHC039 tools archive
# (https://img.atcoder.jp/ahc039/KNtTkgAy.zip), produced by the Rust generator from seeds 0, 1, 99.
ATCODER_INPUT_SHA256 = {
    0: "a378024c5e74451864939f8e3d31b614636fddb79368f7ce123e3201105631d0",
    1: "1bfb30ce6c0a3e21358a06fb53329964414d43674c1827d4b68726c5d2b4b0ba",
    99: "a7ae9bde0462fd41b357521945b9ec189630c68a7c043cd900a21832e785c0b8",
}


# A stronger solution: best perimeter-feasible rectangle on a 50 x 50 grid, then simulated
# annealing that toggles boundary cells while keeping the cell set a simple polygon.
STRONG = '''\
import random
import time

import numpy as np

G = 50
W = 100000 // G
BUDGET = {budget}
RING = ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))


def _tables():
    ok = [[False] * 256, [False] * 256]
    dv = [[0] * 256, [0] * 256]
    for mask in range(256):
        b = [(mask >> k) & 1 for k in range(8)]
        trans = sum(b[k] != b[(k + 1) % 8] for k in range(8))
        for s in (0, 1):
            pinch = any(b[c] == s and b[c - 1] != s and b[(c + 1) % 8] != s for c in (1, 3, 5, 7))
            ok[s][mask] = trans == 2 and not pinch
            before = after = 0
            for c in (1, 3, 5, 7):
                k_out = b[c - 1] + b[c] + b[(c + 1) % 8]
                before += (k_out + (1 - s)) in (1, 3)
                after += (k_out + s) in (1, 3)
            dv[s][mask] = after - before
    return ok, dv


OK, DV = _tables()


def solve(input_text):
    t0 = time.process_time()
    rnd = random.Random(12345)
    a = np.array(input_text.split(), dtype=np.int64)
    n = int(a[0])
    xy = a[1:].reshape(-1, 2)
    gi = np.minimum(xy[:, 0] // W, G - 1)
    gj = np.minimum(xy[:, 1] // W, G - 1)
    val = np.zeros((G, G), dtype=np.int64)
    np.add.at(val, (gi[:n], gj[:n]), 1)
    np.add.at(val, (gi[n:], gj[n:]), -1)
    max_half = 400000 // W // 2
    best, rect = -10 ** 9, (0, 0, 0, 0)
    for i0 in range(G):
        col = np.zeros(G, dtype=np.int64)
        for i1 in range(i0, G):
            col += val[i1]
            h = i1 - i0 + 1
            if h >= max_half:
                break
            wmax = max_half - h
            cur, start = 0, 0
            for j in range(G):
                if cur <= 0:
                    cur, start = 0, j
                cur += int(col[j])
                if j - start + 1 > wmax:
                    cur -= int(col[start])
                    start += 1
                if cur > best:
                    best, rect = cur, (i0, i1, start, j)
    S = G + 2
    inr = [0] * (S * S)
    v = [0] * (S * S)
    for i in range(G):
        for j in range(G):
            v[(i + 1) * S + j + 1] = int(val[i, j])
    i0, i1, j0, j1 = rect
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            inr[(i + 1) * S + j + 1] = 1
    ring = [di * S + dj for di, dj in RING]
    perim = 2 * ((i1 - i0 + 1) + (j1 - j0 + 1))
    verts, score, max_perim = 4, best, 400000 // W
    best_score, best_inr = score, inr[:]
    T0, T1 = 30.0, 0.3
    cells = [(i + 1) * S + j + 1 for i in range(G) for j in range(G)]
    it, temp = 0, T0
    while True:
        it += 1
        if it & 255 == 0:
            el = (time.process_time() - t0) / BUDGET
            if el >= 1.0:
                break
            temp = T0 * (T1 / T0) ** el
        p = cells[rnd.randrange(G * G)]
        s = inr[p]
        k4 = inr[p - S] + inr[p + 1] + inr[p + S] + inr[p - 1]
        if s == 1:
            if k4 == 4:
                continue
            d, dp = -v[p], 2 * k4 - 4
        else:
            if k4 == 0:
                continue
            d, dp = v[p], 4 - 2 * k4
        if perim + dp > max_perim:
            continue
        mask = 0
        for k in range(8):
            if inr[p + ring[k]]:
                mask |= 1 << k
        ns = 1 - s
        if not OK[ns][mask]:
            continue
        dvv = DV[ns][mask]
        if verts + dvv > 1000:
            continue
        if d >= 0 or rnd.random() < 2.718281828 ** (d / temp):
            inr[p] = ns
            score += d
            perim += dp
            verts += dvv
            if score > best_score:
                best_score, best_inr = score, inr[:]
    return _polygon(best_inr, S)


def _polygon(inr, S):
    nxt = {{}}
    for i in range(1, S - 1):
        for j in range(1, S - 1):
            p = i * S + j
            if not inr[p]:
                continue
            x, y = i - 1, j - 1
            if not inr[p - 1]:
                nxt[(x, y)] = (x + 1, y)
            if not inr[p + S]:
                nxt[(x + 1, y)] = (x + 1, y + 1)
            if not inr[p + 1]:
                nxt[(x + 1, y + 1)] = (x, y + 1)
            if not inr[p - S]:
                nxt[(x, y + 1)] = (x, y)
    start = min(nxt)
    path, cur = [start], nxt[start]
    while cur != start:
        path.append(cur)
        cur = nxt[cur]
    m = len(path)
    keep = []
    for k in range(m):
        a, b, c = path[k - 1], path[k], path[(k + 1) % m]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) != 0:
            keep.append(b)
    return "\\n".join([str(len(keep))] + [f"{{x * W}} {{y * W}}" for x, y in keep]) + "\\n"
'''


def test_problem_loads(problem, bench):
    assert problem.name == "ale_ahc039"
    assert problem.has_holdout and problem.best == bench.BEST
    assert "solve(input_text: str) -> str" in problem.brief
    assert sorted(problem.files) == [f"in_{k:04d}.txt" for k in range(bench.N_CASES)]


def test_splits_are_disjoint_and_hidden_inputs_not_in_files(bench):
    s = bench._splits()
    assert len(s["visible"]) == len(s["validate"]) == len(s["test"]) == bench.N_CASES
    assert not (set(s["visible"]) & set(s["validate"]) or set(s["visible"]) & set(s["test"])
                or set(s["validate"]) & set(s["test"]))
    files = set(bench.FILES.values())
    assert all(bench._case(seed)[0] not in files for seed in s["validate"] + s["test"])


@pytest.mark.parametrize("seed", sorted(ATCODER_INPUT_SHA256))
def test_generator_matches_atcoder_inputs(bench, seed):
    assert hashlib.sha256(bench._gen(seed).encode()).hexdigest() == ATCODER_INPUT_SHA256[seed]


def _literal_score(ps, poly, n=5000):
    """Line-by-line port of the inside test in AtCoder's compute_score_details."""
    score = 1
    for i, r in enumerate(ps):
        inside = False
        for j, p in enumerate(poly):
            q = poly[(j + 1) % len(poly)]
            x0, x1, y0, y1 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
            if x0 <= r[0] <= x1 and y0 <= r[1] <= y1:
                inside = True
                break
            if p[1] == q[1] and p[1] > r[1] and x0 <= r[0] < x1:
                inside = not inside
        if inside:
            score += 1 if i < n else -1
    return max(score, 0)


def test_scorer_matches_literal_port_with_fish_on_edges(bench):
    text, pts = bench._case(3)
    ps = [tuple(p) for p in pts.tolist()]
    rnd = random.Random(1)
    checked = 0
    while checked < 8:
        # an L-shaped polygon whose edges pass through fish coordinates
        (xa, xb), (ya, yb, yc) = sorted(rnd.sample(range(5000), 2)), sorted(rnd.sample(range(5000), 3))
        xa, xb, ya, yb, yc = ps[xa][0], ps[xb][0], ps[ya][1], ps[yb][1], ps[yc][1]
        if not (xa < xb - 2 and ya < yb < yc):
            continue
        xm = rnd.randint(xa + 1, xb - 1)
        poly = [(xa, ya), (xb, ya), (xb, yc), (xm, yc), (xm, yb), (xa, yb)]
        out = "6\n" + "\n".join(f"{x} {y}" for x, y in poly)
        assert bench._score(pts, out)[0] == _literal_score(ps, poly)
        checked += 1


def test_scorer_rejects_invalid_polygons(bench):
    _, pts = bench._case(0)
    cases = {
        "3\n0 0\n10 0\n10 10\n": "Out of range: 3",
        "4\n0 0\n10 0\n10 10\n0 100001\n": "Out of range: 100001",
        "4\n0 0\n10 0\n10 10\n0 x\n": "Parse error",
        "4\n0 0\n10 0\n10 10\n": "Unexpected EOF",
        "": "empty output",
        "4\n0 0\n10 0\n5 10\n0 10\n": "not parallel",
        "4\n0 0\n10 0\n10 10\n10 10\n": "same coordinates",
        "4\n0 0\n10 0\n5 0\n5 10\n": "folds back",
        # edge 3 (x = 4) crosses edge 0 (y = 5)
        "8\n0 5\n10 5\n10 10\n4 10\n4 0\n6 0\n6 20\n0 20\n": "edges 0 and 3",
        # simple, but perimeter 599998
        "8\n0 0\n100000 0\n100000 100000\n60000 100000\n60000 1\n40000 1\n"
        "40000 100000\n0 100000\n": "too long",
    }
    for out, msg in cases.items():
        with pytest.raises(ValueError, match=msg):
            bench._score(pts, out)
    # the whole square: perimeter exactly 400000 is allowed; every fish is inside
    full = bench._score(pts, "4\n0 0\n100000 0\n100000 100000\n0 100000\n")
    assert full[0] == 1 and full[1]["a"] == full[1]["b"] == 5000 and full[1]["len"] == 400000
    # several polygons: only the last one is scored
    two = "4\n0 0\n100000 0\n100000 100000\n0 100000\n4\n0 0\n10 0\n10 10\n0 10\n"
    assert bench._score(pts, two)[1]["len"] == 40


def test_seed_is_valid(problem):
    r = asyncio.run(problem.evaluate(problem.seed))
    assert r.valid and 300 < r.score < 800, r.feedback
    assert "per case" in r.feedback and "seed 0" in r.feedback
    assert check(str(PATH)) == 0


def test_stronger_solution_beats_seed(problem):
    seed = asyncio.run(problem.evaluate(problem.seed))
    strong = asyncio.run(problem.evaluate(STRONG.format(budget=0.3)))
    assert strong.valid, strong.feedback
    assert strong.score > 2 * seed.score, (strong.score, seed.score)
    hidden = asyncio.run(problem.validate(STRONG.format(budget=0.3)))
    assert hidden.valid and hidden.score > 2 * asyncio.run(problem.validate(problem.seed)).score


def test_banned_imports_and_file_access_are_rejected(problem):
    for prog, word in [("import os\ndef solve(t):\n    return ''\n", "os"),
                       ("import numpy as np\ndef solve(t):\n    return str(np.loadtxt('x'))\n",
                        "loadtxt"),
                       ("def solve(t):\n    return open('in_0000.txt').read()\n", "open")]:
        r = asyncio.run(problem.evaluate(prog))
        assert not r.valid and word in r.feedback


def test_broken_outputs_are_reported(problem):
    r = asyncio.run(problem.evaluate("def solve(t):\n    return '4\\n0 0\\n1 1\\n2 2\\n3 3\\n'\n"))
    assert not r.valid and "not parallel" in r.feedback
    r = asyncio.run(problem.evaluate("def solve(t):\n    raise ValueError('boom')\n"))
    assert not r.valid and "boom" in r.feedback
    r = asyncio.run(problem.evaluate("x = 1\n"))
    assert not r.valid and "solve" in r.feedback


def test_time_limit_zeroes_only_that_case(bench, monkeypatch):
    monkeypatch.setattr(bench, "_splits", lambda: {"visible": [0, 1]})
    seed_body = bench.SEED.split("\n", 1)[1]
    prog = ("def solve(input_text):\n"
            "    if input_text.split()[1] == '54597':   # first mackerel of seed 0\n"
            "        while True:\n"
            "            pass\n" + seed_body)
    score, feedback = bench.evaluate(prog)
    assert "seed 0: TLE" in feedback and "1 invalid" in feedback
    monkeypatch.setattr(bench, "_splits", lambda: {"visible": [1]})
    assert score == bench.evaluate(bench.SEED)[0] / 2   # case 1 counts, case 0 scores 0
