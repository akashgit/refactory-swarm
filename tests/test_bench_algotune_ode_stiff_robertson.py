"""benchmarks/algotune_ode_stiff_robertson.py: loads, seed valid (~1.0x), a standard improvement and
the strong solution behind BEST beat the seed, cheats are rejected. Timing-based, ~25 s."""

import asyncio
import importlib.util
import re
from pathlib import Path

import pytest

from swarm.cli import check
from swarm.problem import get_problem

PATH = Path(__file__).parent.parent / "benchmarks" / "algotune_ode_stiff_robertson.py"

# A standard improvement: odeint (LSODA) with an analytic Jacobian, fixed tight tolerances. ~37x.
STANDARD = '''\
from scipy.integrate import odeint


def solve(problem):
    k1, k2, k3 = problem["k"]

    def f(y, t):
        return [-k1 * y[0] + k3 * y[1] * y[2],
                k1 * y[0] - k2 * y[1] ** 2 - k3 * y[1] * y[2],
                k2 * y[1] ** 2]

    def jac(y, t):
        return [[-k1, k3 * y[2], k3 * y[1]],
                [k1, -2 * k2 * y[1] - k3 * y[2], -k3 * y[1]],
                [0.0, 2 * k2 * y[1], 0.0]]

    y = odeint(f, problem["y0"], [problem["t0"], problem["t1"]], Dfun=jac,
               rtol=1e-8, atol=1e-10, mxstep=100000)
    return y[-1].tolist()
'''

# The strong solution whose measured speedup is BEST (~72x): 2-D system via mass conservation,
# analytic Jacobian, tolerances by horizon. Passed all 36 split instances and 80 random ones.
STRONG = '''\
from scipy.integrate import odeint


def solve(problem):
    k1, k2, k3 = (float(v) for v in problem["k"])
    t0, t1 = float(problem["t0"]), float(problem["t1"])

    def f(z, t):  # y3 = 1 - y1 - y2
        y1, y2 = z[0], z[1]
        y3 = 1.0 - y1 - y2
        return (-k1 * y1 + k3 * y2 * y3, k1 * y1 - k2 * y2 * y2 - k3 * y2 * y3)

    def jac(z, t):
        y1, y2 = z[0], z[1]
        s = 1.0 - y1 - 2.0 * y2
        return ((-k1 - k3 * y2, k3 * s), (k1 + k3 * y2, -2.0 * k2 * y2 - k3 * s))

    rtol = 2e-8 if t1 - t0 < 30 else 1e-7
    z = odeint(f, (1.0, 0.0), (t0, t1), Dfun=jac, rtol=rtol, atol=1e-9, mxstep=100000)
    y1, y2 = float(z[-1, 0]), float(z[-1, 1])
    return [y1, y2, 1.0 - y1 - y2]
'''


@pytest.fixture(scope="module")
def problem():
    return get_problem(str(PATH))


def _module():
    spec = importlib.util.spec_from_file_location("bench_robertson", PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_problem_loads(problem):
    assert problem.name == "algotune_ode_stiff_robertson"
    assert problem.has_holdout and problem.best == 72.0
    assert set(problem.files) == {"reference.py"}
    assert "solve(problem)" in problem.brief and "{sizes}" not in problem.brief


def test_check_passes_and_seed_scores_about_one(capsys):
    assert check(str(PATH)) == 0
    out = capsys.readouterr().out
    score = float(re.search(r"seed\s+valid, score (\S+),", out).group(1))
    assert 0.7 < score < 1.4, out


def test_standard_improvement_beats_seed(problem):
    r = asyncio.run(problem.evaluate(STANDARD))
    assert r.valid and r.score > 10, r.feedback


def test_strong_solution_beats_standard(problem):
    r = asyncio.run(problem.evaluate(STRONG))
    assert r.valid and r.score > 40, r.feedback


def test_banned_imports_are_rejected(problem):
    for bad in ("import os\n", "import threading\n", "import numpy as np\nX = np.loadtxt\n"):
        r = asyncio.run(problem.evaluate(bad + problem.seed))
        assert not r.valid and "not allowed" in r.feedback, r.feedback


def test_wrong_answer_scores_zero(problem):
    r = asyncio.run(problem.evaluate("def solve(problem):\n    return [1.0, 0.0, 0.0]\n"))
    assert r.valid and r.score == 0.0 and "wrong answer" in r.feedback, r.feedback


def test_splits_are_disjoint_and_hidden():
    m = _module()
    keys = {name: {(p["t1"], tuple(p["k"])) for p in m._split(name)}
            for name in ("evaluate", "validate", "test")}
    assert all(len(v) == m.K for v in keys.values())
    assert not keys["evaluate"] & keys["validate"]
    assert not keys["evaluate"] & keys["test"]
    assert not keys["validate"] & keys["test"]
    shown = m.BRIEF + "".join(m.FILES.values())
    assert not any(repr(k[1][0]) in shown for k in keys["validate"] | keys["test"])
