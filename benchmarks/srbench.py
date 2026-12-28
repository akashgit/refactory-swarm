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

Splits
- evaluate (visible): train_data.csv only (4000 rows; also given to agents as FILES). The rows are
  split at 80% of the range of the progress variable (t, or epsilon for stress). Constants are
  fitted on the early rows with file index i % 5 != 4; s_id is scored on the early rows with
  i % 5 == 4 and s_ood on the late 20% (a visible stand-in for the hidden OOD split). The score is
  the mean over sub-problems of (s_id + s_ood) / 2.
- validate (hidden A): constants refitted on all 4000 training rows; LLM-SRBench's in-distribution
  test_data.csv (500 rows); score = mean s_id.
- test (hidden B): same fit; LLM-SRBench's ood_test_data.csv (500 rows); score = mean s_ood.
The harness subprocess gets the fitting rows and only the inputs X of the split being graded; the
hidden targets never leave this process.

Score: per sub-problem and split, NMSE = mean((pred - y)^2) / var(y) and
s = clip(-log10(NMSE), 0, 10) / 10. LLM-SRBench reports NMSE and Acc_0.1; the log transform keeps
the score bounded and gives credit for every factor of 10. A missing or failing sub-problem
scores 0 and the others still count.

Reference scores (measured with this file; programs and timings in the test file):
- SEED (linear in the inputs): evaluate 0.0458, validate 0.0710, test 0.0066.
- Textbook first guesses (logistic, power-law kinetics, Duffing, power-law softening): 0.0578,
  0.0907, 0.0179.
- True forms for 4 of the 8 sub-problems, linear for the rest: 0.5126, 0.5191, 0.5030.
- Ground truth (the published equations as skeletons, with a rough x0): evaluate 0.9982
  (= BEST), validate 1.0000, test 0.9928. Only stress_2 is below 1 (s_ood 0.97). Its limit is
  the 8-digit rounding of T inside sin(T - T0). Without x0 the ground truth scores 0.873 on
  evaluate, because growth_2's frequency (0.567) is not found from the default starts.

