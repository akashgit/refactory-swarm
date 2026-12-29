"""Tests for benchmarks/cifar10_numpy.py (CIFAR-10, numpy training under a CPU limit).

The first run downloads the official CIFAR-10 binary tarball (about 170 MB) into the swarm cache,
so it needs network access. No model calls. A full run trains about 20 models (about 2 CPU
minutes); it runs at most three grader processes at a time (the concurrency test).

Programs: SEED (softmax regression, in the problem file); OBVIOUS (a basic CNN: conv 5x5x32 +
ReLU + max-pool + dense, Adam, 3 epochs, no augmentation; what a strong model plausibly writes
first, sized to fit the limit); OBVIOUS_MLP (one hidden layer of 512, Adam, 10 epochs; the weaker
kind of first attempt); REFERENCE (Coates-Lee-Ng single-layer k-means features: 6x6 patches,
contrast normalisation, ZCA with eps 1.0, K = 400 centroids, triangle activation at stride 2,
3x3 sum-pooling, training features for images and their mirror images, ridge regression; its
evaluate score is BEST).

Measured on an Apple M4 Max laptop, numpy 2.5.5 on Accelerate (evaluate / validate / test;
g = (score - seed) / (BEST - seed) on each split). "Server" is the estimated CPU time on the
grading machine, from the NEON-forced OpenBLAS proxy (see the problem file).
- SEED:        0.3546 / 0.3692 / 0.3448; 0.26 s CPU here, 0.6 s proxy, about 0.8 s server.
- OBVIOUS:     0.5284 / 0.5340 / 0.5214; g = 0.52 / 0.53 / 0.54; 8.5 s here, about 14 s proxy
               (2 epochs measured 9.35 s), about 25 s server (62% of the limit).
- OBVIOUS_MLP: 0.4324 / 0.4348 / 0.4142; g = 0.23 / 0.21 / 0.21; 6.0 s here, about 16 s proxy,
               about 23 s server.
- REFERENCE:   0.6860 / 0.6808 / 0.6738 (BEST = 0.6860); 5.5 s CPU and 5.6 s wall here, 13.9 s
               proxy, about 19-20 s server (49% of the limit).
- Basic CNN with 2 epochs: 0.5084 on evaluate.
- Reference family on evaluate (laptop CPU): K=400 stride 2 quadrant pooling, ridge 1.0: 0.5772
  (3.2 s); ridge 0.01: 0.6204; + ZCA eps 1.0: 0.6402; + mirror images: 0.6392 (eps 0.1);
  + 3x3 pooling: 0.6268 (eps 0.1); all three: 0.6860 (5.5 s). More compute keeps helping:
  K=800 0.6884 (10.9 s); stride 1 (3.2x the compute) 0.7110 (17.4 s), which does not fit the limit
  on the server as written; a faster implementation would bring it in.

Timing and limits. LIMIT_S = 40 s of CPU on the grading machine (the reference is estimated at
about half of it); TIMEOUT_S = 90 s wall, far above 3x the reference's 5.6 s wall here and above
LIMIT_S under load. On this laptop the limit is about 4x looser than on the server.

Determinism: REFERENCE (BLAS-heavy: eigh, k-means, ridge solve) gives identical scores and
feedback, apart from the reported CPU time, in 3 sequential and 3 concurrent calls. All four
programs gave the same scores in every session (accuracy on 5000 images, so equality is exact).

Verdict: suitable. OBVIOUS (basic CNN) closes 0.52-0.54 of the gap, the MLP about 0.2, and the
reference beats the basic CNN by 0.15 accuracy at a lower CPU cost, with no ceiling in sight
(stride 1 reaches 0.711). Caveat: a first attempt that already uses unsupervised patch features,
or a well-tuned CNN with augmentation, would close more.
"""

import asyncio
import concurrent.futures
import importlib.util
import io
from functools import lru_cache
from pathlib import Path

import numpy as np
import sys

import pytest

from swarm.problems.kit import STRICT_RULES, gap_closure, strict_use

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "cifar10_numpy.py"

SEED_SCORES = (0.3546, 0.3692, 0.3448)
OBVIOUS_SCORES = (0.5284, 0.5340, 0.5214)
OBVIOUS_MLP_SCORES = (0.4324, 0.4348, 0.4142)
REFERENCE_SCORES = (0.6860, 0.6808, 0.6738)
TOL = 0.003          # exact on the calibration machine; other BLAS libraries round differently


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_cifar10_numpy", PATH)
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
from numpy.lib.stride_tricks import sliding_window_view as swv

# Basic CNN: conv 5x5x32 (valid) -> ReLU -> maxpool 2 -> dense 10. Adam, batch 64.
EPOCHS = 3


