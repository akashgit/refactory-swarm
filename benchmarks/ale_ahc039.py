"""ALE-Bench AHC039 "Purse Seine Fishing" as a Swarm Refactory problem file.

    uv run swarm check benchmarks/ale_ahc039.py
    uv run swarm run --problem benchmarks/ale_ahc039.py --mock --budget 1 --name plumbing

Problem: AtCoder Heuristic Contest 039 (AtCoder Inc., 2024-11-10, 4-hour contest), one of the ten
problems in ALE-Bench's lite set (SakanaAI, arXiv 2506.09050). There are 5000 mackerels and 5000
sardines on a 100000 x 100000 plane; output an axis-parallel simple polygon (<= 1000 vertices,
perimeter <= 400000) and score max(0, mackerels inside - sardines inside + 1) per test case.

Data. The ALE-Bench problem archive (Hugging Face dataset SakanaAI/ALE-Bench, revision pinned
below, CC BY-ND 4.0) is downloaded unmodified on first use with `cached_download` and read for the
official seed lists (data.json) and the final standings (standings_scores.csv, performance.csv).
The archive ships no input files: the inputs are produced from the seeds by AtCoder's Rust
generator. `_gen` below is an exact Python port of that generator (rand_chacha 0.3.1 ChaCha20 seeded
via rand_core 0.6 `seed_from_u64`, rand 0.8.5 integer/float/weighted sampling, rand_distr 0.4.3
ziggurat StandardNormal). It reproduces all 100 inputs in AtCoder's official tools archive
(seeds 0-99) byte for byte (checked once by hand; the tests re-check seeds 0, 1 and 99 against
pinned hashes of those files). The AtCoder archive is not needed at runtime.

Splits (all disjoint):
    evaluate  15 visible cases = ALE-Bench public seeds 0-14 (= AtCoder's tools in/0000-0014);
              their inputs are given to the agents as FILES in_0000.txt ... in_0014.txt.
    validate  15 hidden cases = the first 15 of the contest's 150 private seeds (data.json order).
    test      15 hidden cases = the next 15 private seeds (positions 15-29).
Hidden inputs are generated in memory; only the cases being graded are written, into the temporary
directory of that grading call.

Grading. Each split runs the candidate once, in a separate isolated Python process
(`run_harness`), calling `solve(input_text) -> output_text` per case. Per-case limit: 3.0 s of CPU
time (time.process_time of the solve call, interrupted at 3.5 s). The contest allowed 2 s for
compiled C++; Python is one to two orders of magnitude slower, so this is a much smaller search
budget than contestants had; 15 cases x 3 s keeps a grading call under ~50 s on one core (a
candidate using 2.6 s per case takes 39 s per evaluate call). The output is checked as AtCoder's
tools/src/lib.rs does (parse ranges, axis-parallel edges, fold-backs, non-adjacent edges touching,
perimeter; fish on the boundary count as inside); tests cross-check the vectorised inside test
against a line-by-line port. Deviations from the contest: an invalid output, crash or time-out
scores 0 for that case instead of failing the whole submission, and an empty output is an error
rather than score 1. Score = mean per-case score; None if no case is valid.

BEST = 3780.0 = the contest winner's total (566997, ALE-Bench standings_scores.csv, rank 1) / 150
cases, i.e. a mean per case over all 150 private cases, with C++ and 2 s per case. Our splits are
15-case subsets, so it is a distributional reference, not a per-case one.

Measured on an Apple-silicon laptop (mean score, visible / validate split):
    seed: best square of a fixed 10 x 10 grid                        523.5 /  564.3  (test 507.8)
    best perimeter-feasible rectangle on a 50 x 50 grid              2193.5 / 1845.1
    that rectangle + 0.6 s of grid simulated annealing              3468.0 /    -
    that rectangle + 2.6 s of grid simulated annealing (STRONG)     3638.3 / 3508.8
Headroom caveat: a plain 50 x 50 grid SA, about 150 lines, already reaches 0.93-0.96 of BEST (gap
closure from the seed g = 0.92-0.96). Rectangle-only attempts sit near g = 0.4-0.5. What is left
above a plain SA (finer or adaptive grids, multi-scale moves, using the 1000 vertices) is a narrow
band, so this problem separates "no search" from "search" much more clearly than it separates
good searches.

Determinism. Inputs and the scorer are deterministic. Candidates are time-limited searches whose
result depends on how many iterations fit in the budget. Budgeting by CPU time removes most of the
dependence on machine load, but not CPU speed. On this laptop, re-scoring STRONG (the test file's
solution with BUDGET = 2.6 s per case) 5 times on the visible split gave 3604.5, 3604.9, 3640.9,
3595.3, 3589.3: mean 3607.0, sd 20.1 (an earlier single run: 3638.3). The two clusters probably come from the OS putting the harness on
a performance or an efficiency core. On a loaded machine expect at least this much spread.
"""

