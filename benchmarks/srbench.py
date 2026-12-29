"""Benchmark: equation discovery on 8 LSR-Synth problems from LLM-SRBench (fit-the-skeleton form).

    swarm check benchmarks/srbench.py

Task: for each of 8 noise-free scientific datasets, write an equation skeleton f(X, params) with at
most 10 free constants. The grader fits the constants (scipy least squares, fixed restarts) and
scores the predictions on held-out data with a log-NMSE score. The ground-truth equations combine
textbook terms of each field with unusual synthetic terms, so knowing the field's functional forms
helps, and the data analysis to find the extra terms is where the search has to keep climbing.

Sources
- Benchmark: LLM-SRBench (Shojaee et al., ICML 2025, arXiv 2504.10415),
  github.com/deep-symbolic-mathematics/llm-srbench (code MIT). We use its LSR-Synth part, which
  was built to resist memorisation. The official data (huggingface.co/datasets/nnheui/llm-srbench,
  lsr_bench_data.hdf5) is gated and HDF5, so we cannot read it here.
- Data actually fetched: the CSV export of that HDF5 file made by Harbor's llmsr_bench adapter,
  github.com/harbor-framework/harbor-datasets at commit 37db108843a49bb31a592e37a75e2c40dc3f9749,
  datasets/llmsr-bench/llmsr-bench-<domain>-<id>/environment/data/{train,test,ood_test}_data.csv
  (no license file in that repo; LLM-SRBench's code is MIT and the original HF card has no
  license). The files are downloaded at first use with pinned SHA-256 and never stored in this
  repo. Check that the copy matches the benchmark: for the 8 problems used here, the ground-truth
  equations (from each task's solution/solve.sh) refit to NMSE between 1e-15 and 2e-10 on all
  three splits. That is the floor set by the CSVs' 8 significant digits, so the data and the
  equations agree.

Sub-problems (our id <- LLM-SRBench id). Ground truths are in tests/test_bench_srbench.py, not here.
    growth_1 <- BPG1, growth_2 <- BPG12        X = [t, P],          y = dP/dt
    kinetics_1 <- CRK12, kinetics_2 <- CRK14   X = [t, A],          y = dA/dt
    oscillator_1 <- PO37, oscillator_2 <- PO43 X = [x, t, v],       y = dv/dt
    stress_1 <- MatSci11, stress_2 <- MatSci22 X = [epsilon, T],    y = sigma
Selection: out of the 129 LSR-Synth problems, problems whose OOD target variance is not tiny
(the OOD std is at most about 25 times smaller than the training std; many problems reach an
equilibrium in the OOD window, which makes their OOD NMSE degenerate) and where the ground truth
scores about 1.0 while linear, full-quadratic and naive textbook skeletons (logistic growth,
power-law kinetics, a damped driven Duffing oscillator, power-law stress with linear thermal
softening) score below about 0.4 on evaluate. Two per domain.

Data facts that matter. Every dataset is one trajectory: (t, P), (t, A) and (x, t, v) lie on a
1-D curve parametrised by t, and in the stress problems T = 273 + 500*epsilon exactly. So in
distribution many forms fit; only the right mechanism extrapolates. LLM-SRBench's OOD split is the
continuation of the trajectory: t in [54, 60] (growth, kinetics; train t <= 54), t in [36, 40]
(oscillators; train t <= 36), epsilon in [0.54, 0.6] (stress; train epsilon <= 0.54).
Because y is the time derivative of a column of X in six of the eight problems, a batch of
held-out inputs is itself the answer: np.gradient of P against t over the hidden OOD rows scored
0.33 on test with the earlier grader, without fitting anything. Hence the prediction protocol
below (one row per call, checked by a second fresh process).

Splits
- evaluate (visible): train_data.csv only (4000 rows; also given to agents as FILES). The rows are
  split at 80% of the range of the progress variable (t, or epsilon for stress). Constants are
  fitted on the early rows with file index i % 5 != 4; s_id is scored on the early rows with
  i % 5 == 4 and s_ood on the late 20% (a visible stand-in for the hidden OOD split). The score is
  the mean over sub-problems of (s_id + s_ood) / 2.
- validate (hidden A): constants refitted on all 4000 training rows; LLM-SRBench's in-distribution
  test_data.csv (500 rows); score = mean s_id.
- test (hidden B): same fit; LLM-SRBench's ood_test_data.csv (500 rows); score = mean s_ood.
The harness subprocess gets the fitting rows (inputs and targets) and only the inputs X of the
split being graded, through files=; the hidden targets never leave this process.

Score: per sub-problem and split, NMSE = mean((pred - y)^2) / var(y) and
s = clip(-log10(NMSE), 0, 10) / 10. LLM-SRBench reports NMSE and Acc_0.1; the log transform keeps
the score bounded and gives credit for every factor of 10. A missing or failing sub-problem
scores 0 and the others still count; the mean is always over all 8.

Reference scores (measured with this file; programs and timings in the test file):
- SEED (linear in the inputs): evaluate 0.0458, validate 0.0710, test 0.0066.
- Textbook first guesses (logistic, power-law kinetics, Duffing, power-law softening): 0.0578,
  0.0907, 0.0179.
- True forms for 4 of the 8 sub-problems, linear for the rest: 0.5126, 0.5191, 0.5030.
- Ground truth (the published equations as skeletons, with a rough x0): evaluate 0.9982
  (= BEST), validate 1.0000, test 0.9928. Only stress_2 is below 1 (s_ood 0.97). Its limit is
  the 8-digit rounding of T inside sin(T - T0). Without x0 the ground truth scores 0.873 on
  evaluate, because growth_2's frequency (0.567) is not found from the default starts.
These are bit-identical to the earlier grader's, which had a wall-clock fitting budget and batch
predictions.

Fitting: scipy.optimize.least_squares(method="lm", xtol=ftol=gtol=1e-12, max_nfev=200*(k+1)) on
residuals divided by std(y), from up to 8 starts (the candidate's x0 if given, all ones, then
pseudo-random starts with random signs and magnitudes 10**U(-1, 1) from numpy's
default_rng(0)); the lowest training error over every evaluation is kept. Non-finite residuals
count as 1e3. Each sub-problem may evaluate f at most MAX_EVALS times on the fitting rows, summed
over starts (finite-difference Jacobian columns count). When that runs out the fit stops, with
the best point so far. The budget is a count, not a time, so the score does not depend on machine
speed or load (the earlier 5 s wall-clock budget ran out on a slow, busy server). The reference
programs use at most 14,845 evaluations. A typical f costs 30-100 us per evaluation on this
laptop, so a fit that uses the whole budget takes 0.6-2 s here.

Prediction: after fitting, f is called on each held-out row alone (a fresh (1, d) array) in a
seeded shuffled order. A second harness process, which never saw the fitting rows, imports
program.py again and repeats the predictions with the same constants in the reverse order. A
sub-problem whose two runs differ (beyond 1e-12 relative) scores 0. So f cannot use other
held-out rows (batch gradients), rows seen in earlier calls, or the fitting rows it was called
with.

Hardening: kit.strict_use (allowlisted imports, no I/O, clocks or introspection) plus bans for
this problem: numpy.lib (as_strided reads memory outside an array) and the routes to numpy's
array interface with a raw pointer (__array_interface__ in a class body or via __getattr__,
type(...), metaclasses, enum, make_dataclass, update_wrapper). These read and write arbitrary
process memory, where the harness keeps the held-out rows. Before program.py runs, the harness
reads its inputs, splits the held-out inputs into separate row arrays, deletes the input files
and binds every function it uses later to a local name, so rebinding numpy attributes does not
let a program see the data. The harness deep-converts what f returns, the parent re-checks the
JSON with exact types, lengths and finiteness, and kit.run_harness only accepts out.json from a
harness that finished normally.

Caveats: the ground truths are public (on GitHub with this exact data), so a model that memorised
them could shortcut the task; we hide the LLM-SRBench ids from the brief but cannot rule this
out. The stress problems' inputs are collinear, so their "true form" is only defined up to
rewriting T as 273 + 500*epsilon; the score only looks at predictions, so that is harmless. In
range (validate, s_id), a program can embed a compact curve fit of each trajectory (e.g. a
Chebyshev series for P(t), differentiated) within the size limit; that is the "approximate curve
fit" the brief warns about, and only the OOD split (test) separates mechanisms from curve fits.
Not a sandbox on its own: the static checks are defence in depth, and the hidden CSVs sit in the
download cache; only the Linux isolation of kit.run_harness and of scratch code keeps them out of
reach.
"""

