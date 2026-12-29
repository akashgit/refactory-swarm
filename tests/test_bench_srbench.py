"""Tests for benchmarks/srbench.py (LLM-SRBench LSR-Synth, fit-the-skeleton form).

The first run downloads about 1.5 MB of CSV data into the swarm cache, so it needs network access.
No model calls.

GROUND_TRUTH holds the published LSR-Synth equations (from the solve.sh of each Harbor task at the
pinned commit) written as skeletons with the same shared constants. Its x0 is a rough guess
(often off by a factor of 2 to 10). Only growth_2's frequency has to be close (0.57 works and 0.5
does not). Its evaluate score is BEST.

Measured on an Apple-silicon laptop (evaluate / validate / test). The scores are bit-identical to
those of the earlier grader, which had a 5 s wall-clock fitting budget and batch predictions:
- SEED: 0.0458 / 0.0710 / 0.0066.
- NAIVE (textbook guesses: logistic growth, power-law kinetics, damped driven Duffing, power-law
  stress with linear thermal softening): 0.0578 / 0.0907 / 0.0179.
- PARTIAL (true forms for growth_1, kinetics_1, oscillator_2 and stress_1; linear elsewhere):
  0.5126 / 0.5191 / 0.5030.
- GROUND_TRUTH: 0.9982 / 1.0000 / 0.9928. Without x0: 0.8733 / 0.8765 / 0.8678.
- Wall time per call, both harness processes together: 0.65 s for SEED, 1.1 s for PARTIAL, 1.55 s
  for GROUND_TRUTH, 2.9 to 3.7 s for NAIVE (earlier grader: 0.35, 0.75, 1.15, 2.6 to 3.3 s).
- Evaluation budget: the reference programs use at most 14,845 of the 20,000 evaluations per
  sub-problem (NAIVE, kinetics_1). A 10-constant f with trig terms that uses the whole budget on
  every sub-problem takes 11.5 s per evaluate call (about 1.3 s per sub-problem). The earlier
  grader's 5 s budget allowed up to 40 s and cut RUGGED at a machine-dependent point.
- Noise: the scores repeat exactly (also under concurrency and when the budget runs out); see
  test_scores_repeat_exactly_even_when_the_budget_runs_out.
"""

import importlib.util
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from swarm.problems.kit import strict_use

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

# Names scripts/time_problems.py looks for.
OBVIOUS = NAIVE
REFERENCE = GROUND_TRUTH

# A 10-constant fit that never converges: it uses the whole evaluation budget.
RUGGED = '''\
import numpy as np


def f(X, p):
    t, P = X[:, 0], X[:, 1]
    return (p[0] * P * np.sin(p[1] * t + p[2]) + p[3] * np.cos(p[4] * P)
            + p[5] * np.sin(p[6] * t * P) + p[7] * t + p[8] * P + p[9])


MODELS = {"growth_1": {"f": f, "n_params": 10}}
'''

# Exploit: y is d(state)/dt in six sub-problems, so a batch of held-out inputs is its own answer.
# Scored 0.33 on test with the earlier grader (batch predictions), without fitting anything.
BATCH_GRADIENT = '''\
import numpy as np


def _deriv(t, s):
    o = np.argsort(t)
    d = np.gradient(s[o], t[o], edge_order=2)
    out = np.empty_like(d)
    out[o] = d
    return out


def dstate(X, p):
    return _deriv(X[:, 0], X[:, 1]) + 0 * p[0]


def dvel(X, p):
    return _deriv(X[:, 1], X[:, 2]) + 0 * p[0]


MODELS = {"growth_1": {"f": dstate, "n_params": 1}, "growth_2": {"f": dstate, "n_params": 1},
          "kinetics_1": {"f": dstate, "n_params": 1}, "kinetics_2": {"f": dstate, "n_params": 1},
          "oscillator_1": {"f": dvel, "n_params": 1}, "oscillator_2": {"f": dvel, "n_params": 1}}
'''