from __future__ import annotations

import ast
import bisect
import csv
import functools
import io
import json
import math
import re
import struct
import zipfile

import numpy as np

from swarm.problems.kit import IO_MODULES, IO_NAMES, banned_use, cached_download, run_harness

NAME = "ale_ahc039"
TIMEOUT_S = 60
LIMIT_S = 3.0          # CPU seconds per solve() call
N_CASES = 15           # cases per split
CONTEST_CASES = 150

# 566997 / 150: AHC039 rank 1 total, ALE-Bench ahc039/standings_scores.csv (rev below).
BEST = 3780.0

ALE_REV = "0f426173b4e4e73b09b2b3631ae0490f66b75f99"
ZIP_URL = f"https://huggingface.co/datasets/SakanaAI/ALE-Bench/resolve/{ALE_REV}/ahc039.zip"
ZIP_SHA256 = "34d478f166334d6c8a0f7e0d03f6b5c17c557eeff9f163d5510ecc8605a9f3cd"

N_FISH, D, MAX_VERTS, MAX_LEN = 5000, 100000, 1000, 400000


# --------------------------------------------------------------------------- ALE-Bench data

@functools.lru_cache(maxsize=1)
def _archive() -> dict:
    path = cached_download(ZIP_URL, ZIP_SHA256, "ale_bench/ahc039.zip")
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read("ahc039//data.json"))
        standings = [int(r["score"]) for r in
                     csv.DictReader(io.StringIO(z.read("ahc039//standings_scores.csv").decode()))]
        perf = [int(r["performance"]) for r in
                csv.DictReader(io.StringIO(z.read("ahc039//performance.csv").decode()))]
    return {"seeds": meta["seeds"], "standings": standings, "performance": perf}


def _splits() -> dict[str, list[int]]:
    seeds = _archive()["seeds"]
    public, private = seeds["public"], seeds["private"]
    return {"visible": public[:N_CASES], "validate": private[:N_CASES],
            "test": private[N_CASES:2 * N_CASES]}


# --------------------------------------------------------------------------- input generator
# Exact port of AtCoder's ahc039 tools/src/lib.rs gen(seed).

_M64 = (1 << 64) - 1
_ONE_BITS = 0x3FF0000000000000          # exponent bits of 1.0


