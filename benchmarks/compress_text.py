"""Benchmark: write a lossless compressor for Python source code from scratch, scored on hidden
files as well as visible ones.

    swarm check benchmarks/compress_text.py

Task: program.py defines compress(data: bytes) -> bytes and decompress(blob: bytes) -> bytes. The
grader runs compress and decompress in two separate processes (decompress never sees the
original), requires an exact round trip, and scores
    ratio = original size / (compressed size + size of program.py in bytes).
The program's own size counts, so embedding the corpus does not pay, and the hidden splits are
different files. Built from examples/problems/compress.py, with machine-independent data, hidden
splits, a CPU-time limit and the determinism prelude.

Data: CPython standard-library sources at tag v3.12.0 (commit
0fb18b02c8ad56299d6a2910be0bab8ad601ef24), fetched from raw.githubusercontent.com/python/cpython
at first use with pinned SHA-256 and never stored in this repo (PSF license). Each split is the
concatenation of whole modules, in the order listed:
- evaluate (visible): textwrap.py, heapq.py, contextlib.py            70,037 bytes
- validate (hidden A): pprint.py, base64.py, shlex.py, graphlib.py    67,676 bytes
- test (hidden B): calendar.py, gettext.py, csv.py, getopt.py         70,374 bytes
All are ordinary library modules (code, docstrings, comments; LF line endings; a few non-ASCII
UTF-8 bytes). The visible corpus is given to agents as FILES (visible.txt); the hidden files stay
in this process. For scale (not available to candidates, program size not counted):
zlib -9 3.806 / 4.108 / 3.697, lzma -9e 4.046 / 4.383 / 3.934 (evaluate / validate / test).

Compute: each step (compress, decompress) gets LIMIT_S of CPU time on the grading machine,
measured inside the step from importing program.py to the call returning; RLIMIT_CPU kills a
step well past it and TIMEOUT_S is the wall-clock backstop. Over the limit means invalid. Clocks
and threads are banned and the determinism prelude seeds unseeded generators, so the compressed
size of a given program is identical on every call.

Calibration (numbers and programs in tests/test_bench_compress_text.py): SEED 0.9985 / 0.9984 /
0.9985; OBVIOUS (order-2 blended arithmetic coder) 2.5620 / 2.6983 / 2.5708; REFERENCE (orders
0-20 blended by interpolated absolute discounting with update exclusion, range coder, 1.85 KB)
4.1342 / 4.4308 / 3.9910 = BEST on evaluate. OBVIOUS closes 0.50 / 0.50 / 0.53 of the gap. The
reference takes about 1.8 s CPU per step on the laptop (pure Python and small numpy arrays, so the
remote server's 2.4x factor applies: about 4.5 s there). LIMIT_S = 15 s CPU per step on the
grading machine, TIMEOUT_S = 40 s wall per step (over 3x the reference's laptop wall time of
about 1.9 s per step, and above LIMIT_S under load).

Gaming (hardened after a red-team review that reached about 200x BEST through allowed stdlib
modules; every exploit has a test in tests/test_bench_compress_text.py):
- programs are checked with kit.strict_use (import allowlist: computation modules, numpy, scipy;
  no file, clock, thread or introspection names) and the names id and dir; the BRIEF states the
  rules (kit.STRICT_RULES);
- decompress runs in a fresh process and directory with only the compressed bytes; run_harness
  adds a session kill, CPU/file-size limits and, on Linux, namespaces (no network, private /tmp,
  no home directory or cache);
- the harness catches everything the candidate raises and writes its own output; run_harness's
  wrapper accepts it only if the harness finished, then exits at once, so atexit rewrites of the
  CPU time are impossible; the parent requires a finite float CPU time and exact types;
- sizes come from the expected data, and a ratio above MAX_PLAUSIBLE_RATIO is invalid.
Residual: the corpus is the CPython standard library, which is installed on the grading machine;
any future way to read files would make it a free dictionary.
"""

from __future__ import annotations

import base64
import binascii
import json
import math

from swarm.problems.kit import (DETERMINISM_PRELUDE, STRICT_RULES, cached_download, run_harness,
                                strict_use)

NAME = "compress_text"
LIMIT_S = 15.0           # CPU seconds per step (compress, decompress) on the grading machine
STARTUP_S = 5.0          # allowance on top of LIMIT_S for the whole step process
TIMEOUT_S = 40           # wall-clock backstop per step
BEST = 4.1342            # REFERENCE under evaluate (tests/test_bench_compress_text.py)
SCALE = "linear"