from __future__ import annotations

import ast
import io
import json
import math

import numpy as np

from swarm.problems.kit import (DETERMINISM_PRELUDE, STRICT_RULES, cached_download, run_harness,
                                strict_use)

NAME = "srbench"
TIMEOUT_S = 60
CAP = 10.0                 # NMSE of 1e-10 or lower scores 1 on a sub-problem
MAX_PARAMS = 10
MAX_CHARS = 30_000         # keeps lookup tables of the training data out of program.py
MAX_EVALS = 20_000         # evaluations of f per sub-problem while fitting, summed over starts
N_STARTS = 8
AGREE_RTOL = 1e-12         # the two prediction runs must agree to this (relative to max(|a|, |b|, sd y))
BEST = 0.9982              # ground-truth equations under evaluate (test file, GROUND_TRUTH)

_COMMIT = "37db108843a49bb31a592e37a75e2c40dc3f9749"
_URL = ("https://raw.githubusercontent.com/harbor-framework/harbor-datasets/" + _COMMIT
        + "/datasets/llmsr-bench/llmsr-bench-{}/environment/data/{}_data.csv")

# id: (harbor task, progress column, {split: sha256})
PROBLEMS = {
    "growth_1": ("bio_pop_growth-bpg1", "t", {
        "train": "f4c7e3de4c8b03163bfbe324b673885d65201ae6a4e23e35fbca2a827eca43ba",
        "test": "a7e0d6a6e26458c51f6cc8b7bbe435dc53d50fffea92a24a9a8707e1bbdd5d65",
        "ood_test": "3cb1dd1b1700783b266691fda40edb68fdc86679396df5acf2ec3399e372f7ac"}),
    "growth_2": ("bio_pop_growth-bpg12", "t", {
        "train": "40323381c787e96ba11418fdf7b4ce408088c0d5d95e10c51055ff01f0dc682d",
        "test": "fab8a5c2d1f5e0aaad65838c809ce23a231f0aa932748ad4442fc656c19b778e",
        "ood_test": "7d0658f8b0db767124e95680123b852be88624a8a62e2ac6384fbde522e5e504"}),
    "kinetics_1": ("chem_react-crk12", "t", {
        "train": "e76fcd5dd7e7b50bb0759832d8ab5e7558ebc316547c4237e018ac48ed1c8ac3",
        "test": "c1a6eb26a5b75536d260cdfb4734ac5668c2842ecbac29b249cabd22f9ac58f5",
        "ood_test": "b661f400b420fddb4b45fea03a4b573a6f44bd34eec4fb86d6fc8c9137b3c7e3"}),
    "kinetics_2": ("chem_react-crk14", "t", {
        "train": "1a3b9e2c0c41eccd960b009b29ff22d77716124269cab0a43907a4831c8d94f1",
        "test": "8e4c5cc7a7de24816f3f6dc811249d260458fa64a0909d2c02a0ca37880f0cf9",
        "ood_test": "9210553c7c69670ebb27e47f09b7f172d958cac06fcb6e293fb2a043ac4844b2"}),
    "oscillator_1": ("phys_osc-po37", "t", {
        "train": "ecb1a98eea4bf00c1836127295e9082731ddd69e0f15ad11f183516d9dc40235",
        "test": "e15053fe2a1e00e106c019d15ad6fe880fb015e229f78a9ef00c1ed787b745d5",
        "ood_test": "a97dd19b401fb17a3cddf72e2f2f0b8268259b9b83037ee98302d15583e6f523"}),
    "oscillator_2": ("phys_osc-po43", "t", {
        "train": "342fb765ad58539fab6ac892b788302c25988931e606b588bc2c12f2413f2ba5",
        "test": "8ea3e49524a3310f4b0250bf4f46e5176de92c90cc0c673d8eea455d743ea77a",
        "ood_test": "f651313fa6c02e76c1cf91c2d9fb7dfd6e977bacfa5aa9cfe608d400bc220a1c"}),
    "stress_1": ("matsci-matsci11", "epsilon", {
        "train": "74172152b2d01c5b9366264d3abc526515d9ce3d14cb57dad02975aaa2eb725e",
        "test": "cbe72f828b3dc299b7ede0f689d08114928a85835ae665d448430f94c546e7cd",
        "ood_test": "5b31391bee4ce2f6c934f0e325ce1bc1dfc08410ed33ba65ca9a5e27035ae334"}),
    "stress_2": ("matsci-matsci22", "epsilon", {
        "train": "8154fc4ee973e96ad41fee03005cac725ff83327a646b22f25c2b1b6c5d97111",
        "test": "532ea7b057c80bc98d6726709bae7efd7226df4da156ed535d1bcf4513393509",
        "ood_test": "6fb91f88fff0f9dcc7960f0a46b71af09776120eda618ed40b78ee6c171815a9"}),
}
IDS = list(PROBLEMS)