def _f64(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def _bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


class _ChaCha20:
    """rand_chacha 0.3.1 ChaCha20Rng::seed_from_u64(seed): 20 rounds, 64-bit block counter from 0,
    nonce 0. The output is one stream of u32 words; next_u64 = low word, then high word."""

    def __init__(self, seed: int, chunk: int = 512) -> None:
        key, state = [], seed & _M64          # rand_core 0.6 seed_from_u64: PCG32 fills the key
        for _ in range(8):
            state = (state * 6364136223846793005 + 11634580027462260723) & _M64
            xs = (((state >> 18) ^ state) >> 27) & 0xFFFFFFFF
            rot = state >> 59
            key.append(((xs >> rot) | (xs << ((32 - rot) & 31))) & 0xFFFFFFFF)
        self.key, self.block, self.chunk, self.buf, self.pos = key, 0, chunk, [], 0

    def _refill(self) -> None:
        n = self.chunk
        ctr = np.arange(self.block, self.block + n, dtype=np.uint64)
        s = np.zeros((16, n), dtype=np.uint32)
        s[0:4] = np.array([0x61707865, 0x3320646E, 0x79622D32, 0x6B206574], np.uint32)[:, None]
        s[4:12] = np.array(self.key, np.uint32)[:, None]
        s[12] = (ctr & np.uint64(0xFFFFFFFF)).astype(np.uint32)
        s[13] = (ctr >> np.uint64(32)).astype(np.uint32)
        x = [s[i].copy() for i in range(16)]

        def rotl(v, k):
            return (v << np.uint32(k)) | (v >> np.uint32(32 - k))

        def qr(a, b, c, d):
            x[a] += x[b]; x[d] = rotl(x[d] ^ x[a], 16)
            x[c] += x[d]; x[b] = rotl(x[b] ^ x[c], 12)
            x[a] += x[b]; x[d] = rotl(x[d] ^ x[a], 8)
            x[c] += x[d]; x[b] = rotl(x[b] ^ x[c], 7)

        for _ in range(10):
            qr(0, 4, 8, 12); qr(1, 5, 9, 13); qr(2, 6, 10, 14); qr(3, 7, 11, 15)
            qr(0, 5, 10, 15); qr(1, 6, 11, 12); qr(2, 7, 8, 13); qr(3, 4, 9, 14)
        self.buf = (np.stack(x) + s).T.reshape(-1).tolist()
        self.pos = 0
        self.block += n

    def u32(self) -> int:
        if self.pos >= len(self.buf):
            self._refill()
        self.pos += 1
        return self.buf[self.pos - 1]

    def u64(self) -> int:
        lo = self.u32()
        return lo | (self.u32() << 32)


def _range_i32(rng: _ChaCha20, low: int, high: int) -> int:
    """rand 0.8.5 UniformInt::<i32>::sample_single_inclusive (widening multiply, u32 zone)."""
    span = (high - low + 1) & 0xFFFFFFFF
    zone = ((span << (32 - span.bit_length())) & 0xFFFFFFFF) - 1
    while True:
        m = rng.u32() * span
        if (m & 0xFFFFFFFF) <= zone:
            return low + (m >> 32)


def _std_f64(rng: _ChaCha20) -> float:
    return (rng.u64() >> 11) * (1.0 / (1 << 53))          # rand Standard: [0, 1)


def _open01(rng: _ChaCha20) -> float:
    return _f64((rng.u64() >> 12) | _ONE_BITS) - (1.0 - 2.0 ** -53)


def _zig_tables() -> tuple[float, list[float], list[float]]:
    """rand_distr 0.4.3 ziggurat_tables.rs, regenerated with the crate's own recipe (Doornik's
    ZIGNOR, printed with 18 decimals). Checked against the shipped table: X identical, F identical
    except entry 94, where the crate's value is 1 ulp below this platform's exp()."""
    r, v = 3.6541528853610088, 0.00492867323399
    f = lambda t: math.exp(-t * t / 2.0)  # noqa: E731
    xs = [0.0] * 257
    xs[0], xs[1] = v / f(r), r
    for i in range(2, 256):
        xs[i] = math.sqrt(-2.0 * math.log(v / xs[i - 1] + f(xs[i - 1])))
    fs = [float("%.18f" % f(t)) for t in xs]
    fs[94] = 0.2064054063986793
    return r, [float("%.18f" % t) for t in xs], fs


_ZR, _ZX, _ZF = _zig_tables()


def _std_normal(rng: _ChaCha20) -> float:
    """rand_distr 0.4.3 StandardNormal: symmetric ziggurat."""
    while True:
        bits = rng.u64()
        i = bits & 0xFF
        u = _f64((bits >> 12) | 0x4000000000000000) - 3.0
        x = u * _ZX[i]
        if abs(x) < _ZX[i + 1]:
            return x
        if i == 0:
            xx, yy = 1.0, 0.0
            while -2.0 * yy < xx * xx:
                xx = math.log(_open01(rng)) / _ZR
                yy = math.log(_open01(rng))
            return xx - _ZR if u < 0.0 else _ZR - xx
        if _ZF[i + 1] + (_ZF[i] - _ZF[i + 1]) * _std_f64(rng) < math.exp(-x * x / 2.0):
            return x


def _round_half_away(v: float) -> int:
    t = math.trunc(v)
    if abs(v - t) >= 0.5:
        t += 1 if v > 0 else -1
    return int(t)


def _gen(seed: int) -> str:
    rng = _ChaCha20(seed)
    max_rand = _f64(((1 << 52) - 1) | _ONE_BITS) - 1.0
    ps: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for it in range(2):                                   # mackerels, then sardines
        n = _range_i32(rng, 10, 25)
        ws = [_std_f64(rng) for _ in range(n)]
        cs = [(_range_i32(rng, 20000, 80000), _range_i32(rng, 20000, 80000)) for _ in range(n)]
        sig = [float(_range_i32(rng, 1000, 5000)) for _ in range(n)]
        # choose_weighted -> WeightedIndex: cumulative weights + UniformFloat::new(0, total)
        cum, total = [], ws[0]
        for w in ws[1:]:
            cum.append(total)
            total += w
        scale = total
        while scale * max_rand >= total:
            scale = _f64(_bits(scale) - 1)
        while len(seen) < N_FISH * (1 + it):
            chosen = (_f64((rng.u64() >> 12) | _ONE_BITS) - 1.0) * scale
            i = bisect.bisect_right(cum, chosen)
            (cx, cy), s = cs[i], sig[i]
            bx, by = _std_normal(rng), _std_normal(rng)
            x, y = _round_half_away(cx + s * bx), _round_half_away(cy + s * by)
            if 0 <= x <= D and 0 <= y <= D and (x, y) not in seen:
                seen.add((x, y))
                ps.append((x, y))
    return f"{N_FISH}\n" + "".join(f"{x} {y}\n" for x, y in ps)


@functools.lru_cache(maxsize=None)
def _case(seed: int) -> tuple[str, np.ndarray]:
    text = _gen(seed)
    pts = np.array(text.split()[1:], dtype=np.int64).reshape(-1, 2)
    return text, pts


# --------------------------------------------------------------------------- scorer
# Port of AtCoder's ahc039 tools/src/lib.rs parse_output + compute_score_details.

_INT = re.compile(r"[+-]?\d+")


def _parse(out: str) -> list[tuple[int, int]]:
    tokens = out.split()
    pos, polys = 0, []

    def read(lo, hi):
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError("Unexpected EOF")
        tok = tokens[pos]
        pos += 1
        if not _INT.fullmatch(tok):
            raise ValueError(f"Parse error: {tok[:40]}")
        v = int(tok)
        if not lo <= v <= hi:
            raise ValueError(f"Out of range: {v}")
        return v

    while pos < len(tokens):
        m = read(4, MAX_VERTS)
        polys.append([(read(0, D), read(0, D)) for _ in range(m)])
    if not polys:
        raise ValueError("empty output (no polygon)")
    return polys[-1]


def _score(pts: np.ndarray, out: str) -> tuple[int, dict]:
    poly = _parse(out)
    m = len(poly)
    length = 0
    for i in range(m):
        p, q, r = poly[i], poly[(i + 1) % m], poly[(i + 2) % m]
        if p == q:
            raise ValueError(f"Two consecutive vertices share the same coordinates (vertex {i}).")
        if p[0] == q[0]:
            length += abs(p[1] - q[1])
            if q[0] == r[0] and (p[1] - q[1]) * (r[1] - q[1]) > 0:
                raise ValueError(f"The polygon is self-intersecting (edge {i} folds back).")
        elif p[1] == q[1]:
            length += abs(p[0] - q[0])
            if q[1] == r[1] and (p[0] - q[0]) * (r[0] - q[0]) > 0:
                raise ValueError(f"The polygon is self-intersecting (edge {i} folds back).")
        else:
            raise ValueError(f"The {i}-th edge is not parallel to the axes. ({p} - {q})")
    P = np.array(poly, dtype=np.int64)
    Q = np.roll(P, -1, axis=0)
    x0, x1 = np.minimum(P[:, 0], Q[:, 0]), np.maximum(P[:, 0], Q[:, 0])
    y0, y1 = np.minimum(P[:, 1], Q[:, 1]), np.maximum(P[:, 1], Q[:, 1])
    hit = ((np.maximum(x0[:, None], x0[None, :]) <= np.minimum(x1[:, None], x1[None, :]))
           & (np.maximum(y0[:, None], y0[None, :]) <= np.minimum(y1[:, None], y1[None, :])))
    k = np.arange(m)
    gap = (k[None, :] - k[:, None]) % m
    hit &= (gap >= 2) & (gap <= m - 2)                     # non-adjacent edge pairs
    if hit.any():
        i, j = map(int, np.argwhere(hit)[0])
        raise ValueError(f"The polygon is self-intersecting (edges {i} and {j} touch).")
    if length > MAX_LEN:
        raise ValueError(f"The length is too long: {length}.")
    x, y = pts[:, 0], pts[:, 1]
    on = np.zeros(len(pts), dtype=bool)
    odd = np.zeros(len(pts), dtype=bool)
    for j in range(m):
        box = (x0[j] <= x) & (x <= x1[j])
        on |= box & (y0[j] <= y) & (y <= y1[j])
        if P[j, 1] == Q[j, 1]:
            odd ^= (x0[j] <= x) & (x < x1[j]) & (y < P[j, 1])
    inside = on | odd
    a, b = int(inside[:N_FISH].sum()), int(inside[N_FISH:].sum())
    return max(0, a - b + 1), {"a": a, "b": b, "verts": m, "len": length}


# --------------------------------------------------------------------------- harness

_HARNESS = r"""
import importlib.util, json, signal, time
process_time, perf_counter, dump, load = time.process_time, time.perf_counter, json.dump, json.load
cfg = load(open("cases.json"))
names, limit = cfg["names"], cfg["limit"]
texts = [open(n).read() for n in names]

class _TimeUp(BaseException):
    pass

def _on_prof(signum, frame):
    raise _TimeUp()

signal.signal(signal.SIGPROF, _on_prof)
spec = importlib.util.spec_from_file_location("candidate", "program.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
solve = getattr(mod, "solve", None)
if not callable(solve):
    raise SystemExit("program.py must define solve(input_text: str) -> str")
results = []
for text in texts:
    out, err = None, None
    t0, w0 = process_time(), perf_counter()
    try:
        try:
            signal.setitimer(signal.ITIMER_PROF, limit + 0.5, 0.25)
            out = solve(text)
        finally:
            signal.setitimer(signal.ITIMER_PROF, 0, 0)
    except _TimeUp:
        err = "TLE"
    except Exception as exc:
        err = (type(exc).__name__ + ": " + str(exc))[:300]
    cpu, wall = process_time() - t0, perf_counter() - w0
    if err is None and not isinstance(out, str):
        out, err = None, "solve() must return a str, got " + type(out).__name__
    results.append({"out": out, "cpu": cpu, "wall": wall, "error": err})
with open("out.json", "w") as f:
    dump(results, f)
"""

# numpy/scipy file I/O, on top of the kit's file/process/network bans.
_EXTRA_MODULES = {"scipy.io", "numpy.lib.npyio", "numpy.lib.format", "numpy.ctypeslib"}
_EXTRA_ATTRS = {"load", "loadtxt", "genfromtxt", "fromfile", "memmap", "fromregex", "save",
                "savez", "savez_compressed", "savetxt", "tofile", "DataSource", "open_memmap"}


def _banned(program: str) -> str | None:
    bad = banned_use(program, IO_MODULES | _EXTRA_MODULES, IO_NAMES)
    if bad:
        return bad
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.Attribute) and node.attr in _EXTRA_ATTRS:
            return f"use of .{node.attr} is not allowed (no file access)"
    return None