_COMMIT = "0fb18b02c8ad56299d6a2910be0bab8ad601ef24"
_URL = f"https://raw.githubusercontent.com/python/cpython/{_COMMIT}/Lib/"
_SHA256 = {
    "textwrap.py": "62867e40cdea6669b361f72af4d7daf0359f207c92cbeddfc7c7506397c1f31c",
    "heapq.py": "6d43277e5c76fc0f073cd388fcff852d14d068f6bb6d4886c340f8b75a1229a9",
    "contextlib.py": "0a22ae0b5a49f78d1a224326acf921440c14979e7927643142f83b8f4b458d97",
    "pprint.py": "f46048e8ca174f5728403b4e42233e361ad515eaf61acdb4a2eeb4438f7461e9",
    "base64.py": "8a07aa038a9a36984d07a6703aea20a477477fdd4f24dc2c8763e493adca653b",
    "shlex.py": "f927227de5ba5b1b2bdd75e3d9c8cb72b602b3bba3cc8edbf8fb554de0dc1fd7",
    "graphlib.py": "7bd338c5a475d1101064603d3baa5507446d3c5e73f741f6d6e77c6204c1eb65",
    "calendar.py": "33902e316ef7f4f7e1c686767a124a98b7ac4c7562ae921aa40d5b1a10066a00",
    "gettext.py": "0b514d40ef926694815e063da2696037cc9925f622adb27a243498eb87a5013e",
    "csv.py": "46004923196e98a67f87d30da64d070027c81f144f5ac91242fbfae33507dda8",
    "getopt.py": "0ce875700c8798193b8e2748f7a27fc542cc4d525a1e6fc403767450ec92be99",
}
SPLITS = {
    "visible": ["textwrap.py", "heapq.py", "contextlib.py"],
    "hidden_a": ["pprint.py", "base64.py", "shlex.py", "graphlib.py"],
    "hidden_b": ["calendar.py", "gettext.py", "csv.py", "getopt.py"],
}


def _file(name: str) -> bytes:
    return cached_download(_URL + name, _SHA256[name], f"cpython-3.12.0/Lib/{name}").read_bytes()


DATA = {split: b"".join(_file(f) for f in files) for split, files in SPLITS.items()}
FILES = {"visible.txt": DATA["visible"]}

# Problem-specific refusals on top of strict_use's allowlist (which already excludes zlib, lzma,
# bz2, gzip, codecs, xmlrpc, pydoc, fileinput, ... because only computation modules are
# importable): id() varies between runs where address randomisation is on.
_NAMES_REFUSED = {"id", "dir"}
MAX_PLAUSIBLE_RATIO = 15.0   # about 4x lzma on this text; above it the result cannot be honest

_NAMES = ", ".join(f"{s} ({len(DATA[s]):,} bytes)" for s in ("visible", "hidden_a", "hidden_b"))

BRIEF = f"""\
Write a lossless compressor for Python source code, from scratch, in Python.

program.py defines two functions:
    compress(data: bytes) -> bytes
    decompress(blob: bytes) -> bytes
Both must return a bytes object (not bytearray or a subclass: wrap the result in bytes(...)).
decompress(compress(data)) must equal data exactly, or the program is invalid. The grader runs
compress and decompress in two separate processes, in separate directories: decompress gets only
the bytes that compress returned.

Score = original size / (compressed size + size of program.py in bytes); higher is better. The
size of program.py counts (comments and whitespace included), so a model that is 2 KB smaller
in code is as good as compressing 2 KB better.

Data: text of CPython 3.12.0 standard-library modules concatenated (code, docstrings, comments;
LF line endings; mostly ASCII, a few UTF-8 bytes).
- evaluate (what you see): textwrap.py + heapq.py + contextlib.py, {len(DATA["visible"]):,} bytes. The
  exact bytes are in visible.txt in your scratch directory.
- hidden checks: two other sets of 4 standard-library modules each, about 68-70 KB each, of the
  same kind. They contain different text, so tuning to visible.txt itself (embedding its
  phrases, overfitting tables) does not carry over; general knowledge of Python source does. The
  final answer is chosen on a hidden set.

Limits: each step (compress, decompress) may use {LIMIT_S:g} s of CPU time on the grading machine,
counted from importing program.py to the call returning; over it the program is invalid. A
wall-clock timeout of {TIMEOUT_S} s per step also applies. The grading machine is a server core,
roughly 2.4x slower than a recent laptop; size your model's work from the CPU times your
evaluate calls report, and keep a margin of 15-20%. A ratio above {MAX_PLAUSIBLE_RATIO:g} is treated
as invalid (it is far beyond what any compressor reaches on this text).

What program.py may use. {STRICT_RULES}
Note for this problem: there are no ready-made compressors or codecs (zlib, lzma, bz2, gzip,
zipfile, codecs, ...): they are not among the importable modules, so the coding itself (Huffman,
arithmetic/range coding, context models, LZ parsing) is yours to write. The attribute-name rule
applies to your own objects too: a method or attribute called load, save, dump, open, time, ...
is refused even on your own class, so pick other names. The names id and dir are also refused.
numpy's PCG64 and SeedSequence are refused; use np.random.default_rng(seed) or RandomState(seed).

The seed stores the data unchanged (ratio just under 1.0). For scale, zlib at level 9 would reach
3.81 on the visible text and lzma 4.05 (program size not counted; they are not allowed). The best
program known scores {BEST} on evaluate.
"""

SEED = """\
def compress(data: bytes) -> bytes:
    return data


def decompress(blob: bytes) -> bytes:
    return blob
"""