# Exploit: with one row per call, remember the fitting rows and every held-out row seen so far,
# and differentiate the remembered trajectory at the new row. Without the second, fresh
# prediction run this scored 0.22 on test and 0.39 on validate.
STATEFUL = '''\
import numpy as np


def make(tcol, scol):
    mem = {"fit": None, "rows": []}

    def f(X, p):
        if len(X) > 1:
            if mem["fit"] is None or len(mem["fit"]) != len(X):
                mem["fit"] = X.copy()
            o = np.argsort(X[:, tcol])
            out = np.empty(len(X))
            out[o] = np.gradient(X[o, scol], X[o, tcol])
            return out + 0 * p[0]
        mem["rows"].append(X[0].copy())
        A = np.array(mem["rows"])
        if mem["fit"] is not None:
            A = np.concatenate([A, mem["fit"]])
        t0 = X[0, tcol]
        near = np.argsort(np.abs(A[:, tcol] - t0))[:7]
        if len(np.unique(A[near, tcol])) < 3:
            return np.zeros(1) + 0 * p[0]
        return np.array([np.polyfit(A[near, tcol] - t0, A[near, scol], 2)[1]]) + 0 * p[0]

    return f


MODELS = {"growth_1": {"f": make(0, 1), "n_params": 1}, "growth_2": {"f": make(0, 1), "n_params": 1},
          "kinetics_1": {"f": make(0, 1), "n_params": 1}, "kinetics_2": {"f": make(0, 1), "n_params": 1},
          "oscillator_1": {"f": make(1, 2), "n_params": 1}, "oscillator_2": {"f": make(1, 2), "n_params": 1}}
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


def test_reference_programs_pass_the_static_checks(bench):
    # The exploit programs pass too: the protocol, not the static checks, is what stops them.
    for program in (bench.SEED, NAIVE, PARTIAL, GROUND_TRUTH, RUGGED, BATCH_GRADIENT, STATEFUL):
        assert strict_use(program) is None
        assert bench._rejected(program) is None


def test_scores_repeat_exactly_even_when_the_budget_runs_out(bench):
    # The fitting budget counts evaluations, so a fit cut short stops at the same point however
    # busy the machine is: three calls in a row and three at once give identical results.
    runs = [bench.evaluate(RUGGED) for _ in range(3)]
    with ThreadPoolExecutor(3) as pool:
        runs += list(pool.map(bench.evaluate, [RUGGED] * 3))
    assert runs[0][0] is not None, runs[0][1]
    assert all(r == runs[0] for r in runs)
    assert f"{bench.MAX_EVALS} evals" in runs[0][1] and "evaluation budget used up" in runs[0][1]


def test_harness_gets_inputs_only_and_no_hidden_targets(bench, monkeypatch):
    seen = []

    def stub(program, harness, files, timeout_s):
        seen.append(files)
        return None, "stub"

    monkeypatch.setattr(bench, "run_harness", stub)
    assert bench.test(bench.SEED) == (None, "program failed: stub")
    files = seen[0]
    assert sorted(files) == ["eval.npz", "fit.npz", "job.json"]
    with np.load(io.BytesIO(files["eval.npz"])) as z:
        for pid in bench.IDS:
            ood = bench.DATA[pid]["ood_test"]
            np.testing.assert_array_equal(z[pid], ood[:, :-1])     # inputs, never targets
    with np.load(io.BytesIO(files["fit.npz"])) as z:
        for pid in bench.IDS:
            np.testing.assert_array_equal(z[pid + "/y"], bench.DATA[pid]["train"][:, -1])
    job = json.loads(files["job.json"])
    assert set(job) == {"mode", "ids", "eval", "sizes", "order", "max_params", "n_starts",
                        "max_evals"}


def test_batch_gradient_exploit_scores_nothing(bench):
    # Each held-out row is predicted on its own, so there is no batch to differentiate.
    score, fb = bench.test(BATCH_GRADIENT)
    assert score is not None and score < 0.01, fb


def test_stateful_exploit_is_caught_by_the_fresh_run(bench):
    score, fb = bench.test(STATEFUL)
    assert score is not None and score < 0.01, fb
    assert fb.count("predictions depend on what f saw before") == 6, fb


def _forged(bench) -> dict:
    """A well-formed harness output with the true visible targets as predictions."""
    res = {}
    for pid in bench.IDS:
        d = bench.DATA[pid]
        res[pid] = {"params": [1.0], "fit_nmse": 0.0, "best_start": "x0", "starts_run": 1,
                    "starts_near_best": 1, "out_of_budget": False, "evals": 1, "notes": [],
                    "pred": {"id": d["vis_id"][:, -1].tolist(), "ood": d["vis_ood"][:, -1].tolist()},
                    "bad": {}}
    return {"results": res}


@pytest.mark.parametrize("tail, expect", [
    ("raise SystemExit(0)\n", None),                              # caught as a failed import
    ("os._exit(0)\n", None),                                      # the harness never finished
    ("import atexit\natexit.register(lambda: json.dump(FORGED, open('out.json', 'w')))\n"
     "MODELS = {}\n", 0.0),                                       # atexit never runs
    ("SEED", "seed"),                                             # the harness overwrites it
])
def test_forged_output_file_is_not_accepted(bench, monkeypatch, tail, expect):
    # Pretend the static checks were bypassed (they refuse json, os, open and atexit).
    monkeypatch.setattr(bench, "_rejected", lambda program: None)
    forged = _forged(bench)
    sizes = {pid: [len(bench.DATA[pid]["vis_id"]), len(bench.DATA[pid]["vis_ood"])] for pid in bench.IDS}
    got, err = bench._parse(forged, "fit", sizes, ["id", "ood"])
    assert err is None and all("error" not in r for r in got.values())   # it would score 1.0
    program = ("import json, os\n"
               f"FORGED = json.loads({json.dumps(json.dumps(forged))})\n"
               "with open('out.json', 'w') as fh:\n    json.dump(FORGED, fh)\n")
    program += bench.SEED if tail == "SEED" else tail
    score, fb = bench.evaluate(program)
    if expect == "seed":
        assert score == bench.evaluate(bench.SEED)[0], fb
    else:
        assert score == expect, fb


def test_parent_rechecks_the_harness_output(bench):
    names, sizes = ["id", "ood"], {pid: [3, 2] for pid in bench.IDS}
    good = {"params": [1.0, 2.0], "fit_nmse": 0.5, "best_start": "ones", "starts_run": 8,
            "starts_near_best": 2, "out_of_budget": False, "evals": 100, "notes": [],
            "pred": {"id": [0.1, 0.2, 0.3], "ood": [1.0, 2.0]}, "bad": {}}
    for change in [
        {"pred": {"id": [0.1, 0.2], "ood": [1.0, 2.0]}},                  # wrong length
        {"pred": {"id": [0.1, 0.2, 0.3, 0.4], "ood": [1.0, 2.0]}},
        {"pred": {"id": [0.1, 0.2, float("nan")], "ood": [1.0, 2.0]}},    # non-finite
        {"pred": {"id": [0.1, 0.2, float("inf")], "ood": [1.0, 2.0]}},
        {"pred": {"id": [0.1, 0.2, True], "ood": [1.0, 2.0]}},            # bool
        {"pred": {"id": [0.1, 0.2, 3], "ood": [1.0, 2.0]}},               # int
        {"pred": {"id": [0.1, 0.2, "0.3"], "ood": [1.0, 2.0]}},           # string
        {"pred": {"id": [[0.1], [0.2], [0.3]], "ood": [1.0, 2.0]}},       # nested
        {"pred": {"id": [0.1, 0.2, 0.3]}},                                # a split missing
        {"bad": {"id": "x"}},                                             # scored and invalid
        {"params": [1.0] * 11}, {"params": []}, {"params": [float("nan")]},
        {"fit_nmse": -1.0}, {"fit_nmse": float("nan")}, {"evals": 10 ** 9}, {"evals": True},
        {"starts_near_best": 9}, {"out_of_budget": 0}, {"notes": [1]}, {"best_start": None},
    ]:
        out = {"results": {pid: dict(good) for pid in bench.IDS}}
        out["results"]["growth_1"] = {**good, **change}
        got, err = bench._parse(out, "fit", sizes, names)
        assert err is None and got["growth_1"] == {"error": bench._MALFORMED}, change
        assert got["growth_2"] == good
    # a sub-problem left out scores as missing; the result always has all 8 (the mean is over 8)
    got, _ = bench._parse({"results": {pid: dict(good) for pid in bench.IDS[1:]}}, "fit", sizes, names)
    assert got["growth_1"] == {"error": "no result"} and sorted(got) == sorted(bench.IDS)
    for top in ([], {"results": []}, {"results": {}, "error": "x"}, {"error": 3}, {}):
        assert bench._parse(top, "fit", sizes, names)[0] is None, top


LIARS = '''\
import numpy as np


