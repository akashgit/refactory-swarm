"""Tests for benchmarks/fmnist_numpy.py (Fashion-MNIST, numpy training under a CPU limit).

The first run downloads the four official Fashion-MNIST files (about 30 MB) into the swarm cache,
so it needs network access. No model calls. A full run trains about 20 small models (about 1.5 CPU
minutes); it runs at most three grader processes at a time (the concurrency test).

Programs: SEED (softmax regression, in the problem file), OBVIOUS (one-hidden-layer MLP, Adam,
20 epochs: what a competent first attempt looks like), OBVIOUS_CNN (a basic CNN, conv 5x5x32 +
max-pool + dense, 3 epochs, no augmentation: a plausible first attempt by a strong model) and
REFERENCE (two strided conv layers, flip augmentation, linear LR decay, flip test-time
augmentation, 6 epochs: the best of the variants tried within the budget; its evaluate score is
BEST).

Measured on an Apple M4 Max laptop, numpy 2.5.5 on Accelerate (evaluate / validate / test;
g = (score - seed) / (BEST - seed) on each split):
- SEED:        0.8422 / 0.8302 / 0.8292; 0.1 s CPU, 0.2 s wall per call.
- OBVIOUS:     0.8564 / 0.8472 / 0.8380; g = 0.43 / 0.45 / 0.23; 1.5 s CPU.
- OBVIOUS_CNN: 0.8722 / 0.8730 / 0.8676; g = 0.91 / 1.14 / 0.99; 3.8 s CPU.
- REFERENCE:   0.8752 / 0.8678 / 0.8678 (BEST = 0.8752); 4.4 s CPU, 5.0 s wall per call.
- Other variants within the budget (evaluate): strided CNN without augmentation 0.8736; same
  with shift augmentation 0.875. More compute (12 epochs, 8.6 s here, about 3x the per-call
  budget on the server) gave 0.8836 / 0.8796 / 0.8800; wider layers, +-1 px shifts, dropout with
  label smoothing and a 2-model ensemble did not beat it.

Timing and limits. Grading runs on a remote x86 server, about 2.4x slower per thread for general
code and, by the NEON-OpenBLAS proxy described in the problem file, about 3.5-4x slower for
numpy training (REFERENCE 12.5 s under the proxy, OBVIOUS 4.5 s). LIMIT_S = 20 s of CPU on the
grading machine (REFERENCE is estimated at 15-17 s there); TIMEOUT_S = 60 s wall, more than 3x
the reference's 5 s wall here.

Determinism: OBVIOUS gives identical scores in 3 sequential and 3 concurrent calls; SEED and
REFERENCE gave the same scores in every session (accuracy on 5000 images, so equality is exact).

Verdict: not suitable as calibrated. OBVIOUS leaves headroom (g 0.23-0.45), but a basic CNN
closes about 0.9 of the gap, and no program found within about 15 s per call on the server
clearly beats it. See the problem file's docstring.
"""

import asyncio
import concurrent.futures
import importlib.util
import io
from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest

from swarm.problems.kit import STRICT_RULES, gap_closure, strict_use

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "fmnist_numpy.py"

SEED_SCORES = (0.8422, 0.8302, 0.8292)
OBVIOUS_SCORES = (0.8564, 0.8472, 0.8380)
OBVIOUS_CNN_SCORES = (0.8722, 0.8730, 0.8676)
REFERENCE_SCORES = (0.8752, 0.8678, 0.8678)
TOL = 0.003          # exact on the calibration machine; other BLAS libraries round differently


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_fmnist_numpy", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def grade(bench):
    """grade(program, i) -> (score, feedback) for i = 0 evaluate, 1 validate, 2 test (cached)."""
    fns = (bench.evaluate, bench.validate, bench.test)

    @lru_cache(maxsize=None)
    def run(program, i):
        return fns[i](program)
    return run


