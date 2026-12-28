"""benchmarks/algotune_ode_stiff_vanderpol.py: loads, seed valid (~1.0x), a standard improvement and
the strong solution behind BEST beat the seed, cheats are rejected. Timing-based, ~60 s (the
reference solver itself takes 0.1-0.7 s per instance)."""

import asyncio
import importlib.util
import re
from pathlib import Path

import pytest

from swarm.cli import check
from swarm.problem import get_problem

PATH = Path(__file__).parent.parent / "benchmarks" / "algotune_ode_stiff_vanderpol.py"

# A standard improvement: swap Radau for LSODA with an analytic Jacobian, tight tolerances. ~27x.
# (Passes all 24 split instances, but failed 1 of 60 random ones: instances that end inside a
# relaxation jump are very sensitive.)
STANDARD = '''\
from scipy.integrate import solve_ivp


def solve(problem):
    mu = float(problem["mu"])

    def f(t, y):
        return [y[1], mu * ((1 - y[0] ** 2) * y[1] - y[0])]

    def jac(t, y):
        return [[0.0, 1.0], [mu * (-2 * y[0] * y[1] - 1), mu * (1 - y[0] ** 2)]]

    sol = solve_ivp(f, [problem["t0"], problem["t1"]], problem["y0"], method="LSODA",
                    rtol=1e-11, atol=1e-13, jac=jac)
    return sol.y[:, -1].tolist()
'''

# The strong solution whose measured speedup is BEST (~90x): odeint (LSODA, Fortran driver, less
# Python overhead) with an analytic Jacobian. rtol 1e-10 fails the visible mu=59 instance, which
# ends mid-jump; 1e-11 passed all 24 split instances and 100 random ones.
STRONG = '''\
from scipy.integrate import odeint


def solve(problem):
    mu = float(problem["mu"])

    def f(y, t):
        x, v = y[0], y[1]
        return (v, mu * ((1.0 - x * x) * v - x))

    def jac(y, t):
        x, v = y[0], y[1]
        return ((0.0, 1.0), (mu * (-2.0 * x * v - 1.0), mu * (1.0 - x * x)))

    z = odeint(f, problem["y0"], (problem["t0"], problem["t1"]), Dfun=jac,
               rtol=1e-11, atol=1e-13, mxstep=1000000)
    return [float(z[-1, 0]), float(z[-1, 1])]
'''


@pytest.fixture(scope="module")
def problem():
    return get_problem(str(PATH))


def _module():
    spec = importlib.util.spec_from_file_location("bench_vanderpol", PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_problem_loads(problem):
    assert problem.name == "algotune_ode_stiff_vanderpol"
    assert problem.has_holdout and problem.best > 50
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
    assert r.valid and r.score > 50, r.feedback


def test_banned_imports_are_rejected(problem):
    for bad in ("import os\n", "import threading\n", "import numpy as np\nX = np.loadtxt\n"):
        r = asyncio.run(problem.evaluate(bad + problem.seed))
        assert not r.valid and "not allowed" in r.feedback, r.feedback


def test_wrong_answer_scores_zero(problem):
    r = asyncio.run(problem.evaluate("def solve(problem):\n    return problem['y0']\n"))
    assert r.valid and r.score == 0.0 and "wrong answer" in r.feedback, r.feedback


def test_splits_are_disjoint_and_hidden():
    m = _module()
    keys = {name: {(p["mu"], p["y0"][0]) for p in m._split(name)}
            for name in ("evaluate", "validate", "test")}
    assert all(len(v) == m.K for v in keys.values())
    assert not keys["evaluate"] & keys["validate"]
    assert not keys["evaluate"] & keys["test"]
    assert not keys["validate"] & keys["test"]
    shown = m.BRIEF + "".join(m.FILES.values())
    assert not any(repr(k[1]) in shown for k in keys["validate"] | keys["test"])