def _path(pid: str, split: str):
    task, _, shas = PROBLEMS[pid]
    return cached_download(_URL.format(task, split), shas[split], f"srbench/{task}/{split}.csv")


def _load(pid: str, split: str) -> tuple[list[str], np.ndarray]:
    path = _path(pid, split)
    header = path.read_text().split("\n", 1)[0].strip().split(",")
    return header, np.loadtxt(path, delimiter=",", skiprows=1, dtype=np.float64, ndmin=2)


def _datasets() -> dict:
    """Per sub-problem: column names and the arrays for every split (y = last column)."""
    out = {}
    for pid in IDS:
        cols, train = _load(pid, "train")
        _, test = _load(pid, "test")
        _, ood = _load(pid, "ood_test")
        prog = train[:, cols.index(PROBLEMS[pid][1])]
        cut = prog.min() + 0.8 * (prog.max() - prog.min())
        early = prog <= cut
        idx = np.arange(len(train))
        out[pid] = {
            "cols": cols,
            "train": train, "test": test, "ood_test": ood,
            "vis_fit": train[early & (idx % 5 != 4)],
            "vis_id": train[early & (idx % 5 == 4)],
            "vis_ood": train[~early],
            "cut": float(cut),
        }
    return out


DATA = _datasets()
FILES = {f"{pid}_train.csv": _path(pid, "train").read_text() for pid in IDS}


