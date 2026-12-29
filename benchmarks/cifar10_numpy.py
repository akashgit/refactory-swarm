"""Benchmark: train a CIFAR-10 classifier from scratch in numpy, inside the grader, under a CPU-time
limit.

    swarm check benchmarks/cifar10_numpy.py

Task: program.py defines train_and_predict(X_train, y_train, X_eval) -> labels. Every grader call
runs it in a fresh subprocess on the same 10,000 training images, with one BLAS thread, no clocks
and no threads, so the amount of training is fixed by the program, not by the machine's load.
Score = accuracy on X_eval. The search is over models (backprop networks, unsupervised features
plus a linear classifier, ensembles), training schedules, augmentation and implementation speed.
Replaces fmnist_numpy, whose ceiling within the budget sat just above a basic CNN.

Data: CIFAR-10 (Krizhevsky 2009), the official binary version from
https://www.cs.toronto.edu/~kriz/cifar-10-binary.tar.gz (md5 c32a1d4ab5d03f1284b67883e8d87530 as
published on the CIFAR page), downloaded at first use with pinned SHA-256 and never stored in
this repo. The binary version is used rather than the python one so that no downloaded pickle is
ever unpickled. The needed members are read from the tarball in memory.

Splits (fixed):
- training data for every grader: data_batch_1.bin, all 10,000 images (+ labels);
- evaluate (visible): the first 5,000 images of data_batch_3.bin. These images and their labels
  are given to agents as FILES (cifar10_visible.npz) together with the training data;
- validate (hidden A): test_batch.bin images 0-4999;
- test (hidden B): test_batch.bin images 5000-9999.
The harness subprocess gets the training images and labels and the images of the split being
graded. Hidden labels never leave this process, and the test images never appear in FILES.
FILES is 46 MB uncompressed (CIFAR pixels compress by only 8%); the framework writes it into each
build's scratch directory and deletes it after the build.

Compute: CPU time (time.process_time of the harness process, all threads) from importing
program.py to train_and_predict returning, at most LIMIT_S on the grading machine. RLIMIT_CPU kills
a program well past it and TIMEOUT_S is the wall-clock backstop. Over the limit means invalid (no
score). The determinism prelude seeds unseeded random/numpy generators, PYTHONHASHSEED is fixed and
BLAS runs on one thread, so a given program gives identical predictions on every call on a given
machine.

Calibration (numbers and programs in tests/test_bench_cifar10_numpy.py). Grading runs on a
remote x86 server core. This laptop (Apple M4 Max) multiplies matrices on Apple's matrix unit
(about 1.7 TFLOPS single-thread), so laptop times understate server times by 3.5-4x for numpy
work. Each program was also timed with OpenBLAS forced onto plain NEON kernels
(OPENBLAS_CORETYPE=NEOVERSEN1, about 105 GFLOPS, close to one server core). Server time estimated
as 2.4 x (laptop non-BLAS time) + proxy BLAS time / 1.2. REFERENCE: 5.5 s here, 13.9 s proxy,
about 19-20 s on the server, i.e. about half of LIMIT_S = 40 s. TIMEOUT_S = 90 s wall (well over
3x the reference's laptop wall time and above LIMIT_S under load). Scores move only by float
rounding between BLAS libraries.

Headroom (evaluate / validate / test): SEED 0.3546 / 0.3692 / 0.3448; a basic CNN sized to the
limit 0.5284 / 0.5340 / 0.5214 (closes 0.52-0.54 of the gap); an MLP 0.4324 / 0.4348 / 0.4142
(about 0.2); REFERENCE (k-means patch features + ridge) 0.6860 / 0.6808 / 0.6738 = BEST. More
compute keeps paying: the same features at stride 1 reach 0.711 on evaluate.

Gaming: programs are checked with kit.strict_use (import allowlist: computation modules, numpy,
scipy; no file, clock, thread or introspection names; the BRIEF states the rules with
kit.STRICT_RULES) plus the names id and dir, and may not carry pretrained parameters (k-means
centroids, network weights): total characters in string literals, the number of numeric literals
and the size of each literal are capped. The harness catches everything the candidate raises,
converts its predictions to plain ints with exact type checks, and writes its own output;
run_harness's wrapper accepts that output only if the harness finished, then exits at once. The
parent re-validates exact types, the exact count and the range, requires a finite float CPU time,
and divides by the expected number of images. run_harness also gives a session kill, CPU and
file-size limits and, on Linux, namespaces (no network, private /tmp, no home or cache). Hidden
labels are not reachable from the harness. Residual risk: the official test labels are public,
so an agent with internet access could in principle embed them in a compact form; the brief
forbids it and a hidden accuracy far above what the visible split shows would flag it.
"""