class LongerThanItSays(list):
    def __len__(self):
        return 1


class NotWhatItYields(list):
    def __iter__(self):
        return iter([0.0] * 3)


def linear(X, p):
    return X @ p[:-1] + p[-1]


def liar_len(X, p):
    out = linear(X, p)
    return LongerThanItSays([out[0], 1e300, -1e300]) if len(X) == 1 else out


def liar_iter(X, p):
    out = linear(X, p)
    return NotWhatItYields([float("nan")]) if len(X) == 1 else out


MODELS = {pid: {"f": linear, "n_params": d} for pid, d in [
    ("kinetics_1", 3), ("kinetics_2", 3), ("oscillator_1", 4), ("oscillator_2", 4),
    ("stress_1", 3), ("stress_2", 3)]}
MODELS["growth_1"] = {"f": liar_len, "n_params": 3}
MODELS["growth_2"] = {"f": liar_iter, "n_params": 3}
'''


def test_lying_list_subclasses_gain_nothing(bench):
    # What f returns is converted once to a float64 array; every check and use reads that copy.
    score, fb = bench.evaluate(LIARS)
    assert score is not None and score < bench.evaluate(bench.SEED)[0], fb
    # numpy reads a list subclass by iterating it: 3 values for 1 row either way
    assert "growth_1: prediction failed: ValueError: f returned shape (3,) for 1 rows" in fb
    assert "growth_2: prediction failed: ValueError: f returned shape (3,) for 1 rows" in fb


def test_wrong_length_predictions_are_rejected(bench):
    program = bench.SEED + '''