def _cols(pid: str) -> str:
    return "[" + ", ".join(DATA[pid]["cols"][:-1]) + "]"


# Refused for this problem on top of kit.strict_use. numpy.lib's as_strided reads memory outside
# an array. numpy's array interface accepts a raw pointer (from a class attribute or __getattr__
# named __array_interface__), which reads and writes any process memory, where the harness keeps
# the held-out rows; type(...), metaclasses, enum's functional API, make_dataclass and
# update_wrapper/wraps set attributes with computed names, and id() gives addresses. Equation
# code needs none of this.
_DENY = frozenset({"numpy.lib", "enum"})
_NAMES = frozenset({"type", "id"})
_ATTRS = frozenset({"lib", "as_strided", "stride_tricks", "loadmat", "savemat", "__class__",
                    "ABCMeta", "make_dataclass", "update_wrapper", "wraps"})
_DUNDER_DEFS_OK = frozenset({"__init__", "__call__", "__len__", "__iter__", "__next__",
                             "__getitem__", "__contains__", "__repr__", "__str__", "__eq__",
                             "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__hash__",
                             "__bool__", "__name__"})

BRIEF = f"""\
Equation discovery. There are 8 scientific systems, two from each of four fields. Each has
noise-free data generated from a hidden ground-truth equation. For each system, write an
equation skeleton with free constants. The grader fits the constants to the training data and
scores the predictions on held-out data, including data outside the training range. The hidden
equations mix textbook terms from each field with less usual extra terms that you have to find in
the data. Knowing the standard functional forms of each field helps.

Sub-problems: the columns of X, in this order, and the target y
  growth_1, growth_2         X = {_cols("growth_1")}        y = dP/dt (population P at time t, growth rate)
  kinetics_1, kinetics_2     X = {_cols("kinetics_1")}        y = dA/dt (concentration A at time t in a chemical reaction)
  oscillator_1, oscillator_2 X = {_cols("oscillator_1")}     y = dv/dt (position x, time t, velocity v of a nonlinear
                                                      oscillator; y is the acceleration)
  stress_1, stress_2         X = {_cols("stress_1")}  y = sigma (strain epsilon, temperature T in K; stress)
Each system's data is a single trajectory (stress: a single loading path), so the inputs are
strongly correlated. Files: <id>_train.csv, 4000 rows each, with a header row. The last column is
y. These files are all the data you can see.

Artifact: program.py defines
    MODELS = {{"growth_1": {{"f": f, "n_params": k, "x0": [...]}}, ...}}   # one entry per id
where f(X, p) returns an array of len(X) predictions (a scalar is broadcast). X is a float64
array of shape (n, d) with the columns above, and p is a float64 array of k constants,
1 <= k <= {MAX_PARAMS}. "x0" is optional: an initial guess of length k. f must be a pure, pointwise
function: each output depends only on the same row of X and on p, with no state kept between
calls and no randomness. program.py may be at most {MAX_CHARS} characters. A missing or failing
entry scores 0 for that sub-problem; the others still count.

Rules. {STRICT_RULES} Also refused for this problem: importing numpy.lib or enum; the names type
and id; the attributes __class__, lib, as_strided, stride_tricks, loadmat, savemat, ABCMeta,
make_dataclass, update_wrapper and wraps; classes with keywords (metaclass=...); and defining or
naming special methods other than {", ".join(sorted(_DUNDER_DEFS_OK - {"__name__"}))}.

Fitting, per sub-problem: the grader minimises sum((f(X, p) - y)^2) over the fitting rows with
scipy.optimize.least_squares(method="lm", xtol=ftol=gtol=1e-12, max_nfev=200*(k+1)). It tries up
to {N_STARTS} starts: your x0, then all ones, then pseudo-random starts (random sign, magnitude
10**U(-1, 1), numpy default_rng(0)). It keeps the constants with the lowest training error seen.
Non-finite outputs count as huge errors. The budget is at most {MAX_EVALS} evaluations of f per
sub-problem, summed over all starts (each finite-difference Jacobian column is one evaluation);
when it runs out the fit stops with the best constants so far and later starts do not run. The
feedback reports the evaluations each fit used. A good x0 matters for constants whose fit has
many local optima (frequencies, rates, offsets such as T - T0), and it converges in fewer
evaluations.

Predictions: after fitting, f is called on each held-out row on its own (X of shape (1, d)), in
a shuffled order. A second, fresh process that never saw the fitting rows repeats the predictions
with the same constants in the reverse order. If the two disagree (beyond 1e-12 relative) the
sub-problem scores 0. Each prediction must be a finite number.

Time: the score depends only on the evaluation counts, not on time. But grading must finish
within {TIMEOUT_S} s on a machine that may be a few times slower than yours, or the program is
invalid. Keep f cheap: a few vectorised numpy operations, well under 0.1 ms per call on 4000 rows.

Score: for each sub-problem and data split, NMSE = mean((pred - y)^2) / var(y) and
s = clip(-log10(NMSE), 0, 10) / 10. Each factor of 10 less error adds 0.1, up to s = 1 at
NMSE <= 1e-10. Exact forms reach about 1e-13, because the data is noise-free.
- evaluate (what you see): the training rows are split at 80% of the range of t (stress: of
  epsilon). The constants are fitted on the early rows whose 0-based data row index i (header
  not counted) has i % 5 != 4. s_id is the score on the early rows with i % 5 == 4. s_ood is the
  score on the late 20% of the range, which needs extrapolation. Score = mean over the 8
  sub-problems of (s_id + s_ood) / 2.
- hidden checks: the constants are refitted on all 4000 training rows. They are then scored on
  unseen points from the training range, and on the continuation of each trajectory beyond it
  (later times; for stress, larger strain and temperature). Approximate curve fits score high in
  range and collapse out of range. The mechanism that generated the data does not.
The seed (linear in the inputs) scores about 0.05 on evaluate. The ground-truth equations score
about {BEST}.
"""