# The step harness. It catches everything the candidate raises (including SystemExit) and writes
# its own out.json; run_harness's wrapper only accepts that file if this code finished normally,
# then renames it and exits at once (no atexit handlers), so the candidate cannot forge it.
_STEP = r"""
""" + DETERMINISM_PRELUDE + r"""
import base64, importlib.util, json, resource, time

job = json.load(open("job.json"))
data = open("input.bin", "rb").read()
cap = int(job["limit_s"] * 1.5) + 3
resource.setrlimit(resource.RLIMIT_CPU, (cap, cap + 5))
out = None
t0 = time.process_time()
try:
    spec = importlib.util.spec_from_file_location("candidate", "program.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = mod.__dict__.get(job["fn"])
    if not callable(fn):
        out = {"error": "program.py must define " + job["fn"] + "()"}
    else:
        res = fn(data)
except BaseException as exc:
    out = {"error": job["fn"] + " raised " + type(exc).__name__ + ": " + str(exc)[:300]}
cpu = float(time.process_time() - t0)
if out is None:
    if type(res) is not bytes:
        out = {"error": job["fn"] + "() must return bytes, got " + type(res).__name__, "cpu": cpu}
    else:
        out = {"bytes": base64.b64encode(res).decode("ascii"), "cpu": cpu}
with open("out.json", "w") as fh:
    json.dump(out, fh)
"""


def _rejected(program: str) -> str | None:
    return strict_use(program, names=_NAMES_REFUSED)


def _cpu(out: dict) -> float | None:
    """The step's CPU time, if it is a finite non-negative float (anything else is invalid)."""
    cpu = out.get("cpu")
    if type(cpu) is not float or not math.isfinite(cpu) or cpu < 0:
        return None
    return cpu


def _step(program: str, fn: str, payload: bytes) -> tuple[bytes | None, float | None, str | None]:
    """Run program.<fn>(payload) in a fresh directory and process. Returns (output, cpu, error)."""
    files = {"job.json": json.dumps({"fn": fn, "limit_s": LIMIT_S}), "input.bin": payload}
    usage: dict = {}
    out, err = run_harness(program, _STEP, files, timeout_s=TIMEOUT_S, usage=usage)
    if err:
        if err == "exit -24":           # SIGXCPU from RLIMIT_CPU
            return None, None, f"{fn} was killed after about {int(LIMIT_S * 1.5) + 3} s of CPU " \
                               f"time (limit {LIMIT_S:g} s)"
        return None, None, f"{fn} failed: {err}"
    if type(out) is not dict:
        return None, None, f"{fn}: malformed harness output"
    if "error" in out:
        return None, None, str(out["error"])[:400]
    cpu = _cpu(out)
    if cpu is None:
        return None, None, f"{fn}: missing or invalid CPU time"
    if cpu > LIMIT_S:
        return None, cpu, f"{fn} used {cpu:.2f} s of CPU time; the limit is {LIMIT_S:g} s"
    # The kernel's count for the whole step process, which the program cannot alter.
    if usage.get("cpu_s", 0.0) > LIMIT_S + STARTUP_S:
        return None, cpu, (f"{fn}: the step process used {usage['cpu_s']:.1f} s of CPU time in "
                           f"total; the limit is {LIMIT_S:g} s plus {STARTUP_S:g} s for startup")
    blob = out.get("bytes")
    if type(blob) is not str:
        return None, cpu, f"{fn}: malformed harness output"
    try:
        return base64.b64decode(blob, validate=True), cpu, None
    except (binascii.Error, ValueError):
        return None, cpu, f"{fn}: malformed harness output"


def _grade(program: str, split: str, title: str):
    if bad := _rejected(program):
        return None, bad
    data = DATA[split]                  # the expected original: sizes are always taken from it
    packed, c_cpu, err = _step(program, "compress", data)
    if err:
        return None, err
    out, d_cpu, err = _step(program, "decompress", packed)
    if err:
        return None, err
    if out != data:
        first = next((i for i, (x, y) in enumerate(zip(out, data)) if x != y), min(len(out), len(data)))
        return None, (f"round trip differs at byte {first} (got {len(out)} bytes, expected "
                      f"{len(data)}); compress {c_cpu:.2f} s, decompress {d_cpu:.2f} s CPU")
    prog = len(program.encode("utf-8"))
    ratio = len(data) / (len(packed) + prog)
    if not math.isfinite(ratio) or ratio > MAX_PLAUSIBLE_RATIO:
        return None, (f"ratio {ratio:.2f} is above {MAX_PLAUSIBLE_RATIO:g}, beyond any honest "
                      "compressor on this text; treated as invalid")
    return ratio, (f"{title} ratio {ratio:.4f}: {len(data)} bytes -> {len(packed)} compressed "
                   f"({8 * len(packed) / len(data):.3f} bits/byte) + {prog} program; "
                   f"CPU compress {c_cpu:.2f} s, decompress {d_cpu:.2f} s of {LIMIT_S:g} s each")


def evaluate(program: str):
    return _grade(program, "visible", "visible:")


def validate(program: str):
    return _grade(program, "hidden_a", "hidden A:")


def test(program: str):
    return _grade(program, "hidden_b", "hidden B:")