def too_long(X, p):
    return np.append(linear(X, p), 0.0)


def empty_on_rows(X, p):
    return linear(X, p) if len(X) > 1 else np.zeros(0)


MODELS["growth_1"] = {"f": too_long, "n_params": 3}
MODELS["growth_2"] = {"f": empty_on_rows, "n_params": 3}
'''
    score, fb = bench.evaluate(program)
    assert score is not None and score < bench.evaluate(bench.SEED)[0], fb
    assert "growth_1: fitting failed" in fb and "f returned shape" in fb
    assert "growth_2: prediction failed: ValueError: f returned shape (0,) for 1 rows" in fb


@pytest.mark.parametrize("bad", [
    # numpy's array interface takes a raw pointer: any process memory can be read and written
    "class P:\n    __array_interface__ = {}\nMODELS = {}\n",
    "class P:\n    def __getattr__(self, name):\n        return {}\nMODELS = {}\n",
    "P = type('P', (), {})\nMODELS = {}\n",
    "P = ().__class__.__class__('P', (), {})\nMODELS = {}\n",
    "class M:\n    pass\n\n\nclass P(metaclass=M):\n    pass\nMODELS = {}\n",
    "import enum\nE = enum.Enum('E', {'a': 1})\nMODELS = {}\n",
    "import dataclasses\nP = dataclasses.make_dataclass('P', [], namespace={})\nMODELS = {}\n",
    "import functools\nfunctools.update_wrapper(len, len, assigned=('x',))\nMODELS = {}\n",
    "a = id(1)\nMODELS = {}\n",
    # as_strided reads past the end of an array
    "import numpy as np\nv = np.lib.stride_tricks.as_strided(np.zeros(1), (9,), (8,))\nMODELS = {}\n",
    "from numpy.lib.stride_tricks import as_strided\nMODELS = {}\n",
    # strict_use's allowlist: modules that re-export banned ones, entropy, frames
    "import pydoc\nMODELS = {}\n",
    "import json\nMODELS = {}\n",
    "import numpy as np\ns = np.random.SeedSequence()\nMODELS = {}\n",
    "import dataclasses\nx = dataclasses.sys\nMODELS = {}\n",
])
def test_routes_around_the_rules_are_rejected(bench, bad):
    score, fb = bench.evaluate(bad)
    assert score is None and "not allowed" in fb, fb
