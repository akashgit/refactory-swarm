"""Benchmark: train a Fashion-MNIST classifier from scratch in numpy, inside the grader, under a
CPU-time limit.

    swarm check benchmarks/fmnist_numpy.py

Task: program.py defines train_and_predict(X_train, y_train, X_eval) -> labels. Every grader call
runs it in a fresh subprocess on the same 10,000 training images, with one BLAS thread, no clocks
and no threads, so the amount of training is fixed by the program, not by the machine's load.
Score = accuracy on X_eval. The search is over models, training schedules and implementation
speed (a faster implementation buys more epochs inside the limit).

Data: Fashion-MNIST (Xiao, Rasul and Vollgraf 2017, MIT license), the official raw files from
github.com/zalandoresearch/fashion-mnist at commit b2617bb6d3ffa2e429640350f613e3291e10b141
(data/fashion/*.gz), downloaded at first use with pinned SHA-256 and never stored in this repo.

Splits (fixed, by position in the official files):
- training data for every grader: official train images 0-9999 (+ labels);
- evaluate (visible): official train images 10000-14999. These images and their labels are
  given to agents as FILES (fmnist_visible.npz) together with the training data;
- validate (hidden A): official test images 0-4999;
- test (hidden B): official test images 5000-9999.
The harness subprocess gets the training images and labels and the images of the split being
graded. Hidden labels never leave this process, and the test images never appear in FILES.
Deviation from the 2k-per-split plan: 5k per split, which cuts the standard error of an accuracy
from about 0.0075 to 0.0046 at no real cost (prediction is cheap next to training).

Compute: CPU time (time.process_time of the harness process, all threads) from importing
program.py to train_and_predict returning, at most LIMIT_S on the grading machine. RLIMIT_CPU kills
a program well past it and TIMEOUT_S is the wall-clock backstop. Over the limit means invalid (no
score). CPU time rather than wall time, so that validity does not depend on how busy the machine
is. The determinism prelude seeds unseeded random/numpy generators, PYTHONHASHSEED is fixed, and
VECLIB_MAXIMUM_THREADS / OPENBLAS_NUM_THREADS / OMP_NUM_THREADS = 1, so a given program gives
identical predictions on every call on a given machine.

Calibration. Runs and grading happen on a remote x86 server, about 2.4x slower per thread than
the Apple M4 Max laptop used here for general code. For numpy training it is worse: single-thread
sgemm on the laptop runs on Apple's matrix unit at about 1.7 TFLOPS, while a server core does
about 0.1-0.15 TFLOPS. Proxy used here: OpenBLAS forced onto plain NEON kernels on the laptop
(OPENBLAS_CORETYPE=NEOVERSEN1, 105 GFLOPS). Under it the reference took 12.5 s instead of 4.4 s
and the MLP 4.5 s instead of 1.6 s. Estimated server time = 2.4 x (laptop non-BLAS time) + proxy
BLAS time / 1.2, about 3.5-4x the laptop time. So: REFERENCE about 4.4 s CPU here, about 15-17 s
there; LIMIT_S = 20 s of CPU on the grading machine; TIMEOUT_S = 60 s wall (more than 3x the
reference's 5 s wall here, and above LIMIT_S under load). On this laptop the limit is about 4x
looser than on the server; agents size their programs from the CPU time evaluate reports. Scores
move only by float rounding between BLAS libraries (about 0.001).

Verdict (numbers in tests/test_bench_fmnist_numpy.py): NOT SUITABLE as calibrated. Within about
15 s per call on the server, a basic 3-epoch CNN (conv 5x5 + max-pool + dense, no augmentation)
scores 0.8722 on evaluate, against 0.8752 for the best program found (BEST). That closes about 0.9
of the gap from the seed. Only a one-hidden-layer MLP first attempt leaves real headroom (about
0.4 of the gap closed). With 3x the compute (about 45 s per call there) the reference reached
0.8836 and the basic CNN still closed 0.6-0.7. With 10k training images the ceiling of small
numpy CNNs is near 0.89, so the useful range is narrow.

Gaming: programs are checked with kit.strict_use (allowlist; BRIEF states kit.STRICT_RULES) plus
the names id and dir; the harness converts predictions with exact types and the parent re-validates
them (same code as cifar10_numpy). Programs may not carry
pretrained parameters: total characters in string literals, the number of numeric literals and
the size of each literal are capped, so weights trained offline cannot be embedded at a useful
size. Hidden labels are not reachable from the harness. Residual risk: the official test labels
are public, so an agent with internet access could in principle download and embed them in a
compact form; the brief forbids it and hidden accuracy far above what 10k training images allow
(> 0.93) would flag it. strict_use is defence in depth; run_harness adds process isolation.
"""

