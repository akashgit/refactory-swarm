"""Tests for benchmarks/srbench.py (LLM-SRBench LSR-Synth, fit-the-skeleton form).

The first run downloads about 1.5 MB of CSV data into the swarm cache, so it needs network access.
No model calls.

GROUND_TRUTH holds the published LSR-Synth equations (from the solve.sh of each Harbor task at the
pinned commit) written as skeletons with the same shared constants. Its x0 is a rough guess
(often off by a factor of 2 to 10). Only growth_2's frequency has to be close (0.57 works and 0.5
does not). Its evaluate score is BEST.

Measured on an Apple-silicon laptop (evaluate / validate / test):
- SEED: 0.0458 / 0.0710 / 0.0066.
- NAIVE (textbook guesses: logistic growth, power-law kinetics, damped driven Duffing, power-law
  stress with linear thermal softening): 0.0578 / 0.0907 / 0.0179.
- PARTIAL (true forms for growth_1, kinetics_1, oscillator_2 and stress_1; linear elsewhere):
  0.5126 / 0.5191 / 0.5030.
- GROUND_TRUTH: 0.9982 / 1.0000 / 0.9928. Without x0: 0.8733 / 0.8765 / 0.8678.
- Wall time per call: 0.35 s for SEED, 1.2 s for GROUND_TRUTH, 2.6 to 3.4 s for NAIVE.
- Noise: SEED and GROUND_TRUTH were each re-scored 5 times with every grader. The scores were
  identical to 10 decimals (sd 0), because fitting is deterministic and no fit came near its 5 s
  budget.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "srbench.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_srbench", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GROUND_TRUTH = '''\
import numpy as np


def growth_1(X, p):            # BPG1: r P exp(-a t) + r P^2 / (b P + 1)
    t, P = X[:, 0], X[:, 1]
    return p[0] * P * np.exp(-p[1] * t) + p[0] * P ** 2 / (p[2] * P + 1)


def growth_2(X, p):            # BPG12: a P sin(w t) + r (1 - P/K) P
    t, P = X[:, 0], X[:, 1]
    return p[0] * P * np.sin(p[1] * t) + p[2] * (1 - P / p[3]) * P


def kinetics_1(X, p):          # CRK12: -k A exp(-c t) + d sin(log(A + 1))
    t, A = X[:, 0], X[:, 1]
    return -p[0] * A * np.exp(-p[1] * t) + p[2] * np.sin(np.log(A + 1))


def kinetics_2(X, p):          # CRK14: -k sqrt(A) - k A exp(-c t) + d sin(w A)
    t, A = X[:, 0], X[:, 1]
    return -p[0] * np.sqrt(A) - p[0] * A * np.exp(-p[1] * t) + p[2] * np.sin(p[3] * A)


def oscillator_1(X, p):        # PO37: F sin t - alpha v^3 - 2 beta v - w0^2 (gamma t + 1) x
    x, t, v = X[:, 0], X[:, 1], X[:, 2]
    return p[0] * np.sin(t) - p[1] * v ** 3 - 2 * p[2] * v - p[3] * (p[4] * t + 1) * x


def oscillator_2(X, p):        # PO43: F sin t - beta sin(x) v - 2 beta v - mu (1 - x^2) v - w0^2 x exp(-|x|)
    x, t, v = X[:, 0], X[:, 1], X[:, 2]
    return (p[0] * np.sin(t) - p[1] * np.sin(x) * v - 2 * p[1] * v - p[2] * (1 - x ** 2) * v
            - p[3] * x * np.exp(-np.abs(x)))


def stress_1(X, p):            # MatSci11: A eps^n exp(-E / (8.314 T)) + B eps^3 (T - T0)
    eps, T = X[:, 0], X[:, 1]
    return p[0] * eps ** p[1] * np.exp(-p[2] / (8.314 * T)) + p[3] * eps ** 3 * (T - p[4])


def stress_2(X, p):            # MatSci22: a eps^2 + b eps sin(T - T0)
    eps, T = X[:, 0], X[:, 1]
    return p[0] * eps ** 2 + p[1] * eps * np.sin(T - p[2])


MODELS = {
    "growth_1": {"f": growth_1, "n_params": 3, "x0": [0.3, 0.05, 10]},
    "growth_2": {"f": growth_2, "n_params": 4, "x0": [0.9, 0.57, 0.7, 66]},
    "kinetics_1": {"f": kinetics_1, "n_params": 3, "x0": [0.45, 0.2, 0.5]},
    "kinetics_2": {"f": kinetics_2, "n_params": 4, "x0": [0.13, 0.02, 0.04, 0.58]},
    "oscillator_1": {"f": oscillator_1, "n_params": 5, "x0": [0.5, 0.5, 0.1, 1, 0.01]},
    "oscillator_2": {"f": oscillator_2, "n_params": 4, "x0": [0.5, 0.1, 0.5, 1]},
    "stress_1": {"f": stress_1, "n_params": 5, "x0": [60, 0.5, 56, 7.6, 344]},
    "stress_2": {"f": stress_2, "n_params": 3, "x0": [72, 7.7, 287.8]},
}
'''

# True forms for half the sub-problems, the seed's linear model for the rest.
PARTIAL = GROUND_TRUTH.split("MODELS = {")[0] + '''
def linear(X, p):
    return X @ p[:-1] + p[-1]


MODELS = {
    "growth_1": {"f": growth_1, "n_params": 3, "x0": [0.3, 0.05, 10]},
    "growth_2": {"f": linear, "n_params": 3},
    "kinetics_1": {"f": kinetics_1, "n_params": 3, "x0": [0.45, 0.2, 0.5]},
    "kinetics_2": {"f": linear, "n_params": 3},
    "oscillator_1": {"f": linear, "n_params": 4},
    "oscillator_2": {"f": oscillator_2, "n_params": 4, "x0": [0.5, 0.1, 0.5, 1]},
    "stress_1": {"f": stress_1, "n_params": 5, "x0": [60, 0.5, 56, 7.6, 344]},
    "stress_2": {"f": linear, "n_params": 3},
}
'''

# What a first attempt from textbook knowledge alone might look like.
NAIVE = '''\
import numpy as np


def logistic(X, p):
    P = X[:, 1]
    return p[0] * P * (1 - P / p[1])


def power_law(X, p):
    A = X[:, 1]
    return -p[0] * np.abs(A) ** p[1] + p[2]


def duffing(X, p):
    x, t, v = X[:, 0], X[:, 1], X[:, 2]
    return p[0] * np.sin(p[4] * t) - p[1] * v - p[2] * x - p[3] * x ** 3


def softening(X, p):
    eps, T = X[:, 0], X[:, 1]
    return p[0] * np.abs(eps) ** p[1] * (1 - p[2] * (T - 300))


MODELS = {
    "growth_1": {"f": logistic, "n_params": 2, "x0": [0.3, 1000]},
    "growth_2": {"f": logistic, "n_params": 2, "x0": [0.3, 100]},
    "kinetics_1": {"f": power_law, "n_params": 3, "x0": [0.1, 1, 0.1]},
    "kinetics_2": {"f": power_law, "n_params": 3, "x0": [0.1, 1, 0.1]},
    "oscillator_1": {"f": duffing, "n_params": 5, "x0": [0.5, 0.1, 1, 0.1, 1]},
    "oscillator_2": {"f": duffing, "n_params": 5, "x0": [0.5, 0.1, 1, 0.1, 1]},
    "stress_1": {"f": softening, "n_params": 3, "x0": [100, 0.5, 0.001]},
    "stress_2": {"f": softening, "n_params": 3, "x0": [100, 0.5, 0.001]},
}
'''


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "srbench" and p.has_holdout
    assert sorted(p.files) == sorted(f"{pid}_train.csv" for pid in bench.IDS)
    assert len(bench.IDS) == 8
    for pid, d in bench.DATA.items():
        assert d["train"].shape[0] == 4000 and d["test"].shape[0] == 500
        assert d["ood_test"].shape[0] == 500
        # the visible OOD rows are beyond the cut and the hidden OOD is beyond all training rows
        prog = d["cols"].index(bench.PROBLEMS[pid][1])
        assert d["vis_ood"][:, prog].min() > d["cut"] >= d["vis_fit"][:, prog].max()
        assert d["ood_test"][:, prog].min() > d["train"][:, prog].max()


def test_seed_is_valid_and_weak(bench):
    score, fb = bench.evaluate(bench.SEED)
    assert score is not None, fb
    assert 0.0 < score < 0.1, fb
    for fn in (bench.validate, bench.test):
        s, fb = fn(bench.SEED)
        assert s is not None and 0.0 <= s < 0.15, fb


def test_partial_solution_beats_seed(bench):
    seed = bench.evaluate(bench.SEED)[0]
    score, fb = bench.evaluate(PARTIAL)
    assert score is not None, fb
    assert score > seed + 0.4, fb
    assert bench.test(PARTIAL)[0] > bench.test(bench.SEED)[0] + 0.4


def test_ground_truth_matches_best(bench):
    score, fb = bench.evaluate(GROUND_TRUTH)
    assert score == pytest.approx(bench.BEST, abs=2e-4), fb
    assert bench.validate(GROUND_TRUTH)[0] > 0.99
    assert bench.test(GROUND_TRUTH)[0] > 0.99


def test_naive_first_attempt_is_far_from_best(bench):
    score, fb = bench.evaluate(NAIVE)
    assert score is not None and score < 0.2, fb


@pytest.mark.parametrize("bad", [
    "import os\n" + "MODELS = {}\n",
    "import numpy as np\nX = np.loadtxt('growth_1_train.csv')\nMODELS = {}\n",
    "MODELS = {}\nf = open('x')\n",
    "import numpy as np\ng = getattr(np, 'load')\nMODELS = {}\n",
    "from numpy import loadtxt\nMODELS = {}\n",
    "from scipy import io\nMODELS = {}\n",
])
def test_banned_use_is_rejected(bench, bad):
    score, fb = bench.evaluate(bad)
    assert score is None and "not allowed" in fb


def test_failures_are_per_sub_problem(bench):
    program = bench.SEED.replace('"stress_2": {"f": linear, "n_params": 3},', "") \
        .replace('"growth_2": {"f": linear, "n_params": 3}', '"growth_2": {"f": linear, "n_params": 11}')
    score, fb = bench.evaluate(program)
    assert score is not None and score > 0, fb
    assert "stress_2: missing from MODELS" in fb and "growth_2: n_params" in fb


def test_too_long_program_is_rejected(bench):
    score, fb = bench.evaluate(bench.SEED + "#" * bench.MAX_CHARS)
    assert score is None and "limit" in fb