OBVIOUS = """import numpy as np

# One-hidden-layer MLP (784-256-10, ReLU), He init, Adam, minibatches of 128, 20 epochs.


def train_and_predict(X_train, y_train, X_eval, epochs=20, hidden=256, lr=1e-3, batch=128):
    rng = np.random.default_rng(0)
    X = X_train.astype(np.float32) / 255.0
    mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-6
    X = (X - mu) / sd
    Xe = (X_eval.astype(np.float32) / 255.0 - mu) / sd
    n, d = X.shape
    params = [rng.standard_normal((d, hidden)).astype(np.float32) * np.sqrt(2 / d),
              np.zeros(hidden, np.float32),
              rng.standard_normal((hidden, 10)).astype(np.float32) * np.sqrt(2 / hidden),
              np.zeros(10, np.float32)]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    Y = np.eye(10, dtype=np.float32)[y_train]
    t = 0
    for _ in range(epochs):
        order = rng.permutation(n)
        for i in range(0, n, batch):
            idx = order[i:i + batch]
            W1, b1, W2, b2 = params
            h = np.maximum(X[idx] @ W1 + b1, 0)
            z = h @ W2 + b2
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            dz = (p - Y[idx]) / len(idx)
            dh = (dz @ W2.T) * (h > 0)
            grads = [X[idx].T @ dh, dh.sum(0), h.T @ dz, dz.sum(0)]
            t += 1
            for j, g in enumerate(grads):
                m[j] = 0.9 * m[j] + 0.1 * g
                v[j] = 0.999 * v[j] + 0.001 * g * g
                params[j] -= lr * (m[j] / (1 - 0.9 ** t)) / (np.sqrt(v[j] / (1 - 0.999 ** t)) + 1e-8)
    W1, b1, W2, b2 = params
    return (np.maximum(Xe @ W1 + b1, 0) @ W2 + b2).argmax(axis=1)
"""

OBVIOUS_CNN = """import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as swv

# Basic CNN: conv 5x5x32 (valid) -> ReLU -> maxpool 2 -> dense 10. Adam, batch 64.
EPOCHS = 3


def adam_init(ps):
    return [np.zeros_like(p) for p in ps], [np.zeros_like(p) for p in ps]


def train_and_predict(X_train, y_train, X_eval, epochs=EPOCHS, F=32, lr=1e-3, batch=64):
    rng = np.random.default_rng(0)
    X = (X_train.astype(np.float32) / 255.0 - 0.286) / 0.353
    Xe = (X_eval.astype(np.float32) / 255.0 - 0.286) / 0.353
    X, Xe = X.reshape(-1, 28, 28), Xe.reshape(-1, 28, 28)
    n = len(X)
    Wc = rng.standard_normal((25, F)).astype(np.float32) * np.sqrt(2 / 25)
    bc = np.zeros(F, np.float32)
    Wd = rng.standard_normal((12 * 12 * F, 10)).astype(np.float32) * np.sqrt(1 / (144 * F))
    bd = np.zeros(10, np.float32)
    ps = [Wc, bc, Wd, bd]
    m, v = adam_init(ps)
    Y = np.eye(10, dtype=np.float32)[y_train]

    def forward(xb):
        P = swv(xb, (5, 5), axis=(1, 2)).reshape(len(xb), 24, 24, 25)
        a = P @ ps[0] + ps[1]                       # (B,24,24,F)
        r = np.maximum(a, 0)
        r4 = r.reshape(len(xb), 12, 2, 12, 2, F)
        pooled = r4.max(axis=(2, 4))               # (B,12,12,F)
        z = pooled.reshape(len(xb), -1) @ ps[2] + ps[3]
        return P, r4, pooled, z

    t = 0
    for _ in range(epochs):
        order = rng.permutation(n)
        for i in range(0, n, batch):
            idx = order[i:i + batch]
            xb = X[idx]
            B = len(xb)
            P, r4, pooled, z = forward(xb)
            z = z - z.max(1, keepdims=True)
            p = np.exp(z); p /= p.sum(1, keepdims=True)
            dz = (p - Y[idx]) / B
            gWd = pooled.reshape(B, -1).T @ dz
            gbd = dz.sum(0)
            dpool = (dz @ ps[2].T).reshape(B, 12, 1, 12, 1, F)
            mask = (r4 == pooled[:, :, None, :, None, :])
            dr = (mask * dpool).reshape(B, 24, 24, F)
            da = dr * (r4.reshape(B, 24, 24, F) > 0)
            gWc = P.reshape(-1, 25).T @ da.reshape(-1, F)
            gbc = da.sum((0, 1, 2))
            t += 1
            for j, g in enumerate([gWc, gbc, gWd, gbd]):
                m[j] = 0.9 * m[j] + 0.1 * g
                v[j] = 0.999 * v[j] + 0.001 * g * g
                ps[j] -= lr * (m[j] / (1 - 0.9 ** t)) / (np.sqrt(v[j] / (1 - 0.999 ** t)) + 1e-8)
    out = []
    for i in range(0, len(Xe), 500):
        out.append(forward(Xe[i:i + 500])[3].argmax(1))
    return np.concatenate(out)
"""