from __future__ import annotations

import ast
import gzip
import io
import json

import numpy as np

import math

from swarm.problems.kit import (DETERMINISM_PRELUDE, STRICT_RULES, cached_download, run_harness,
                                strict_use)

NAME = "fmnist_numpy"
LIMIT_S = 20.0             # CPU seconds on the grading machine for import + train_and_predict
TIMEOUT_S = 60             # wall-clock backstop per grader call
MAX_CHARS = 20_000
MAX_STRING_CHARS = 2_000   # total characters inside all string/bytes literals (docstrings count)
MAX_NUMBERS = 500          # numeric literals in the program
MAX_INT = 2 ** 32          # largest integer literal
MAX_DIGITS = 8             # significant digits allowed in a float literal
BEST = 0.8752              # REFERENCE under evaluate (tests/test_bench_fmnist_numpy.py)
SCALE = "linear"

_COMMIT = "b2617bb6d3ffa2e429640350f613e3291e10b141"
_URL = f"https://raw.githubusercontent.com/zalandoresearch/fashion-mnist/{_COMMIT}/data/fashion/"
_SHA256 = {
    "train-images-idx3-ubyte": "3aede38d61863908ad78613f6a32ed271626dd12800ba2636569512369268a84",
    "train-labels-idx1-ubyte": "a04f17134ac03560a47e3764e11b92fc97de4d1bfaf8ba1a3aa29af54cc90845",
    "t10k-images-idx3-ubyte": "346e55b948d973a97e58d2351dde16a484bd415d4595297633bb08f03db6a073",
    "t10k-labels-idx1-ubyte": "67da17c76eaffca5446c3361aaab5c3cd6d1c2608764d35dfb1850b086bf8dd5",
}
CLASSES = ["T-shirt/top", "Trouser", "Pullover", "Dress", "Coat", "Sandal", "Shirt", "Sneaker",
           "Bag", "Ankle boot"]
N_TRAIN, N_VISIBLE, N_HIDDEN = 10_000, 5_000, 5_000


def _idx(name: str) -> np.ndarray:
    raw = gzip.decompress(cached_download(_URL + name + ".gz", _SHA256[name],
                                          f"fashion-mnist/{name}.gz").read_bytes())
    if "images" in name:
        return np.frombuffer(raw, np.uint8, offset=16).reshape(-1, 784)
    return np.frombuffer(raw, np.uint8, offset=8)


def _splits() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    Xt, yt = _idx("train-images-idx3-ubyte"), _idx("train-labels-idx1-ubyte")
    Xs, ys = _idx("t10k-images-idx3-ubyte"), _idx("t10k-labels-idx1-ubyte")
    a, b = N_TRAIN, N_TRAIN + N_VISIBLE
    return {"train": (Xt[:a], yt[:a]), "visible": (Xt[a:b], yt[a:b]),
            "hidden_a": (Xs[:N_HIDDEN], ys[:N_HIDDEN]),
            "hidden_b": (Xs[N_HIDDEN:2 * N_HIDDEN], ys[N_HIDDEN:2 * N_HIDDEN])}


DATA = _splits()


def _npz(**arrays) -> bytes:
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


_TRAIN_ARRAYS = {"X_train": DATA["train"][0], "y_train": DATA["train"][1]}
_buf = io.BytesIO()
np.savez_compressed(_buf, **_TRAIN_ARRAYS, X_eval=DATA["visible"][0], y_eval=DATA["visible"][1])
FILES = {"fmnist_visible.npz": _buf.getvalue()}