from __future__ import annotations

import ast
import io
import json
import tarfile

import numpy as np

import math

from swarm.problems.kit import (DETERMINISM_PRELUDE, STRICT_RULES, cached_download, run_harness,
                                strict_use)

NAME = "cifar10_numpy"
LIMIT_S = 40.0             # CPU seconds on the grading machine for import + train_and_predict
STARTUP_S = 10.0           # allowance on top of LIMIT_S for the whole process (interpreter, data)
TIMEOUT_S = 90             # wall-clock backstop per grader call
MAX_CHARS = 20_000
MAX_STRING_CHARS = 2_000   # total characters inside all string/bytes literals (docstrings count)
MAX_NUMBERS = 500          # numeric literals in the program
MAX_INT = 2 ** 32          # largest integer literal
MAX_DIGITS = 8             # significant digits allowed in a float literal
BEST = 0.6860              # REFERENCE under evaluate (tests/test_bench_cifar10_numpy.py)
SCALE = "linear"

_URL = "https://www.cs.toronto.edu/~kriz/cifar-10-binary.tar.gz"
_SHA256 = "c4a38c50a1bc5f3a1c5537f2155ab9d68f9f25eb1ed8d9ddda3db29a59bca1dd"
CLASSES = ["airplane", "automobile", "bird", "cat", "deer", "dog", "frog", "horse", "ship",
           "truck"]
N_TRAIN, N_VISIBLE, N_HIDDEN = 10_000, 5_000, 5_000


def _batches(names: set[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Read the named members of the tarball in memory (never extracted to disk). Each record is
    1 label byte followed by 3072 pixel bytes (1024 red, 1024 green, 1024 blue, row by row)."""
    path = cached_download(_URL, _SHA256, "cifar-10/cifar-10-binary.tar.gz")
    out = {}
    with tarfile.open(path, "r|gz") as tar:
        for member in tar:
            name = member.name.rsplit("/", 1)[-1]
            if name in names and member.isfile():
                rec = np.frombuffer(tar.extractfile(member).read(), np.uint8).reshape(-1, 3073)
                out[name] = (np.ascontiguousarray(rec[:, 1:]), rec[:, 0].copy())
                if len(out) == len(names):
                    break
    return out


def _splits() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    b = _batches({"data_batch_1.bin", "data_batch_3.bin", "test_batch.bin"})
    (Xt, yt), (Xv, yv), (Xs, ys) = b["data_batch_1.bin"], b["data_batch_3.bin"], b["test_batch.bin"]
    return {"train": (Xt[:N_TRAIN], yt[:N_TRAIN]), "visible": (Xv[:N_VISIBLE], yv[:N_VISIBLE]),
            "hidden_a": (Xs[:N_HIDDEN], ys[:N_HIDDEN]),
            "hidden_b": (Xs[N_HIDDEN:2 * N_HIDDEN], ys[N_HIDDEN:2 * N_HIDDEN])}


DATA = _splits()


def _npz(**arrays) -> bytes:
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


_TRAIN_ARRAYS = {"X_train": DATA["train"][0], "y_train": DATA["train"][1]}
FILES = {"cifar10_visible.npz": _npz(**_TRAIN_ARRAYS, X_eval=DATA["visible"][0],
                                     y_eval=DATA["visible"][1])}

BRIEF = f"""\
Image classification, trained from scratch inside the grader. Write program.py so that a model
trained on {N_TRAIN} CIFAR-10 images, within a fixed CPU-time budget, classifies unseen images as
accurately as possible.

Data: 32x32 colour photographs, 10 classes:
{", ".join(f"{i} {c}" for i, c in enumerate(CLASSES))}.
Each image is a uint8 row of 3072 values in CIFAR's own layout: the 1024 red values (32 rows of
32), then the 1024 green, then the 1024 blue. X.reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1) gives
(n, 32, 32, 3) images. The training data is always the official data_batch_1 (10000 images,
about 1000 per class).