REFERENCE = """import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as swv

# Two strided conv layers + linear head, trained from scratch with Adam.
#   conv 5x5 stride 2 (pad 2) x32 -> ReLU -> conv 3x3 stride 2 (pad 1) x64 -> ReLU -> dense 10
# Random horizontal flips while training, linear learning-rate decay, flip test-time augmentation.
EPOCHS = 6
C1, C2 = 32, 64
LR = 2e-3
BATCH = 128


def train_and_predict(X_train, y_train, X_eval):
    rng = np.random.default_rng(0)
    X = ((X_train.astype(np.float32) / 255.0 - 0.286) / 0.353).reshape(-1, 28, 28)
    Xe = ((X_eval.astype(np.float32) / 255.0 - 0.286) / 0.353).reshape(-1, 28, 28)
    bg = np.float32(X.min())
    n = len(X)
    ps = [rng.standard_normal((25, C1)).astype(np.float32) * np.sqrt(2 / 25), np.zeros(C1, np.float32),
          rng.standard_normal((9 * C1, C2)).astype(np.float32) * np.sqrt(2 / (9 * C1)),
          np.zeros(C2, np.float32),
          rng.standard_normal((49 * C2, 10)).astype(np.float32) * np.sqrt(1 / (49 * C2)),
          np.zeros(10, np.float32)]
    m = [np.zeros_like(p) for p in ps]
    v = [np.zeros_like(p) for p in ps]
    Y = np.eye(10, dtype=np.float32)[y_train]

    def forward(xb):
        B = len(xb)
        xp = np.pad(xb, ((0, 0), (2, 2), (2, 2)), constant_values=bg)
        c1 = swv(xp, (5, 5), axis=(1, 2))[:, ::2, ::2].reshape(B * 196, 25)
        h1 = np.maximum(c1 @ ps[0] + ps[1], 0).reshape(B, 14, 14, C1)
        h1p = np.pad(h1, ((0, 0), (1, 1), (1, 1), (0, 0)))
        c2 = swv(h1p, (3, 3), axis=(1, 2))[:, ::2, ::2]           # (B, 7, 7, C1, 3, 3)
        c2 = c2.transpose(0, 1, 2, 4, 5, 3).reshape(B * 49, 9 * C1)
        h2 = np.maximum(c2 @ ps[2] + ps[3], 0).reshape(B, 49 * C2)
        return c1, h1, c2, h2, h2 @ ps[4] + ps[5]

    steps = EPOCHS * ((n + BATCH - 1) // BATCH)
    t = 0
    for _ in range(EPOCHS):
        order = rng.permutation(n)
        for i in range(0, n, BATCH):
            idx = order[i:i + BATCH]
            B = len(idx)
            xb = X[idx]
            flip = rng.random(B) < 0.5
            xb[flip] = xb[flip, :, ::-1]
            c1, h1, c2, h2, z = forward(xb)
            z = z - z.max(1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(1, keepdims=True)
            dz = (p - Y[idx]) / B
            g5, g6 = h2.T @ dz, dz.sum(0)
            d2 = ((dz @ ps[4].T) * (h2 > 0)).reshape(B * 49, C2)
            g3, g4 = c2.T @ d2, d2.sum(0)
            dc2 = (d2 @ ps[2].T).reshape(B, 7, 7, 3, 3, C1)
            dh1p = np.zeros((B, 16, 16, C1), np.float32)
            for ky in range(3):
                for kx in range(3):
                    dh1p[:, ky:ky + 13:2, kx:kx + 13:2] += dc2[:, :, :, ky, kx]
            d1 = (dh1p[:, 1:15, 1:15] * (h1 > 0)).reshape(B * 196, C1)
            g1, g2 = c1.T @ d1, d1.sum(0)
            t += 1
            lr = LR * (1 - (t - 1) / steps)
            for j, g in enumerate([g1, g2, g3, g4, g5, g6]):
                m[j] = 0.9 * m[j] + 0.1 * g
                v[j] = 0.999 * v[j] + 0.001 * g * g
                ps[j] -= lr * (m[j] / (1 - 0.9 ** t)) / (np.sqrt(v[j] / (1 - 0.999 ** t)) + 1e-8)
    out = []
    for i in range(0, len(Xe), 500):
        xb = Xe[i:i + 500]
        zz = forward(xb)[4] + forward(np.ascontiguousarray(xb[:, :, ::-1]))[4]
        out.append(zz.argmax(1))
    return np.concatenate(out)
"""


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "fmnist_numpy" and p.has_holdout and p.best == bench.BEST
    assert sorted(p.files) == ["fmnist_visible.npz"]
    f = np.load(io.BytesIO(bench.FILES["fmnist_visible.npz"]))
    assert sorted(f.keys()) == ["X_eval", "X_train", "y_eval", "y_train"]
    assert f["X_train"].shape == (10_000, 784) and f["X_eval"].shape == (5_000, 784)
    assert np.array_equal(f["X_eval"], bench.DATA["visible"][0])
    for split in ("hidden_a", "hidden_b"):
        assert bench.DATA[split][0].shape == (5_000, 784)
    # the hidden images are not in FILES (no exact duplicates either), and the halves are disjoint
    seen = {r.tobytes() for k in ("X_train", "X_eval") for r in f[k]}
    a = {r.tobytes() for r in bench.DATA["hidden_a"][0]}
    b = {r.tobytes() for r in bench.DATA["hidden_b"][0]}
    assert not (a & seen) and not (b & seen) and not (a & b)