BRIEF = f"""\
Image classification, trained from scratch inside the grader. Write program.py so that a model
trained on {N_TRAIN} Fashion-MNIST images, within a fixed CPU-time budget, classifies unseen images
as accurately as possible.

Data: 28x28 grey-scale images of clothing, 10 classes:
{", ".join(f"{i} {c}" for i, c in enumerate(CLASSES))}.
Images are uint8 arrays flattened row by row to 784 values (0 = background, 255 = full ink).
The training data is always the first {N_TRAIN} images of the official Fashion-MNIST training set
(about 1000 per class).

Artifact: program.py defines
    train_and_predict(X_train, y_train, X_eval) -> labels
X_train: uint8 array ({N_TRAIN}, 784); y_train: uint8 array ({N_TRAIN},) with values 0-9;
X_eval: uint8 array (n, 784). Return n predicted labels (integers 0-9).
The function trains a model from scratch on (X_train, y_train) and predicts X_eval. Each grader
call runs it once, in a fresh process, with the same training data; only X_eval changes. Use
numpy (and scipy if you like) and the standard library. Seed your randomness (numpy
default_rng(seed)); unseeded generators are seeded with 0 by the grader, so every call of a given
program gives the same predictions.

Compute limit: {LIMIT_S:g} s of CPU time per grader call on the grading machine, measured from
importing program.py to train_and_predict returning (module-level work counts). This is a hard
limit: over it the program is invalid (no score). A wall-clock timeout of {TIMEOUT_S} s also applies.
The grading machine is a server core, roughly 3-4x slower than a recent laptop for numpy
training, and your evaluate calls run on it: size epochs, batch counts and model width from the
CPU time each evaluate reports, and keep a margin of 15-20%. Numpy's BLAS runs on 1 thread.
Clocks and threads are not available, so fix the amount of work in the program. Faster code
buys more training within the limit.

What program.py may use. {STRICT_RULES}
Notes for this problem: numpy.lib.stride_tricks (sliding_window_view, as_strided) is allowed.
The attribute-name rule applies to your own objects too: a method or attribute called load,
save, dump, open, time, ... is refused even on your own class, so pick other names. The names id
and dir are also refused. numpy's PCG64 and SeedSequence are refused; use
np.random.default_rng(seed) or RandomState(seed). Return a numpy integer array or a list of
Python ints; floats, booleans and other types are invalid.

No pretrained parameters or data: the model must be learned from X_train during the call. No
weights, features, prototypes or labels computed offline may be embedded in program.py,
and the official test labels are off limits. To enforce this, program.py may have at most
{MAX_CHARS} characters, at most {MAX_STRING_CHARS} characters in all string literals together
(docstrings count), at most {MAX_NUMBERS} numeric literals, no integer literal above 2**32 and no
float literal with more than {MAX_DIGITS} significant digits.

Score: accuracy (fraction of X_eval predicted correctly), between 0 and 1; higher is better.
- evaluate (what you see): X_eval = the next {N_VISIBLE} images of the official training set (images
  {N_TRAIN}-{N_TRAIN + N_VISIBLE - 1}). File fmnist_visible.npz in your scratch directory holds X_train,
  y_train, X_eval and y_eval exactly as the grader uses them (load it with numpy.load in your
  scratch experiments; program.py itself may not read files). Feedback: accuracy, per-class
  accuracy, the most confused pairs and the CPU time used.
- hidden checks: two disjoint halves of the official Fashion-MNIST test set, {N_HIDDEN} images each,
  same training data. They come from the same distribution as the visible images, but they are
  different images: tuning to the visible images, or memorising their labels, does not carry
  over. Accuracies on the hidden halves are typically 0.005-0.015 below the visible one. The
  final answer is chosen on a hidden half.

The seed is softmax regression on standardised pixels (minibatch SGD with momentum, 10 epochs,
well under a second): visible accuracy 0.8422. The best program known scores {BEST} on evaluate.
"""

SEED = '''\
import numpy as np

# Softmax regression on standardised pixels, minibatch SGD with momentum, 10 epochs.

EPOCHS = 10
BATCH = 100
LR = 0.01


def train_and_predict(X_train, y_train, X_eval):
    rng = np.random.default_rng(0)
    X = X_train.astype(np.float32) / 255.0
    mu, sd = X.mean(axis=0), X.std(axis=0) + 0.1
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
            vW = 0.9 * vW - LR * (X[idx].T @ g + 1e-4 * W)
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
    out, err = run_harness(program, _HARNESS, files, timeout_s=TIMEOUT_S)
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