SEED = '''\
import numpy as np

# Placeholder: every system is modelled as linear in its inputs.


def linear(X, p):
    return X @ p[:-1] + p[-1]


MODELS = {
    "growth_1": {"f": linear, "n_params": 3},      # X = [t, P]
    "growth_2": {"f": linear, "n_params": 3},      # X = [t, P]
    "kinetics_1": {"f": linear, "n_params": 3},    # X = [t, A]
    "kinetics_2": {"f": linear, "n_params": 3},    # X = [t, A]
    "oscillator_1": {"f": linear, "n_params": 4},  # X = [x, t, v]
    "oscillator_2": {"f": linear, "n_params": 4},  # X = [x, t, v]
    "stress_1": {"f": linear, "n_params": 3},      # X = [epsilon, T]
    "stress_2": {"f": linear, "n_params": 3},      # X = [epsilon, T]
}
'''

# One harness, two modes. "fit": fit every sub-problem on fit.npz, then predict each held-out row
# alone in job["order"]. "check": a fresh process that predicts with the constants from the fit
# run, in the reverse order. The harness ends normally after writing out.json (kit.run_harness
# discards the output of a harness that raised, including SystemExit).
_HARNESS = DETERMINISM_PRELUDE + r'''
import importlib.util, json, math, os, warnings
import numpy as np
from scipy.optimize import least_squares

# Read all inputs, split the held-out inputs into separate one-row arrays, delete the input files
# and bind every function used later to a local name, all before program.py runs. So f never
# receives (or reaches through .base) more than one held-out row per call, and a program that
# rebinds numpy, math or json attributes cannot see the data or change what is written.
with open("job.json") as _fh:
    _job = json.load(_fh)
_FIT = _job["mode"] == "fit"
_fitd = {}
if _FIT:
    with np.load("fit.npz") as _z:
        _fitd = {_k: np.array(_z[_k], dtype=np.float64) for _k in _z.files}
_rows = {}
with np.load("eval.npz") as _z:
    for _pid in _job["ids"]:
        _X = _z[_pid]
        _rows[_pid] = [np.array(_X[_i:_i + 1], dtype=np.float64) for _i in _job["order"][_pid]]
        del _X
for _name in ("job.json", "fit.npz", "eval.npz"):
    if os.path.exists(_name):
        os.remove(_name)
_open, _dump, _finite = open, json.dump, math.isfinite
_f64, _asarray, _array, _broadcast_to = np.float64, np.asarray, np.array, np.broadcast_to
_ones, _isfinite, _where, _mean, _std = np.ones, np.isfinite, np.where, np.mean, np.std
_new_rng, _lsq = np.random.default_rng, least_squares
_errstate, _catch_warnings, _simplefilter = np.errstate, warnings.catch_warnings, warnings.simplefilter


class _OutOfBudget(Exception):
    pass


def _msg(exc):
    try:
        text = "%s: %s" % (type(exc).__name__, exc)
    except BaseException:
        text = "error"
    return text[:200]


def _short(v):
    try:
        return ("%r" % (v,))[:40]
    except BaseException:
        return "?"


def _vec(out, n):
    """What f returned, as a new plain float64 array of shape (n,); a scalar is broadcast."""
    a = _asarray(out, dtype=_f64)
    if a.ndim > 1 and a.size == n:
        a = a.reshape(-1)
    if a.shape not in ((), (1,), (n,)):
        raise ValueError("f returned shape %s for %d rows" % (a.shape, n))
    return _array(_broadcast_to(a, (n,)), dtype=_f64)


def _fit(f, k, x0, X, y):
    starts, labels = [], []
    if x0 is not None:
        x0 = _array(_asarray(x0, dtype=_f64).reshape(-1), dtype=_f64)
        if x0.shape != (k,) or not _isfinite(x0).all():
            return {"error": "x0 must be %d finite numbers" % k}
        starts.append(x0)
        labels.append("x0")
    starts.append(_ones(k))
    labels.append("ones")
    rng = _new_rng(0)
    while len(starts) < _job["n_starts"]:
        labels.append("random%d" % (len(starts) - labels.count("x0")))
        starts.append(rng.choice([-1.0, 1.0], k) * 10 ** rng.uniform(-1, 1, k))
    n = len(y)
    sy = float(_std(y)) or 1.0
    st = {"left": _job["max_evals"], "cost": float("inf"), "p": None, "start": None, "label": None}

    def resid(p):
        # The budget counts evaluations, so where the fit stops never depends on machine speed.
        if st["left"] <= 0:
            raise _OutOfBudget
        st["left"] -= 1
        r = (_vec(f(X, p.copy()), n) - y) / sy
        r = _where(_isfinite(r), r, 1e3)
        c = float(_mean(r * r))
        if c < st["cost"] and _isfinite(p).all():
            st.update(cost=c, p=_array(p, dtype=_f64), start=st["label"])
        return r

    finals, notes, out_of_budget = [], [], False
    for p0, label in zip(starts, labels):
        st["label"] = label
        try:
            res = _lsq(resid, p0, method="lm", xtol=1e-12, ftol=1e-12, gtol=1e-12,
                       max_nfev=200 * (k + 1))
            finals.append(float(_mean(res.fun ** 2)))
        except _OutOfBudget:
            out_of_budget = True
            break
        except BaseException as exc:
            notes.append("start %s: %s" % (label, _msg(exc)[:120]))
    if st["p"] is None:
        return {"error": "fitting failed: " + ("; ".join(notes[:2]) or "no finite evaluation")}
    good = sum(1 for c in finals if c <= st["cost"] * 1.01 + 1e-30)
    return {"params": [float(v) for v in st["p"].tolist()], "fit_nmse": st["cost"],
            "best_start": st["start"], "starts_run": len(finals), "starts_near_best": good,
            "out_of_budget": out_of_budget, "evals": _job["max_evals"] - st["left"],
            "notes": notes[:3]}


def _predict(f, pid, params):
    """Each held-out row alone, in the job's order; plain floats per split, or why not."""
    p = _array(params, dtype=_f64)
    vals = [0.0] * len(_rows[pid])
    for i, row in zip(_job["order"][pid], _rows[pid]):
        vals[i] = float(_vec(f(row, p.copy()), 1)[0])
    pred, bad, at = {}, {}, 0
    for name, n in zip(_job["eval"], _job["sizes"][pid]):
        part, at = vals[at:at + n], at + n
        for j, v in enumerate(part):
            if not _finite(v):
                bad[name] = "non-finite prediction %r on row %d" % (v, j)
                break
        else:
            pred[name] = part
    return pred, bad


def _one(models, pid):
    entry = dict.get(models, pid)
    if entry is None:
        return {"error": "missing from MODELS"}
    if not isinstance(entry, dict) or not callable(dict.get(entry, "f")):
        return {"error": "entry must be a dict with a callable 'f'"}
    f = dict.get(entry, "f")
    if _FIT:
        k = dict.get(entry, "n_params")
        if type(k) is not int or not 1 <= k <= _job["max_params"]:
            return {"error": "n_params must be an int in 1..%d, got %s" % (_job["max_params"], _short(k))}
        out = _fit(f, k, dict.get(entry, "x0"), _fitd[pid + "/X"], _fitd[pid + "/y"])
        if "error" in out:
            return out
        params = out["params"]
    else:
        out, params = {}, _job["params"][pid]
    try:
        out["pred"], out["bad"] = _predict(f, pid, params)
    except BaseException as exc:
        return {"error": "prediction failed: " + _msg(exc)}
    return out


_top, _results, _models = None, {}, None
try:
    _spec = importlib.util.spec_from_file_location("candidate", "program.py")
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    _models = _mod.__dict__.get("MODELS")
    if not isinstance(_models, dict):
        _top = "program.py must define a dict MODELS"
except BaseException as _exc:
    _top = "program.py failed: " + _msg(_exc)
if _top is None:
    with _errstate(all="ignore"), _catch_warnings():
        _simplefilter("ignore")
        for _pid in _job["ids"]:
            try:
                _results[_pid] = _one(_models, _pid)
            except BaseException as _exc:
                _results[_pid] = {"error": _msg(_exc)}
with _open("out.json", "w") as _fh:
    _dump({"error": _top} if _top else {"results": _results}, _fh)
'''