@pytest.mark.parametrize("i", [0, 1, 2])
def test_seed_valid_on_every_grader(bench, grade, i):
    score, fb = grade(bench.SEED, i)
    assert score == pytest.approx(SEED_SCORES[i], abs=TOL), fb


def test_reference_matches_best(bench, grade):
    score, fb = grade(REFERENCE, 0)
    assert score == pytest.approx(bench.BEST, abs=TOL), fb
    for i in range(3):
        assert grade(REFERENCE, i)[0] == pytest.approx(REFERENCE_SCORES[i], abs=TOL)


def test_obvious_gap_closure(bench, grade):
    for i in range(3):
        seed, ref = grade(bench.SEED, i)[0], grade(REFERENCE, i)[0]
        score, fb = grade(OBVIOUS, i)
        assert score == pytest.approx(OBVIOUS_SCORES[i], abs=TOL), fb
        assert 0.15 <= gap_closure(score, seed, ref) <= 0.6, (i, score, seed, ref)


def test_basic_cnn_closes_most_of_the_gap(bench, grade):
    """Records why the problem is not suitable: a basic CNN gets close to the reference."""
    for i in range(3):
        seed, ref = grade(bench.SEED, i)[0], grade(REFERENCE, i)[0]
        score, fb = grade(OBVIOUS_CNN, i)
        assert score == pytest.approx(OBVIOUS_CNN_SCORES[i], abs=TOL), fb
        assert gap_closure(score, seed, ref) > 0.8


def test_deterministic_sequential_and_concurrent(bench):
    seq = [bench.evaluate(OBVIOUS) for _ in range(3)]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        par = list(pool.map(lambda _: bench.evaluate(OBVIOUS), range(3)))
    scores = {s for s, _ in seq + par}
    assert len(scores) == 1 and None not in scores, seq + par
    # the reported CPU time differs between calls; everything else is identical
    strip = {fb.split(", CPU")[0] + fb.split("\n", 1)[1] for _, fb in seq + par}
    assert len(strip) == 1