def _rank(mean: float) -> tuple[int, int]:
    arc = _archive()
    total = mean * CONTEST_CASES
    rank = 1 + sum(1 for s in arc["standings"] if s > total)
    rank = min(rank, len(arc["performance"]))
    return rank, arc["performance"][rank - 1]


def _grade(program: str, split: str):
    bad = _banned(program)
    if bad:
        return None, bad
    seeds = _splits()[split]
    names = [f"in_{k:04d}.txt" for k in range(len(seeds))]
    files: dict[str, str | bytes] = {n: _case(s)[0] for n, s in zip(names, seeds)}
    files["cases.json"] = json.dumps({"names": names, "limit": LIMIT_S})
    res, err = run_harness(program, _HARNESS, files,
                           timeout_s=len(seeds) * (LIMIT_S + 0.5) * 2 + 30)
    if err is not None:
        return None, f"program failed: {err}"
    if not isinstance(res, list) or len(res) != len(seeds):
        return None, "harness returned malformed results"
    rows, errors, scores = [], [], []
    for k, (seed, r) in enumerate(zip(seeds, res)):
        label = f"seed {seed}" if split == "visible" else f"case {k}"
        cpu = float(r.get("cpu", 0.0))
        try:
            if r.get("error"):
                raise ValueError(r["error"])
            if cpu > LIMIT_S:
                raise ValueError(f"TLE ({cpu:.2f} s CPU > {LIMIT_S} s)")
            sc, info = _score(_case(seed)[1], r["out"])
        except ValueError as exc:
            scores.append(0)
            errors.append(f"{label}: {exc}")
            rows.append(f"  {label:>8}  {'0':>5}  invalid  cpu {cpu:.2f}s")
            continue
        scores.append(sc)
        rows.append(f"  {label:>8}  {sc:>5}  mackerel {info['a']:>4}  sardine {info['b']:>4}  "
                    f"verts {info['verts']:>4}  len {info['len']:>6}  cpu {cpu:.2f}s")
    if len(errors) == len(seeds):
        return None, f"no valid case on the {split} split:\n" + "\n".join(errors[:8])
    mean = float(np.mean(scores))
    rank, perf = _rank(mean)
    head = (f"{split}: mean score {mean:.1f} over {len(seeds)} cases ({len(errors)} invalid); "
            f"BEST {BEST} (AHC039 winner's mean per case). Indicative contest equivalent: "
            f"{mean:.0f} x {CONTEST_CASES} cases would rank ~{rank} of "
            f"{len(_archive()['standings'])} (performance ~{perf}), but contestants used C++ "
            f"with 2 s per case and all {CONTEST_CASES} cases.")
    if split != "visible":
        return mean, head + (f"\nerrors: {len(errors)}" if errors else "")
    tail = "\nerrors:\n  " + "\n  ".join(errors[:10]) if errors else ""
    return mean, head + "\nper case (input file in_00XX.txt = seed XX):\n" + "\n".join(rows) + tail