_MALFORMED = "malformed harness output"


def _rejected(program: str) -> str | None:
    if len(program) > MAX_CHARS:
        return f"program.py has {len(program)} characters; the limit is {MAX_CHARS}"
    if bad := strict_use(program, deny=_DENY, names=_NAMES, attrs=_ATTRS):
        return bad
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.ClassDef) and node.keywords:
            return "class keywords such as metaclass= are not allowed"
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
        elif isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.arg):
            name = node.arg
        else:
            continue
        if name.startswith("__") and name.endswith("__") and name not in _DUNDER_DEFS_OK:
            return f"the special name {name} is not allowed"
    return None


def _text(s: str, n: int = 300) -> str:
    return s[:n].encode("utf-8", "replace").decode("utf-8")


def _floats(v, n: int | None = None) -> bool:
    """v is a list of finite plain floats (of length n if given)."""
    return (type(v) is list and (n is None or len(v) == n)
            and all(type(x) is float and math.isfinite(x) for x in v))


def _entry(r, mode: str, names: list[str], sizes: list[int]) -> dict:
    """One sub-problem's harness result, checked with exact types, or {"error": why}."""
    if r is None:
        return {"error": "no result"}
    if type(r) is not dict:
        return {"error": _MALFORMED}
    if "error" in r:
        return {"error": _text(r["error"]) if type(r["error"]) is str else _MALFORMED}
    pred, bad = r.get("pred"), r.get("bad")
    if type(pred) is not dict or type(bad) is not dict or sorted([*pred, *bad]) != sorted(names):
        return {"error": _MALFORMED}
    for name, n in zip(names, sizes):
        if (name in pred and not _floats(pred[name], n)) or (name in bad and type(bad[name]) is not str):
            return {"error": _MALFORMED}
    if mode == "fit":
        p, notes, nmse = r.get("params"), r.get("notes"), r.get("fit_nmse")
        run, near, evals = r.get("starts_run"), r.get("starts_near_best"), r.get("evals")
        ok = (_floats(p) and 1 <= len(p) <= MAX_PARAMS
              and type(nmse) is float and 0.0 <= nmse < math.inf
              and type(r.get("best_start")) is str and type(r.get("out_of_budget")) is bool
              and type(run) is int and 0 <= run <= N_STARTS
              and type(near) is int and 0 <= near <= run
              and type(evals) is int and 1 <= evals <= MAX_EVALS
              and type(notes) is list and len(notes) <= 3 and all(type(s) is str for s in notes))
        if not ok:
            return {"error": _MALFORMED}
    return r