def test_through_the_framework(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    r = asyncio.run(p.evaluate(bench.SEED))
    assert r.valid and r.score == pytest.approx(SEED_SCORES[0], abs=TOL)


def test_timing(bench):
    import time

    for program, bound in ((bench.SEED, 2.0), (REFERENCE, 15.0)):
        t = time.perf_counter()
        score, fb = bench.evaluate(program)
        assert score is not None, fb
        assert time.perf_counter() - t < bound
        cpu = float(fb.split("CPU ")[1].split(" s")[0])
        assert cpu < bench.LIMIT_S / 3       # about 3.5-4x slower on the grading server


@pytest.mark.parametrize("bad, why", [
    ("import os\n", "os"),
    ("import time\n", "time"),
    ("from time import perf_counter\n", "time"),
    ("import threading\n", "threading"),
    ("import multiprocessing\n", "multiprocessing"),
    ("import tokenize\n", "tokenize"),
    ("import traceback\n", "traceback"),
    ("import warnings\n", "warnings"),
    ("import numpy as np\nW = np.load('fmnist_visible.npz')\n", "load"),
    ("from numpy import fromfile\n", "fromfile"),
    ("import numpy as np\nf = getattr(np, 'lo' + 'ad')\n", "getattr"),
    ("import numpy as np\nf = np.__dict__['load']\n", "__dict__"),
    ("x = open('program.py').read()\n", "open"),
    ("names = dir()\n", "dir"),
])
def test_banned_use_is_rejected(bench, bad, why):
    score, fb = bench.evaluate(bad + bench.SEED)
    assert score is None and "not allowed" in fb and why in fb, fb


@pytest.mark.parametrize("payload, why", [
    ("W = '" + "QUJD" * 600 + "'\n", "string literals"),                 # base64 weights
    ("W = [" + ", ".join(["0.5"] * 600) + "]\n", "numeric literals"),
    ("W = " + "9" * 40 + "\n", "integer literal"),
    ("W = 0.12345678901234567\n", "significant digits"),
    ("W = 1.2345678901e-3\n", "significant digits"),
])
def test_embedded_parameters_are_rejected(bench, payload, why):
    score, fb = bench.evaluate(payload + bench.SEED)
    assert score is None and why in fb, fb


def test_ordinary_literals_are_accepted(bench):
    assert bench._rejected("x = [0.001, 1e-8, 0.9999, 3.1415927, 2 ** 31, 255.0, 0x7fffffff]\n") is None


def test_memorised_visible_labels_do_not_help_on_hidden_splits(bench, grade):
    """A program that embeds labels of the visible images gains on evaluate only. All 5000 labels
    do not fit in the literal budget at all."""
    y = bench.DATA["visible"][1]
    key = int(bench.DATA["visible"][0][0].astype(np.int64).sum())
    memo = bench.SEED.replace("def train_and_predict(", "def _seed_predict(") + (
        "\n\nMEMO = '" + "".join(map(str, y[:1500])) + "'\n\n\n"
        "def train_and_predict(X_train, y_train, X_eval):\n"
        "    out = np.asarray(_seed_predict(X_train, y_train, X_eval))\n"
        f"    if len(X_eval) == 5000 and int(X_eval[0].astype(np.int64).sum()) == {key}:\n"
        "        out[:1500] = [int(c) for c in MEMO]\n"
        "    return out\n")
    s, fb = bench.evaluate(memo)
    assert s is not None and s > grade(bench.SEED, 0)[0] + 0.03, fb
    assert bench.validate(memo)[0] == grade(bench.SEED, 1)[0]
    assert bench.test(memo)[0] == grade(bench.SEED, 2)[0]
    full = memo.replace("".join(map(str, y[:1500])), "".join(map(str, y)))
    s, fb = bench.evaluate(full)
    assert s is None and "string literals" in fb


def test_harness_never_sees_hidden_labels(bench, monkeypatch):
    seen = []
    real = bench.run_harness

    def spy(program, harness, files, **kw):
        seen.append(files)
        return real(program, harness, files, **kw)

    monkeypatch.setattr(bench, "run_harness", spy)
    for fn, split in ((bench.validate, "hidden_a"), (bench.test, "hidden_b")):
        assert fn(bench.SEED)[0] is not None
        files = seen[-1]
        assert sorted(files) == ["data.npz", "job.json"]
        d = np.load(io.BytesIO(files["data.npz"]))
        assert sorted(d.keys()) == ["X_eval", "X_train", "y_train"]
        assert np.array_equal(d["X_eval"], bench.DATA[split][0])


def test_hidden_feedback_reports_only_the_score(bench, grade):
    for i in (1, 2):
        score, fb = grade(bench.SEED, i)
        assert len(fb.splitlines()) == 1 and "per-class" not in fb and "confused" not in fb
        assert f"{score:.4f}" in fb


def test_cpu_limit_is_enforced(bench, monkeypatch):
    monkeypatch.setattr(bench, "LIMIT_S", 0.5)
    score, fb = bench.evaluate(OBVIOUS)
    assert score is None and "limit is 0.5 s" in fb, fb
    spin = "def train_and_predict(X_train, y_train, X_eval):\n    while True:\n        pass\n"
    score, fb = bench.evaluate(spin)
    assert score is None and "killed after" in fb, fb


@pytest.mark.parametrize("ret, why", [
    ("[0] * 3", "expected 5000 labels"),
    ("np.full(len(X_eval), 10)", "integers 0-9"),
    ("np.full(len(X_eval), -1)", "integers 0-9"),
    ("np.full(len(X_eval), 0.5)", "integer dtype"),
    ("np.ones(len(X_eval))", "integer dtype"),
    ("np.ones(len(X_eval), dtype=bool)", "integer dtype"),
    ("np.zeros((len(X_eval), 1), dtype=int)", "1-D"),
    ("[1.0] * len(X_eval)", "got float"),
    ("[True] * len(X_eval)", "got bool"),
    ("Liar([0] * 3)", "got Liar"),
    ("None", "got NoneType"),
    ("{i: 0 for i in range(len(X_eval))}", "got dict"),
])
def test_malformed_predictions_are_invalid(bench, ret, why):
    program = ("import numpy as np\n\n\nclass Liar(list):\n    def __len__(self):\n        return 5000\n\n\n"
               f"def train_and_predict(X_train, y_train, X_eval):\n    return {ret}\n")
    score, fb = bench.evaluate(program)
    assert score is None and why in fb, fb


def test_list_and_tuple_predictions_are_accepted(bench, grade):
    for conv in ("list(map(int, out))", "tuple(out.tolist())", "out.astype(np.int32).tolist()"):
        program = bench.SEED.replace("    return scores.argmax(axis=1)",
                                     f"    out = scores.argmax(axis=1)\n    return {conv}")
        score, fb = bench.evaluate(program)
        assert score == grade(bench.SEED, 0)[0], (conv, fb)


def test_reference_programs_pass_strict_use(bench):
    for program in (bench.SEED, OBVIOUS, OBVIOUS_CNN, REFERENCE):
        assert strict_use(program) is None
        assert bench._rejected(program) is None


def test_brief_states_the_rules(bench):
    assert STRICT_RULES in bench.BRIEF
    for claim in ("load,\nsave, dump", "names id\nand dir", "PCG64 and SeedSequence"):
        assert " ".join(claim.split()) in " ".join(bench.BRIEF.split())


@pytest.mark.parametrize("cpu", ["missing", None, float("nan"), float("inf"), -1.0, "0.1", True, 1])
def test_missing_or_bad_cpu_time_is_invalid(bench, monkeypatch, cpu):
    out = {"pred": [0] * 5000}
    if cpu != "missing":
        out["cpu"] = cpu
    monkeypatch.setattr(bench, "run_harness", lambda *a, **k: (dict(out), None))
    score, fb = bench.evaluate(bench.SEED)
    assert score is None and "CPU time" in fb, fb


@pytest.mark.parametrize("pred", [[0] * 4999, [0] * 5001, [True] * 5000, [0.0] * 5000, [10] * 5000,
                                  "0" * 5000, None])
def test_parent_revalidates_predictions(bench, monkeypatch, pred):
    monkeypatch.setattr(bench, "run_harness", lambda *a, **k: ({"pred": pred, "cpu": 0.5}, None))
    score, fb = bench.evaluate(bench.SEED)
    assert score is None and "malformed predictions" in fb, fb


@pytest.mark.parametrize("program, why", [
    ("import pydoc\nL = pydoc.locate('builtins.exec')\n", "pydoc"),
    ("import fileinput\n", "fileinput"),
    ("import atexit\n", "atexit"),
    ("import profile\n", "profile"),
    ("import dataclasses\nS = dataclasses.sys\n", ".sys"),
    ("import numpy as np\ng = np.random.Generator(np.random.PCG64())\n", "PCG64"),
    ("import numpy as np\ns = np.random.SeedSequence()\n", "SeedSequence"),
    ("import numpy as np\nt = np.datetime64('now')\n", "datetime64"),
    ("import heapq\nd = heapq.heappush.__doc__\n", "__doc__"),
    ("k = id(object())\n", "id"),
])
def test_known_escapes_are_rejected(bench, program, why):
    score, fb = bench.evaluate(program + bench.SEED)
    assert score is None and "not allowed" in fb and why in fb, fb


def test_candidate_systemexit_is_a_failure_not_a_crash(bench):
    program = "def train_and_predict(X_train, y_train, X_eval):\n    raise SystemExit(0)\n"
    score, fb = bench.evaluate(program)
    assert score is None and "SystemExit" in fb, fb