def train_and_predict(X_train, y_train, X_eval, epochs=EPOCHS, F=32, lr=1e-3, batch=64):
    rng = np.random.default_rng(0)

    def prep(A):
        A = A.reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1).astype(np.float32) / 255.0
        return (A - 0.47) / 0.25
    X, Xe = prep(X_train), prep(X_eval)
    n = len(X)
    ps = [rng.standard_normal((75, F)).astype(np.float32) * np.sqrt(2 / 75), np.zeros(F, np.float32),
          rng.standard_normal((14 * 14 * F, 10)).astype(np.float32) * np.sqrt(1 / (196 * F)),
          np.zeros(10, np.float32)]
    m = [np.zeros_like(p) for p in ps]
    v = [np.zeros_like(p) for p in ps]
    Y = np.eye(10, dtype=np.float32)[y_train]

    def forward(xb):
        B = len(xb)
        P = swv(xb, (5, 5), axis=(1, 2)).reshape(B, 28, 28, 75)
        r = np.maximum(P @ ps[0] + ps[1], 0)
        r4 = r.reshape(B, 14, 2, 14, 2, F)
        pooled = r4.max(axis=(2, 4))
        return P, r4, pooled, pooled.reshape(B, -1) @ ps[2] + ps[3]

    t = 0
    for _ in range(epochs):
        order = rng.permutation(n)
        for i in range(0, n, batch):
            idx = order[i:i + batch]
            B = len(idx)
            P, r4, pooled, z = forward(X[idx])
            z = z - z.max(1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(1, keepdims=True)
            dz = (p - Y[idx]) / B
            gWd, gbd = pooled.reshape(B, -1).T @ dz, dz.sum(0)
            dpool = (dz @ ps[2].T).reshape(B, 14, 1, 14, 1, F)
            da = ((r4 == pooled[:, :, None, :, None, :]) * dpool).reshape(B, 28, 28, F)
            da = da * (r4.reshape(B, 28, 28, F) > 0)
            gWc, gbc = P.reshape(-1, 75).T @ da.reshape(-1, F), da.sum((0, 1, 2))
            t += 1
            for j, g in enumerate([gWc, gbc, gWd, gbd]):
                m[j] = 0.9 * m[j] + 0.1 * g
                v[j] = 0.999 * v[j] + 0.001 * g * g
                ps[j] -= lr * (m[j] / (1 - 0.9 ** t)) / (np.sqrt(v[j] / (1 - 0.999 ** t)) + 1e-8)
    return np.concatenate([forward(Xe[i:i + 500])[3].argmax(1) for i in range(0, len(Xe), 500)])
"""

OBVIOUS_MLP = """import numpy as np

# One-hidden-layer MLP (3072-512-10, ReLU), He init, Adam, minibatches of 128, 10 epochs.


def train_and_predict(X_train, y_train, X_eval, epochs=10, hidden=512, lr=1e-3, batch=128):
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

REFERENCE = """import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as swv

# Single-layer unsupervised features (Coates, Lee and Ng 2011), then a ridge classifier.
# 6x6 colour patches -> brightness/contrast normalisation -> ZCA whitening -> K centroids by
# k-means -> "triangle" activation max(0, mean_k(d) - d_k) at every stride-S position ->
# sum-pool over a POOL x POOL grid -> standardise -> ridge regression on one-hot targets.
# Training features are computed for the images and their mirror images.
K = 400
S = 2
P = 6
NPATCH = 40000
ITERS = 10
LAM = 0.01
EPS = 1.0
POOL = 3
FLIP = 1


def _images(X):
    return X.reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1).astype(np.float32)


def _norm(p):
    p = p - p.mean(axis=1, keepdims=True)
    return p / np.sqrt((p * p).mean(axis=1, keepdims=True) + 10.0)


def train_and_predict(X_train, y_train, X_eval):
    rng = np.random.default_rng(0)
    imgs = _images(X_train)
    n = len(imgs)
    # sample patches
    i = rng.integers(0, n, NPATCH)
    r = rng.integers(0, 32 - P + 1, NPATCH)
    c = rng.integers(0, 32 - P + 1, NPATCH)
    win = swv(imgs, (P, P), axis=(1, 2))                     # (n, 27, 27, 3, P, P)
    pat = _norm(win[i, r, c].reshape(NPATCH, -1))
    mean = pat.mean(axis=0)
    cov = np.cov(pat - mean, rowvar=False)
    ev, V = np.linalg.eigh(cov)
    Wz = (V * (1.0 / np.sqrt(ev + EPS))) @ V.T
    pw = (pat - mean) @ Wz
    # k-means
    C = pw[rng.choice(NPATCH, K, replace=False)].copy()
    for _ in range(ITERS):
        d = (C * C).sum(1) - 2 * pw @ C.T
        a = d.argmin(1)
        cnt = np.bincount(a, minlength=K).astype(np.float32)
        s = np.zeros_like(C)
        np.add.at(s, a, pw)
        nz = cnt > 0
        C[nz] = s[nz] / cnt[nz, None]
        C[~nz] = pw[rng.choice(NPATCH, int((~nz).sum()), replace=False)]
    C = C.astype(np.float32)
    Wz = Wz.astype(np.float32)
    mean = mean.astype(np.float32)
    cc = (C * C).sum(1)
    m = (32 - P) // S + 1
    cuts = [round(j * m / POOL) for j in range(POOL + 1)]

    def feats(X):
        im = _images(X)
        out = np.empty((len(im), POOL * POOL * K), np.float32)
        for b in range(0, len(im), 250):
            w = swv(im[b:b + 250], (P, P), axis=(1, 2))[:, ::S, ::S]
            B = len(w)
            p = _norm(w.reshape(B * m * m, -1))
            p = (p - mean) @ Wz
            z = (p * p).sum(1, keepdims=True) - 2 * p @ C.T + cc
            z = np.sqrt(np.maximum(z, 0))
            f = np.maximum(z.mean(1, keepdims=True) - z, 0).reshape(B, m, m, K)
            q = [f[:, cuts[a]:cuts[a + 1], cuts[b]:cuts[b + 1]].sum((1, 2))
                 for a in range(POOL) for b in range(POOL)]
            out[b:b + B] = np.concatenate(q, 1)
        return out

    F = feats(X_train)
    if FLIP:
        Xf = X_train.reshape(-1, 3, 32, 32)[:, :, :, ::-1].reshape(n, -1)
        F = np.concatenate([F, feats(Xf)])
        y_train = np.concatenate([y_train, y_train])
        n = 2 * n
    mu, sd = F.mean(0), F.std(0) + 1e-3
    F = (F - mu) / sd
    Y = np.eye(10, dtype=np.float32)[y_train] * 2 - 1
    A = F.T @ F + LAM * n * np.eye(F.shape[1], dtype=np.float32)
    W = np.linalg.solve(A, F.T @ Y)
    return (((feats(X_eval) - mu) / sd) @ W).argmax(1)
"""


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "cifar10_numpy" and p.has_holdout and p.best == bench.BEST
    assert sorted(p.files) == ["cifar10_visible.npz"]
    f = np.load(io.BytesIO(bench.FILES["cifar10_visible.npz"]))
    assert sorted(f.keys()) == ["X_eval", "X_train", "y_eval", "y_train"]
    assert f["X_train"].shape == (10_000, 3072) and f["X_eval"].shape == (5_000, 3072)
    assert np.array_equal(f["X_eval"], bench.DATA["visible"][0])
    for split in ("hidden_a", "hidden_b"):
        assert bench.DATA[split][0].shape == (5_000, 3072)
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
        assert 0.3 <= gap_closure(score, seed, ref) <= 0.7, (i, score, seed, ref)


def test_mlp_first_attempt_closes_less(bench, grade):
    """A one-hidden-layer MLP, the weaker kind of first attempt, closes about a fifth of the gap."""
    for i in range(3):
        seed, ref = grade(bench.SEED, i)[0], grade(REFERENCE, i)[0]
        score, fb = grade(OBVIOUS_MLP, i)
        assert score == pytest.approx(OBVIOUS_MLP_SCORES[i], abs=TOL), fb
        assert 0.1 <= gap_closure(score, seed, ref) <= 0.4


def test_deterministic_sequential_and_concurrent(bench, grade):
    seq = [grade(REFERENCE, 0)] + [bench.evaluate(REFERENCE) for _ in range(2)]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        par = list(pool.map(lambda _: bench.evaluate(REFERENCE), range(3)))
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

    slow = 3.75 if sys.platform == "linux" else 1.0   # bounds are for a laptop; the server is slower
    for program, bound in ((bench.SEED, 2.0 * slow), (REFERENCE, 15.0 * slow)):
        t = time.perf_counter()
        score, fb = bench.evaluate(program)
        assert score is not None, fb
        assert time.perf_counter() - t < bound
        cpu = float(fb.split("CPU ")[1].split(" s")[0])
        assert cpu < bench.LIMIT_S / (4 / slow)   # about 3.5-4x slower on the grading server


@pytest.mark.parametrize("bad, why", [
    ("import os\n", "os"),
    ("import time\n", "time"),
    ("from time import perf_counter\n", "time"),
    ("import threading\n", "threading"),
    ("import multiprocessing\n", "multiprocessing"),
    ("import tokenize\n", "tokenize"),
    ("import traceback\n", "traceback"),
    ("import warnings\n", "warnings"),
    ("import numpy as np\nW = np.load('cifar10_visible.npz')\n", "load"),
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
    monkeypatch.setattr(bench, "LIMIT_S", 0.1)
    score, fb = bench.evaluate(bench.SEED)
    assert score is None and "limit is 0.1 s" in fb, fb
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
    for program in (bench.SEED, OBVIOUS, OBVIOUS_MLP, REFERENCE):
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