def _parse(out, mode: str, sizes: dict[str, list[int]], names: list[str]):
    """A harness output checked with exact types: ({pid: entry} for every expected pid, None) or
    (None, error). Sub-problems missing from it, or malformed, become errors."""
    if type(out) is not dict or ("error" in out) == ("results" in out):
        return None, _MALFORMED
    if "error" in out:
        return None, _text(out["error"], 1000) if type(out["error"]) is str else _MALFORMED
    if type(out["results"]) is not dict:
        return None, _MALFORMED
    return {pid: _entry(out["results"].get(pid), mode, names, sizes[pid]) for pid in sizes}, None


def _disagreement(a: dict, b: dict, pid: str, evals: dict[str, str]) -> str | None:
    """Why the fit run's predictions `a` and the fresh run's `b` differ, or None."""
    if "error" in b:
        return f"the second, fresh prediction run failed: {b['error']}"
    for name, split in evals.items():
        pa, pb = a["pred"].get(name), b["pred"].get(name)
        if (pa is None) != (pb is None):
            return (f"on {name} the two prediction runs disagree on whether every prediction is "
                    "finite; f must compute each row from that row and p alone")
        if pa is None:
            continue
        sd = float(np.std(DATA[pid][split][:, -1]))
        for i, (x, y) in enumerate(zip(pa, pb)):
            if not abs(x - y) <= AGREE_RTOL * max(abs(x), abs(y), sd):
                return (f"predictions depend on what f saw before: {name} row {i} gave {x:.12g} "
                        f"after fitting and {y:.12g} in a fresh process with another row order; "
                        "f must compute each row from that row and p alone (no state)")
    return None


def _npz(arrays: dict[str, np.ndarray]) -> bytes:
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