Fitting: scipy.optimize.least_squares(method="lm", xtol=ftol=gtol=1e-12) on residuals divided by
std(y), from up to 8 starts (the candidate's x0 if given, all ones, then pseudo-random starts with
random signs and magnitudes 10**U(-1, 1) from numpy's default_rng(0)); the lowest training error
is kept. Non-finite residuals count as 1e3. Each sub-problem has a 5 s wall-clock budget; the best
point seen so far is used if it runs out. Everything is deterministic, so re-scoring is exact
unless a budget runs out (then it depends on machine speed).

Caveats: the ground truths are public (on GitHub with this exact data), so a model that memorised
them could shortcut the task; we hide the LLM-SRBench ids from the brief but cannot rule this
out. The stress problems' inputs are collinear, so their "true form" is only defined up to
rewriting T as 273 + 500*epsilon; the score only looks at predictions, so that is harmless.
Not a sandbox: banned_use stops casual file access, not a determined adversary.
"""

from __future__ import annotations

import ast
import io
import json

import numpy as np

from swarm.problems.kit import IO_MODULES, IO_NAMES, banned_use, cached_download, run_harness

NAME = "srbench"
TIMEOUT_S = 60
CAP = 10.0                 # NMSE of 1e-10 or lower scores 1 on a sub-problem
MAX_PARAMS = 10
MAX_CHARS = 30_000         # keeps lookup tables of the training data out of program.py
FIT_BUDGET_S = 5.0         # wall-clock fitting budget per sub-problem, inside the harness
N_STARTS = 8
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
where f(X, p) returns an array of len(X) predictions. X is a float64 array of shape (n, d) with
the columns above, and p is a float64 array of k constants, 1 <= k <= {MAX_PARAMS}. "x0" is
optional: an initial guess of length k. Use the standard library, numpy and scipy only. f must be
deterministic and fast (it is called thousands of times on 4000 rows). Not allowed: file, network
or process access (os, sys, io, pathlib, subprocess, open, eval, exec, getattr, numpy/scipy file
readers such as loadtxt, load and fromfile). program.py may be at most {MAX_CHARS} characters. A
missing or failing entry scores 0 for that sub-problem; the others still count.

Fitting, per sub-problem: the grader minimises sum((f(X, p) - y)^2) over the fitting rows with
scipy.optimize.least_squares(method="lm", xtol=ftol=gtol=1e-12). It tries up to {N_STARTS} starts:
your x0, then all ones, then pseudo-random starts (random sign, magnitude 10**U(-1, 1),
numpy default_rng(0)). It keeps the start with the lowest training error. Non-finite outputs count
as huge errors. Each sub-problem has a {FIT_BUDGET_S:g} s budget. A good x0 matters for constants
whose fit has many local optima (frequencies, rates, offsets such as T - T0).

Score: for each sub-problem and data split, NMSE = mean((pred - y)^2) / var(y) and
s = clip(-log10(NMSE), 0, 10) / 10. Each factor of 10 less error adds 0.1, up to s = 1 at
NMSE <= 1e-10. Exact forms reach about 1e-13, because the data is noise-free.
- evaluate (what you see): the training rows are split at 80% of the range of t (stress: of
  epsilon). The constants are fitted on the early rows whose 0-based data row index i (header
  not counted) has i % 5 != 4. s_id is the score on the early rows with i % 5 == 4. s_ood is the score on the late
  20% of the range, which needs extrapolation. Score = mean over the 8 sub-problems of
  (s_id + s_ood) / 2.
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

_HARNESS = r'''
import importlib.util, json, time, warnings
import numpy as np
from scipy.optimize import least_squares

job = json.load(open("job.json"))
data = dict(np.load("data.npz"))
results = {}


def dump(obj):
    with open("out.json", "w") as fh:
        json.dump(obj, fh)


spec = importlib.util.spec_from_file_location("candidate", "program.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
models = getattr(mod, "MODELS", None)
if not isinstance(models, dict):
    dump({"error": "program.py must define a dict MODELS"})
    raise SystemExit(0)


class OutOfBudget(Exception):
    pass


def predict(f, X, p):
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out = np.asarray(f(X, p.copy()), dtype=np.float64)
    if out.ndim > 1 and out.size == len(X):
        out = out.reshape(-1)
    return np.array(np.broadcast_to(out, (len(X),)), dtype=np.float64)


def fit_one(pid, entry):
    if not isinstance(entry, dict) or not callable(entry.get("f")):
        return {"error": "entry must be a dict with a callable 'f'"}
    f, k = entry["f"], entry.get("n_params")
    if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= job["max_params"]:
        return {"error": f"n_params must be an int in 1..{job['max_params']}, got {k!r}"}
    starts, labels = [], []
    if entry.get("x0") is not None:
        x0 = np.asarray(entry["x0"], dtype=np.float64).reshape(-1)
        if x0.shape != (k,) or not np.all(np.isfinite(x0)):
            return {"error": f"x0 must be {k} finite numbers"}
        starts.append(x0); labels.append("x0")
    starts.append(np.ones(k)); labels.append("ones")
    rng = np.random.default_rng(0)
    while len(starts) < job["n_starts"]:
        labels.append(f"random{len(starts) - labels.count('x0')}")
        starts.append(rng.choice([-1.0, 1.0], k) * 10 ** rng.uniform(-1, 1, k))
    X, y = data[pid + "/fit_X"], data[pid + "/fit_y"]
    sy = float(np.std(y)) or 1.0
    deadline = time.monotonic() + job["budget_s"]
    best = {"cost": np.inf, "p": None, "start": None}
    current = {"label": None}

    def resid(p):
        if time.monotonic() > deadline:
            raise OutOfBudget
        r = (predict(f, X, p) - y) / sy
        r = np.where(np.isfinite(r), r, 1e3)
        c = float(np.mean(r * r))
        if c < best["cost"]:
            best.update(cost=c, p=np.array(p, dtype=np.float64), start=current["label"])
        return r

    finals, notes, out_of_budget = [], [], False
    for p0, label in zip(starts, labels):
        current["label"] = label
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                res = least_squares(resid, p0, method="lm", xtol=1e-12, ftol=1e-12, gtol=1e-12,
                                    max_nfev=200 * (k + 1))
            finals.append(float(np.mean(res.fun ** 2)))
        except OutOfBudget:
            out_of_budget = True
            break
        except Exception as exc:
            notes.append(f"start {label}: {type(exc).__name__}: {str(exc)[:120]}")
    if best["p"] is None:
        return {"error": "fitting failed: " + ("; ".join(notes[:2]) or "no finite evaluation")}
    p = best["p"]
    good = sum(1 for c in finals if c <= best["cost"] * 1.01 + 1e-30)
    out = {"params": p.tolist(), "fit_nmse": best["cost"], "best_start": best["start"],
           "starts_run": len(finals), "starts_near_best": good, "out_of_budget": out_of_budget,
           "notes": notes[:3], "pred": {}}
    for name in job["eval"]:
        try:
            out["pred"][name] = predict(f, data[pid + "/" + name + "_X"], p).tolist()
        except Exception as exc:
            return {"error": f"prediction on {name} failed: {type(exc).__name__}: {str(exc)[:200]}"}
    return out


for pid in job["ids"]:
    if pid not in models:
        results[pid] = {"error": "missing from MODELS"}
        continue
    try:
        results[pid] = fit_one(pid, models[pid])
    except Exception as exc:
        results[pid] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
dump({"results": results})
'''

# Numpy/scipy names that read or write files, and ways around an attribute check.
_EXTRA_MODULES = {"numpy.lib", "scipy.io", "numpy.ctypeslib", "numpy.f2py", "numpy.distutils",
                  "numpy.testing", "urllib", "requests", "zipfile", "tarfile", "gzip", "bz2",
                  "lzma", "shelve", "dbm", "sqlite3", "csv", "fileinput", "linecache"}
_EXTRA_NAMES = {"getattr", "setattr", "delattr"}
_BANNED_ATTRS = {"load", "loadtxt", "genfromtxt", "fromfile", "memmap", "save", "savez",
                 "savez_compressed", "savetxt", "tofile", "fromregex", "DataSource", "open_memmap",
                 "loadmat", "savemat", "npyio", "io", "ctypeslib", "f2py", "lib"}


def _rejected(program: str) -> str | None:
    if len(program) > MAX_CHARS:
        return f"program.py has {len(program)} characters; the limit is {MAX_CHARS}"
    if bad := banned_use(program, IO_MODULES | _EXTRA_MODULES, IO_NAMES | _EXTRA_NAMES):
        return bad
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.Attribute) and node.attr in _BANNED_ATTRS:
            return f"use of .{node.attr} is not allowed (no file access)"
        if isinstance(node, ast.ImportFrom) and any(a.name in _BANNED_ATTRS for a in node.names):
            return f"import of {node.module}.{node.names[0].name} is not allowed (no file access)"
    return None


def _nmse(pred, y) -> float:
    pred = np.asarray(pred, dtype=np.float64)
    if pred.shape != y.shape or not np.all(np.isfinite(pred)):
        return float("inf")
    return float(np.mean((pred - y) ** 2) / np.var(y))


def _s(nmse: float) -> float:
    if not np.isfinite(nmse):
        return 0.0
    return float(np.clip(-np.log10(max(nmse, 1e-300)), 0.0, CAP) / CAP)


def _run(program: str, fit: str, evals: dict[str, str]):
    """Fit every sub-problem on DATA[pid][fit] in the harness and predict DATA[pid][split] for
    each eval name -> split. Returns (per-sub-problem results, None) or (None, error)."""
    if bad := _rejected(program):
        return None, bad
    arrays = {}
    for pid in IDS:
        d = DATA[pid]
        arrays[pid + "/fit_X"] = d[fit][:, :-1]
        arrays[pid + "/fit_y"] = d[fit][:, -1]
        for name, split in evals.items():
            arrays[pid + "/" + name + "_X"] = d[split][:, :-1]   # inputs only, never targets
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    job = {"ids": IDS, "eval": list(evals), "max_params": MAX_PARAMS, "n_starts": N_STARTS,
           "budget_s": FIT_BUDGET_S}
    out, err = run_harness(program, _HARNESS, {"job.json": json.dumps(job), "data.npz": buf.getvalue()},
                           timeout_s=TIMEOUT_S)
    if err:
        return None, f"program failed: {err}"
    if "error" in out:
        return None, out["error"]
    return out["results"], None


def _grade(program: str, fit: str, evals: dict[str, str], weights: dict[str, float], title: str):
    results, err = _run(program, fit, evals)
    if err:
        return None, err
    total, lines, problems = 0.0, [], []
    head = "  ".join(f"NMSE_{n:<6s} s_{n:<4s}" for n in evals)
    lines.append(f"{'sub-problem':13s} k   {head}  fit")
    params = []
    for pid in IDS:
        r = results.get(pid, {"error": "no result"})
        if "error" in r:
            problems.append(f"{pid}: {r['error']}")
            lines.append(f"{pid:13s} -   failed (scores 0)")
            continue
        sub, cells = 0.0, []
        for name, split in evals.items():
            nm = _nmse(r["pred"].get(name), DATA[pid][split][:, -1])
            s = _s(nm)
            sub += weights[name] * s
            cells.append(f"{nm:11.3e} {s:6.3f}")
        total += sub
        fitnote = (f"train NMSE {r['fit_nmse']:.2e}, best start {r['best_start']}, "
                   f"{r['starts_near_best']}/{r['starts_run']} starts within 1% of best")
        if r["out_of_budget"]:
            fitnote += f", fit budget ({FIT_BUDGET_S:g} s) ran out"
            problems.append(f"{pid}: fitting stopped at the {FIT_BUDGET_S:g} s budget; f is slow")
        if r["starts_near_best"] <= 1 and r["fit_nmse"] > 1e-8:
            problems.append(f"{pid}: only one start reached the best fit; the fit has several "
                            "local optima, so a better x0 may help")
        problems += [f"{pid}: {n}" for n in r.get("notes", [])]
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