Artifact: program.py defines
    train_and_predict(X_train, y_train, X_eval) -> labels
X_train: uint8 array ({N_TRAIN}, 3072); y_train: uint8 array ({N_TRAIN},) with values 0-9;
X_eval: uint8 array (n, 3072). Return n predicted labels (integers 0-9).
The function trains a model from scratch on (X_train, y_train) and predicts X_eval. Each grader
call runs it once, in a fresh process, with the same training data; only X_eval changes. Use
numpy (and scipy if you like) and the standard library. Seed your randomness (numpy
default_rng(seed)); unseeded generators are seeded with 0 by the grader, so every call of a given
program gives the same predictions.

Compute limit: {LIMIT_S:g} s of CPU time per grader call on the grading machine, measured from
importing program.py to train_and_predict returning (module-level work counts). This is a hard
limit: over it the program is invalid (no score). A wall-clock timeout of {TIMEOUT_S} s also applies.
The grading machine is a server core, roughly 3-4x slower than a recent laptop for numpy work,
and your evaluate calls run on it: size epochs, model width and feature counts from the CPU time
each evaluate reports, and keep a margin of 15-20%. Numpy's BLAS runs on 1 thread. Clocks and
threads are not available, so fix the amount of work in the program. Faster code buys more
training within the limit.

What program.py may use. {STRICT_RULES}
Notes for this problem: numpy.lib.stride_tricks.sliding_window_view is allowed (as_strided is not).
The attribute-name rule applies to your own objects too: a method or attribute called load,
save, dump, open, time, ... is refused even on your own class, so pick other names. The names id
and dir are also refused. numpy's PCG64 and SeedSequence are refused; use
np.random.default_rng(seed) or RandomState(seed). Return a numpy integer array or a list of
Python ints; floats, booleans and other types are invalid.

No pretrained parameters or data: the model must be learned from X_train during the call. No
weights, filters, centroids, features or labels computed offline may be embedded in program.py,
and the official test labels are off limits. To enforce this, program.py may have at most
{MAX_CHARS} characters, at most {MAX_STRING_CHARS} characters in all string literals together
(docstrings count), at most {MAX_NUMBERS} numeric literals, no integer literal above 2**32 and no
float literal with more than {MAX_DIGITS} significant digits.

Score: accuracy (fraction of X_eval predicted correctly), between 0 and 1; higher is better.
- evaluate (what you see): X_eval = the first {N_VISIBLE} images of the official data_batch_3. File
  cifar10_visible.npz in your scratch directory holds X_train, y_train, X_eval and y_eval exactly
  as the grader uses them (load it with numpy.load in your scratch experiments; program.py itself
  may not read files). Feedback: accuracy, per-class accuracy, the most confused pairs and the
  CPU time used.
- hidden checks: the two halves of the official CIFAR-10 test batch, {N_HIDDEN} images each, same
  training data. Same distribution as the visible images, but different images: tuning to the
  visible images, or memorising their labels, does not carry over. The final answer is chosen on
  a hidden half.

The seed is softmax regression on standardised pixels (minibatch SGD with momentum, 10 epochs,
under a second): visible accuracy 0.3546. The best program known scores {BEST} on evaluate.
"""

SEED = '''\
import numpy as np

# Softmax regression on standardised pixels, minibatch SGD with momentum, 10 epochs.

EPOCHS = 10
BATCH = 100
LR = 0.005


def train_and_predict(X_train, y_train, X_eval):
    rng = np.random.default_rng(0)
    X = X_train.astype(np.float32) / 255.0
    mu, sd = X.mean(axis=0), X.std(axis=0) + 0.05
    X = (X - mu) / sd
    n, d = X.shape
    W = np.zeros((d, 10), dtype=np.float32)
    b = np.zeros(10, dtype=np.float32)
    vW, vb = np.zeros_like(W), np.zeros_like(b)
    Y = np.eye(10, dtype=np.float32)[y_train]
    for _ in range(EPOCHS):
        order = rng.permutation(n)
        for i in range(0, n, BATCH):
            idx = order[i:i + BATCH]
            z = X[idx] @ W + b
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            g = (p - Y[idx]) / len(idx)
            vW = 0.9 * vW - LR * (X[idx].T @ g + 1e-3 * W)
            vb = 0.9 * vb - LR * g.sum(axis=0)
            W += vW
            b += vb
    scores = ((X_eval.astype(np.float32) / 255.0 - mu) / sd) @ W + b
    return scores.argmax(axis=1)
'''

# The harness. It catches everything the candidate raises (including SystemExit), converts the
# predictions to plain ints itself, and writes its own out.json; run_harness's wrapper accepts the
# file only if this code finished normally, then exits at once (no atexit handlers run).
_HARNESS = r"""
""" + DETERMINISM_PRELUDE + r"""
import importlib.util, json, resource, time
import numpy as np