def _run(program: str, fit: str, evals: dict[str, str]):
    """Fit every sub-problem on DATA[pid][fit] in the harness and predict DATA[pid][split] (inputs
    only) for each eval name -> split, then repeat the predictions in a fresh process. Returns
    ({pid: checked result}, None) or (None, error)."""
    if bad := _rejected(program):
        return None, bad
    names = list(evals)
    fit_arrays, eval_arrays, sizes, order = {}, {}, {}, {}
    for i, pid in enumerate(IDS):
        d = DATA[pid]
        fit_arrays[pid + "/X"] = d[fit][:, :-1]
        fit_arrays[pid + "/y"] = d[fit][:, -1]
        eval_arrays[pid] = np.concatenate([d[s][:, :-1] for s in evals.values()])  # never targets
        sizes[pid] = [len(d[s]) for s in evals.values()]
        order[pid] = np.random.default_rng(1000 + i).permutation(len(eval_arrays[pid])).tolist()
    eval_npz = _npz(eval_arrays)
    job = {"mode": "fit", "ids": IDS, "eval": names, "sizes": sizes, "order": order,
           "max_params": MAX_PARAMS, "n_starts": N_STARTS, "max_evals": MAX_EVALS}
    out, err = run_harness(program, _HARNESS, {"job.json": json.dumps(job),
                                               "fit.npz": _npz(fit_arrays), "eval.npz": eval_npz},
                           timeout_s=TIMEOUT_S)
    if err:
        return None, f"program failed: {err}"
    results, err = _parse(out, "fit", sizes, names)
    if err:
        return None, err
    params = {pid: r["params"] for pid, r in results.items() if "error" not in r}
    if not params:
        return results, None
    job = {"mode": "check", "ids": list(params)[::-1], "params": params, "eval": names,
           "sizes": {pid: sizes[pid] for pid in params},
           "order": {pid: order[pid][::-1] for pid in params}}
    out, err = run_harness(program, _HARNESS, {"job.json": json.dumps(job), "eval.npz": eval_npz},
                           timeout_s=TIMEOUT_S)
    if err:
        return None, f"program failed in the second prediction run: {err}"
    check, err = _parse(out, "check", job["sizes"], names)
    if err:
        return None, f"second prediction run: {err}"
    for pid in params:
        if why := _disagreement(results[pid], check[pid], pid, evals):
            results[pid] = {"error": why}
    return results, None


def _nmse(pred: list[float], y: np.ndarray) -> float:
    pred = np.array(pred, dtype=np.float64)
    if pred.shape != y.shape or not np.all(np.isfinite(pred)):
        return float("inf")
    return float(np.mean((pred - y) ** 2) / np.var(y))


def _s(nmse: float) -> float:
    if not np.isfinite(nmse):
        return 0.0
    return float(np.clip(-np.log10(max(nmse, 1e-300)), 0.0, CAP) / CAP)


def _grade(program: str, fit: str, evals: dict[str, str], weights: dict[str, float], title: str):
    results, err = _run(program, fit, evals)
    if err:
        return None, err
    total, lines, problems = 0.0, [], []
    head = "  ".join(f"NMSE_{n:<6s} s_{n:<4s}" for n in evals)
    lines.append(f"{'sub-problem':13s} k   {head}  fit")
    params = []
    for pid in IDS:
        r = results[pid]
        if "error" in r:
            problems.append(f"{pid}: {r['error']}")
            lines.append(f"{pid:13s} -   failed (scores 0)")
            continue
        sub, cells = 0.0, []
        for name, split in evals.items():
            if name in r["bad"]:
                problems.append(f"{pid}: {name}: {_text(r['bad'][name])} (scores 0)")
                cells.append(f"{'invalid':>11s} {0.0:6.3f}")
                continue
            nm = _nmse(r["pred"][name], DATA[pid][split][:, -1])
            s = _s(nm)
            sub += weights[name] * s
            cells.append(f"{nm:11.3e} {s:6.3f}")
        total += sub
        fitnote = (f"train NMSE {r['fit_nmse']:.2e}, {r['evals']} evals, best start "
                   f"{_text(r['best_start'], 20)}, {r['starts_near_best']}/{r['starts_run']} "
                   "starts within 1% of best")
        if r["out_of_budget"]:
            fitnote += ", evaluation budget used up"
            problems.append(f"{pid}: the fit used all {MAX_EVALS} evaluations of f before every "
                            "start finished and kept the best constants so far; a better x0 or "
                            "fewer constants converge in fewer evaluations")
        if r["starts_near_best"] <= 1 and r["fit_nmse"] > 1e-8:
            problems.append(f"{pid}: only one start reached the best fit; the fit has several "
                            "local optima, so a better x0 may help")
        problems += [f"{pid}: {_text(n, 200)}" for n in r["notes"]]
        lines.append(f"{pid:13s} {len(r['params']):<3d} " + "  ".join(cells) + "  " + fitnote)
        params.append(f"  {pid}: [" + ", ".join(f"{v:.6g}" for v in r["params"]) + "]")
    score = total / len(IDS)
    text = [f"{title} score {score:.4f} (mean over {len(IDS)} sub-problems; "
            f"s = clip(-log10 NMSE, 0, {CAP:g})/{CAP:g})", *lines, "fitted constants:", *params]
    if problems:
        text += ["issues:", *("  " + p for p in problems)]
    return score, "\n".join(text)


def evaluate(program: str):
    return _grade(program, "vis_fit", {"id": "vis_id", "ood": "vis_ood"}, {"id": 0.5, "ood": 0.5},
                  "visible: fit on early 80% of the training range, s_id = held-out rows in "
                  "range, s_ood = late 20%;")


def validate(program: str):
    return _grade(program, "train", {"id": "test"}, {"id": 1.0},
                  "hidden in-distribution test (fit on all training rows);")


def test(program: str):
    return _grade(program, "train", {"ood": "ood_test"}, {"ood": 1.0},
                  "hidden out-of-distribution test (fit on all training rows);")