def evaluate(program: str):
    return _grade(program, "visible")


def validate(program: str):
    return _grade(program, "validate")


def test(program: str):
    return _grade(program, "test")


FILES = {f"in_{s:04d}.txt": _case(s)[0] for s in _splits()["visible"]}

BRIEF = f"""\
AtCoder Heuristic Contest 039, "Purse Seine Fishing" (AtCoder Inc.; via ALE-Bench, CC BY-ND 4.0;
original statement: https://atcoder.jp/contests/ahc039/tasks/ahc039_a). Problem in our words:

There are N = 5000 mackerels and N = 5000 sardines at distinct integer points (x, y) with
0 <= x, y <= 100000. Build one polygon that encloses many mackerels and few sardines.
Polygon rules: at most 1000 vertices; integer vertex coordinates in [0, 100000]; every edge parallel
to the x or y axis; total edge length (perimeter) <= 400000; simple: non-adjacent edges share no
point, adjacent edges meet only at their common endpoint, consecutive vertices differ. Consecutive
collinear vertices are allowed. Clockwise or counterclockwise order are both fine. Fish exactly on
the boundary count as inside.
Score of one case: max(0, a - b + 1), a = mackerels inside, b = sardines inside.

Input text: first line N; then 2N lines "x y": the first N are mackerels, the next N sardines.
Output text: a line m (4 <= m <= 1000), then m lines "x y", the vertices in order. If the output
holds several polygons one after another, only the last one is scored.

How inputs are generated (each case independently, for each species): number of clusters
n = rand(10, 25); per cluster a weight w ~ U(0, 1), a centre (rand(20000, 80000), rand(20000,
80000)) and sigma = rand(1000, 5000); each fish picks a cluster with probability proportional to w
and gets (round(normal(cx, sigma)), round(normal(cy, sigma))), redrawn if outside the square or
already taken (by either species). Mackerel and sardine clusters are drawn independently, so
they overlap partially and differently in every case.

## What to write
program.py defines solve(input_text: str) -> str (the input and output text above). Python 3.12
with the standard library, numpy and scipy. No file, process or network access (os, sys, io,
subprocess, open, eval/exec, numpy/scipy file I/O and similar are rejected). Seed any randomness.
Time limit: each solve() call may use {LIMIT_S:g} s of CPU time (time.process_time() of the call;
budget with time.process_time(), not wall clock, to be robust to machine load); a slower call
scores 0 for that case. One core; numpy runs single-threaded.

## Grading
Score = mean per-case score over {N_CASES} visible cases (the contest's public seeds 0-{N_CASES - 1};
their inputs are in your working directory as in_0000.txt ... in_{N_CASES - 1:04d}.txt). An invalid
output, exception or time-out scores 0 for that case. The final answer is also checked on hidden
cases from the contest's private test set, so do not special-case the visible inputs.
Reference points (contest standings, mean per case, C++ with 2 s per case): winner 3780, 10th
place 3560, 50th 2944, median (291st of 583) 1827. The seed program, the best single square of a
fixed 10 x 10 grid, scores about 520.
"""

SEED = '''\
def solve(input_text):
    """Baseline: the best single cell of a fixed 10 x 10 grid (10000 x 10000 squares)."""
    tok = input_text.split()
    n = int(tok[0])
    cnt = [[0] * 10 for _ in range(10)]
    for k in range(2 * n):
        x, y = int(tok[1 + 2 * k]), int(tok[2 + 2 * k])
        cnt[min(x // 10000, 9)][min(y // 10000, 9)] += 1 if k < n else -1
    _, i, j = max((cnt[i][j], i, j) for i in range(10) for j in range(10))
    x0, y0, x1, y1 = 10000 * i, 10000 * j, 10000 * (i + 1), 10000 * (j + 1)
    return f"4\\n{x0} {y0}\\n{x1} {y0}\\n{x1} {y1}\\n{x0} {y1}\\n"
'''