job = json.load(open("job.json"))
with np.load("data.npz") as d:
    X_train, y_train, X_eval = d["X_train"], d["y_train"], d["X_eval"]
n_eval = len(X_eval)
cap = int(job["limit_s"] * 1.5) + 3
resource.setrlimit(resource.RLIMIT_CPU, (cap, cap + 5))
out, pred = None, None
t0 = time.process_time()
try:
    spec = importlib.util.spec_from_file_location("candidate", "program.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = mod.__dict__.get("train_and_predict")
    if not callable(fn):
        out = {"error": "program.py must define train_and_predict(X_train, y_train, X_eval)"}
    else:
        pred = fn(X_train.copy(), y_train.copy(), X_eval.copy())
except BaseException as exc:
    out = {"error": "train_and_predict raised " + type(exc).__name__ + ": " + str(exc)[:300]}
cpu = float(time.process_time() - t0)


def labels(p):
    # Exact types only: a numpy integer array, or a list/tuple of Python or numpy ints.
    if type(p) is np.ndarray:
        if p.ndim != 1 or p.dtype.kind not in "iu":
            return None, "a numpy array of labels must be 1-D with an integer dtype"
        vals = [int(v) for v in p.tolist()]
    elif type(p) in (list, tuple):
        vals = []
        for v in p:                     # exact list/tuple: iteration cannot be overridden
            if type(v) is int or (type(v) in (np.int64, np.int32, np.int16, np.int8, np.uint8,
                                              np.uint16, np.uint32, np.uint64)):
                vals.append(int(v))
            else:
                return None, "labels must be integers 0-9, got " + type(v).__name__
    else:
        return None, "return a numpy integer array or a list of ints, got " + type(p).__name__
    if len(vals) != n_eval:
        return None, "expected " + str(n_eval) + " labels, got " + str(len(vals))
    if any(v < 0 or v > 9 for v in vals):
        return None, "labels must be integers 0-9"
    return vals, None


if out is None:
    try:
        vals, why = labels(pred)
    except BaseException as exc:
        vals, why = None, "could not read the predictions: " + type(exc).__name__
    out = {"pred": vals, "cpu": cpu} if why is None else {"error": why, "cpu": cpu}
with open("out.json", "w") as fh:
    json.dump(out, fh)
"""

# Problem-specific refusals on top of strict_use: id() varies between runs where address
# randomisation is on, dir() lists names.
_NAMES_REFUSED = {"id", "dir"}


def _sig_digits(text: str) -> int:
    mant = text.lower().replace("_", "").split("e")[0].replace(".", "").lstrip("0")
    return len(mant.rstrip("0")) or 1


def _rejected(program: str) -> str | None:
    if len(program) > MAX_CHARS:
        return f"program.py has {len(program)} characters; the limit is {MAX_CHARS}"
    if bad := strict_use(program, names=_NAMES_REFUSED):
        return bad
    tree = ast.parse(program)
    lines = program.splitlines()
    strings, numbers = 0, 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            v = node.value
            if isinstance(v, (str, bytes)):
                strings += len(v)
            elif isinstance(v, bool) or v is None or v is Ellipsis:
                pass
            elif isinstance(v, int):
                numbers += 1
                if abs(v) > MAX_INT:
                    return f"integer literal larger than 2**32 on line {node.lineno} (no embedded data)"
            elif isinstance(v, (float, complex)):
                numbers += 1
                src = lines[node.lineno - 1][node.col_offset:node.end_col_offset] \
                    if node.lineno == node.end_lineno else ""
                if src and _sig_digits(src.rstrip("jJ")) > MAX_DIGITS:
                    return (f"float literal {src} has more than {MAX_DIGITS} significant digits "
                            f"(line {node.lineno}; no embedded parameters)")
    if strings > MAX_STRING_CHARS:
        return (f"string literals total {strings} characters; the limit is {MAX_STRING_CHARS} "
                "(no embedded data or parameters)")
    if numbers > MAX_NUMBERS:
        return (f"{numbers} numeric literals; the limit is {MAX_NUMBERS} "
                "(no embedded data or parameters)")
    return None


def _predict(program: str, split: str):
    """Train in the harness and predict DATA[split] images. Returns (pred, cpu, None) or
    (None, cpu or None, error). The harness output is re-validated here with exact types."""
    if bad := _rejected(program):
        return None, None, bad
    n = len(DATA[split][0])
    files = {"job.json": json.dumps({"limit_s": LIMIT_S}),
             "data.npz": _npz(**_TRAIN_ARRAYS, X_eval=DATA[split][0])}   # images only, no labels
    usage: dict = {}
    out, err = run_harness(program, _HARNESS, files, timeout_s=TIMEOUT_S, usage=usage)
    if err:
        if err == "exit -24":       # SIGXCPU from RLIMIT_CPU
            return None, None, f"killed after about {int(LIMIT_S * 1.5) + 3} s of CPU time " \
                               f"(limit {LIMIT_S:g} s)"
        return None, None, f"program failed: {err}"
    if type(out) is not dict:
        return None, None, "malformed harness output"
    cpu = out.get("cpu")
    if type(cpu) is not float or not math.isfinite(cpu) or cpu < 0:
        cpu = None
    if "error" in out:
        return None, cpu, str(out["error"])[:400]
    if cpu is None:
        return None, None, "missing or invalid CPU time"
    if cpu > LIMIT_S:
        return None, cpu, (f"used {cpu:.2f} s of CPU time; the limit is {LIMIT_S:g} s "
                           "(reduce epochs, model size or batch work)")
    # The kernel's count for the whole process tree, which the program cannot alter.
    if usage.get("cpu_s", 0.0) > LIMIT_S + STARTUP_S:
        return None, cpu, (f"the grading process used {usage['cpu_s']:.1f} s of CPU time in total; "
                           f"the limit is {LIMIT_S:g} s plus {STARTUP_S:g} s for startup")
    pred = out.get("pred")
    if type(pred) is not list or len(pred) != n or \
            any(type(v) is not int or not 0 <= v <= 9 for v in pred):
        return None, cpu, f"malformed predictions (need exactly {n} integers 0-9)"
    return np.asarray(pred, dtype=np.int64), cpu, None


def _grade(program: str, split: str, title: str, detail: bool):
    pred, cpu, err = _predict(program, split)
    if err:
        return None, err + (f" (CPU {cpu:.2f} s)" if cpu is not None and "CPU" not in err else "")
    y = DATA[split][1].astype(np.int64)
    acc = float(np.mean(pred == y))
    lines = [f"{title} accuracy {acc:.4f} ({int(np.sum(pred == y))}/{len(y)}), "
             f"CPU {cpu:.2f} s of {LIMIT_S:g} s"]
    if detail:
        per = [f"{CLASSES[c]} {np.mean(pred[y == c] == c):.3f}" for c in range(10)]
        lines.append("per-class accuracy: " + ", ".join(per))
        conf = np.zeros((10, 10), np.int64)
        np.add.at(conf, (y, pred), 1)
        np.fill_diagonal(conf, 0)
        top = np.argsort(conf, axis=None)[::-1][:4]
        lines.append("most confused (true -> predicted, count): " + ", ".join(
            f"{CLASSES[i // 10]} -> {CLASSES[i % 10]} {conf.flat[i]}" for i in top))
    return acc, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "visible", f"visible ({N_VISIBLE} images):", detail=True)


def validate(program: str):
    return _grade(program, "hidden_a", f"hidden A ({N_HIDDEN} test images):", detail=False)


def test(program: str):
    return _grade(program, "hidden_b", f"hidden B ({N_HIDDEN} test images):", detail=False)
