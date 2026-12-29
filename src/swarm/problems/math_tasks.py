"""Three math discovery tasks from Jia et al., "When Does the Harness Matter for LLM-Driven
Discovery?" (arXiv 2612.36303).

Problem statements, best-known values, scorers and seed constructions follow
`refactory_packages/discovery_math` in Refactory v2 (seeds adapted there from SkyDiscover,
Apache-2.0). The C2 scorer computes the same quantity with numpy instead of a Python double loop.
Scores are fractions of the best known value (higher is better; >1 beats the record).
"""

from __future__ import annotations

import itertools
import json
import math
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .. import sandbox
from ..problem import EvalResult

RUNNER = Path(__file__).with_name("_runner.py")

CIRCLE_PACKING_BEST = 2.6359830849
HEILBRONN_BEST = 0.030936889034895654
C2_BEST = 0.96359

PROGRAM_CONTRACT = """\
## Artifact contract

Your artifact is a single Python 3.12 file `program.py` that defines `main()` and returns the
construction as a dict (described above). It may use the standard library, numpy and scipy only,
must be deterministic (seed any randomness), and must finish within {limit} seconds of wall time
on a laptop CPU (2 threads). No network, no file reads. Hard-coding a numeric construction found
by search is allowed, but code that searches/optimizes is usually what improves scores.
The grader runs `main()`, validates the construction exactly as described, and scores it as a
fraction of the best known value ({best}). A score above 1.0 would beat the best known result.
"""


def _fail(msg: str) -> EvalResult:
    return EvalResult(0.0, False, msg)


# ── Circle packing ──────────────────────────────────────────────────────────

CP_BRIEF = (
    "Construct 26 circles in the unit square [0,1]x[0,1], maximising the sum of radii. Each "
    "circle has centre (x, y) and radius r >= 0, must be contained in the square (x-r >= 0, "
    "x+r <= 1, y-r >= 0, y+r <= 1), and no two circles may overlap (distance between centres "
    ">= sum of radii). Tolerance: 1e-9. The construction is {\"circles\": [[x, y, r], ...]} "
    "(26 rows)."
)
_CP_TOL = 1e-9


def score_circle_packing(data: dict[str, Any]) -> EvalResult:
    circles = data.get("circles")
    if not isinstance(circles, list):
        return _fail("missing circles array")
    if len(circles) != 26:
        return _fail(f"expected 26 circles, got {len(circles)}")
    parsed = []
    for i, entry in enumerate(circles):
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            return _fail(f"circle {i}: expected [x, y, r]")
        try:
            x, y, r = float(entry[0]), float(entry[1]), float(entry[2])
        except (TypeError, ValueError):
            return _fail(f"circle {i}: non-numeric values")
        if not all(math.isfinite(v) for v in (x, y, r)):
            return _fail(f"circle {i}: non-finite value")
        if r < 0:
            return _fail(f"circle {i}: negative radius {r}")
        parsed.append((x, y, r))
    for i, (x, y, r) in enumerate(parsed):
        if x - r < -_CP_TOL or x + r > 1 + _CP_TOL or y - r < -_CP_TOL or y + r > 1 + _CP_TOL:
            return _fail(f"circle {i}: outside unit square")
    for i in range(26):
        for j in range(i + 1, 26):
            x1, y1, r1 = parsed[i]
            x2, y2, r2 = parsed[j]
            dist = math.hypot(x1 - x2, y1 - y2)
            if dist < r1 + r2 - _CP_TOL:
                return _fail(f"circles {i} and {j} overlap (dist={dist:.10f}, sum_r={r1 + r2:.10f})")
    total = sum(r for _, _, r in parsed)
    score = total / CIRCLE_PACKING_BEST
    return EvalResult(score, True, f"sum of radii {total:.10f} ({score:.6f} of best known)",
                      {"objective": total})


CP_SEED = '''\
import numpy as np


def main():
    n = 26
    centers = np.zeros((n, 2))
    centers[0] = [0.5, 0.5]
    for i in range(8):
        angle = 2 * np.pi * i / 8
        centers[i + 1] = [0.5 + 0.3 * np.cos(angle), 0.5 + 0.3 * np.sin(angle)]
    for i in range(16):
        angle = 2 * np.pi * i / 16
        centers[i + 9] = [0.5 + 0.7 * np.cos(angle), 0.5 + 0.7 * np.sin(angle)]
    centers = np.clip(centers, 0.01, 0.99)
    radii = np.ones(n)
    for i in range(n):
        x, y = centers[i]
        radii[i] = min(x, y, 1 - x, 1 - y)
    for i in range(n):
        for j in range(i + 1, n):
            dist = np.sqrt(np.sum((centers[i] - centers[j]) ** 2))
            if radii[i] + radii[j] > dist:
                scale = dist / (radii[i] + radii[j])
                radii[i] *= scale
                radii[j] *= scale
    return {"circles": [[float(centers[i][0]), float(centers[i][1]), float(radii[i])]
                        for i in range(n)]}
'''

# ── Heilbronn (convex region, 13 points) ─────────────────────────────────────

HB_BRIEF = (
    "Place 13 distinct finite planar points with positive convex-hull area. The objective is "
    "the smallest of their C(13,3) = 286 triangle areas divided by the area of their convex "
    "hull (maximise it). Exact rational arithmetic is used on the submitted floating-point "
    "coordinates. The construction is {\"points\": [[x, y], ...]} (13 rows)."
)


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _hull(pts):
    pts = sorted(pts)
    if len(pts) <= 1:
        return list(pts)
    lower: list = []
    for p in pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list = []
    for p in reversed(pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _poly_area(hull):
    area = Fraction(0)
    n = len(hull)
    for i in range(n):
        j = (i + 1) % n
        area += hull[i][0] * hull[j][1] - hull[j][0] * hull[i][1]
    return abs(area) / 2


def _tri_area(p1, p2, p3):
    return abs(p1[0] * (p2[1] - p3[1]) + p2[0] * (p3[1] - p1[1]) + p3[0] * (p1[1] - p2[1])) / 2


def score_heilbronn(data: dict[str, Any]) -> EvalResult:
    points = data.get("points")
    if not isinstance(points, list):
        return _fail("missing points array")
    if len(points) != 13:
        return _fail(f"expected 13 points, got {len(points)}")
    parsed = []
    for i, entry in enumerate(points):
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            return _fail(f"point {i}: expected [x, y]")
        try:
            x, y = float(entry[0]), float(entry[1])
        except (TypeError, ValueError):
            return _fail(f"point {i}: non-numeric values")
        if not (math.isfinite(x) and math.isfinite(y)):
            return _fail(f"point {i}: non-finite coordinate")
        parsed.append((x, y))
    if len(set(parsed)) != len(parsed):
        return _fail("duplicate points")
    fpts = [(Fraction(x), Fraction(y)) for x, y in parsed]
    hull_area = _poly_area(_hull(fpts))
    if hull_area == 0:
        return _fail("zero convex-hull area (collinear points)")
    min_area = min(_tri_area(a, b, c) for a, b, c in itertools.combinations(fpts, 3))
    ratio = float(min_area / hull_area)
    score = ratio / HEILBRONN_BEST
    return EvalResult(score, True, f"min_area/hull_area {ratio:.12f} ({score:.6f} of best known)",
                      {"objective": ratio})


HB_SEED = '''\
import numpy as np


def main():
    rng = np.random.default_rng(seed=42)
    points = rng.random((13, 2))
    return {"points": [[float(p[0]), float(p[1])] for p in points]}
'''

# ── Second autocorrelation inequality (C2) ───────────────────────────────────

C2_BRIEF = (
    "Construct a sampled nonnegative function f to maximise C2(f) = ||f*f||_2^2 / "
    "(||f*f||_1 * ||f*f||_inf), where f*f is the autoconvolution. The construction is "
    "{\"values\": [...], \"length\": N}: the array must be finite, nonempty, match its declared "
    "integer length, and contain no values below -1e-6 (negatives above that are clipped to 0). "
    "The grader rescales values to max 1, computes the discrete autoconvolution "
    "(numpy.convolve(v, v), length 2N-1), and evaluates the norms on the piecewise-linear "
    "interpolant over [0, 1] with zero endpoints: with h = 1/(2N), y = [0, conv..., 0], "
    "L2^2 = sum over segments of h/3*(y1^2 + y1*y2 + y2^2), L1 = sum(|conv|)/(2N), "
    "Linf = max|conv|. Larger N is allowed (keep N <= 200000)."
)


def score_c2(data: dict[str, Any]) -> EvalResult:
    values = data.get("values")
    length = data.get("length")
    if not isinstance(values, list) or not values:
        return _fail("missing or empty values array")
    if not isinstance(length, int) or isinstance(length, bool):
        return _fail("length must be an integer")
    if len(values) != length:
        return _fail(f"length mismatch: declared {length}, actual {len(values)}")
    if length > 200_000:
        return _fail("length above 200000")
    try:
        arr = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return _fail("non-numeric values")
    if not np.all(np.isfinite(arr)):
        return _fail("non-finite values")
    if np.any(arr < -1e-6):
        i = int(np.argmax(arr < -1e-6))
        return _fail(f"value {i}: below -1e-6 ({arr[i]})")
    clipped = np.maximum(arr, 0.0)
    if not np.any(clipped > 0):
        return _fail("all values zero after clipping")
    scaled = clipped / clipped.max()
    conv = np.convolve(scaled, scaled)
    num = len(conv)
    h = 1.0 / (num + 1)
    y = np.concatenate([[0.0], conv, [0.0]])
    y1, y2 = y[:-1], y[1:]
    l2_sq = float(np.sum((h / 3.0) * (y1**2 + y1 * y2 + y2**2)))
    norm_1 = float(np.sum(np.abs(conv)) / (num + 1))
    norm_inf = float(np.max(np.abs(conv)))
    if norm_1 == 0.0 or norm_inf == 0.0:
        return _fail("degenerate norms")
    c2 = l2_sq / (norm_1 * norm_inf)
    if not math.isfinite(c2):
        return _fail("non-finite C2")
    score = c2 / C2_BEST
    return EvalResult(score, True, f"C2 = {c2:.10f} ({score:.6f} of best known), N={length}",
                      {"objective": c2, "length": length})


C2_SEED = '''\
def main():
    n = 50
    return {"values": [1.0] * n, "length": n}
'''


# ── Headroom candidates (iteration 2): C1, C3, Erdős minimum overlap ─────────
# Minimisation problems from AlphaEvolve's mathematical results (Novikov et al. 2025, appendix B;
# Georgiev, Gómez-Serrano, Tao, Wagner 2025), each with a chain of small published improvements,
# i.e. the same family as C2, where search structure mattered on night 1. Constructions are step
# functions on a uniform grid; for step functions of equal width the autoconvolution and the
# cross-correlation are piecewise linear in the shift, so their maxima over the grid are exact.
# Score = best_known / value (higher is better; >1 beats the reference).

C1_BEST = 1.5053  # AlphaEvolve upper bound on C1 (Matolcsi–Vinuesa 2010: 1.50992)
C3_BEST = 1.4557  # AlphaEvolve upper bound on C3 (previous: 1.4581)
ERDOS_BEST = 0.380924  # AlphaEvolve upper bound on Erdős's minimum overlap M (Haugland 2016: 0.380927)
_MAX_STEPS = 100_000


def _steps(data: dict[str, Any], lo: float | None) -> np.ndarray | EvalResult:
    values = data.get("values")
    length = data.get("length")
    if not isinstance(values, list) or not values:
        return _fail("missing or empty values array")
    if not isinstance(length, int) or isinstance(length, bool):
        return _fail("length must be an integer")
    if len(values) != length:
        return _fail(f"length mismatch: declared {length}, actual {len(values)}")
    if length > _MAX_STEPS:
        return _fail(f"length above {_MAX_STEPS}")
    try:
        arr = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return _fail("non-numeric values")
    if arr.ndim != 1 or not np.all(np.isfinite(arr)):
        return _fail("values must be a flat list of finite numbers")
    if lo is not None:
        if np.any(arr < lo - 1e-9):
            i = int(np.argmax(arr < lo - 1e-9))
            return _fail(f"value {i}: below {lo} ({arr[i]})")
        arr = np.maximum(arr, lo)
    return arr


def _autoconv(a: np.ndarray) -> np.ndarray:
    from scipy.signal import convolve

    return convolve(a, a, method="direct" if len(a) <= 20_000 else "fft")


C1_BRIEF = (
    "First autocorrelation inequality. For nonnegative f supported on [-1/4, 1/4], "
    "max_t (f*f)(t) >= C1 (integral of f)^2. Find a step function f that makes the ratio "
    "R(f) = max_t (f*f)(t) / (integral f)^2 as SMALL as possible (an upper bound on C1). The "
    "construction is {\"values\": [h_0, ..., h_{N-1}], \"length\": N}: f equals h_i on the i-th of N "
    "equal steps covering [-1/4, 1/4] (step width dx = 1/(2N)). Values must be finite and >= 0 "
    "(values above -1e-9 are clipped to 0), N <= 100000. The grader computes, exactly for step "
    "functions, R = max_k conv(h, h)[k] * dx / (sum(h) * dx)^2 = 2N * max(conv) / sum(h)^2. "
    f"Score = {C1_BEST} / R (the constant function gives R = 2, score 0.7527)."
)


def score_c1(data: dict[str, Any]) -> EvalResult:
    h = _steps(data, 0.0)
    if isinstance(h, EvalResult):
        return h
    total = float(h.sum())
    if total <= 0:
        return _fail("integral of f is zero")
    n = len(h)
    r = 2.0 * n * float(_autoconv(h).max()) / total**2
    if not math.isfinite(r) or r <= 0:
        return _fail("non-finite ratio")
    score = C1_BEST / r
    return EvalResult(score, True, f"R = {r:.10f} ({score:.6f} of best known {C1_BEST}), N={n}",
                      {"objective": r, "length": n})


C3_BRIEF = (
    "Third autocorrelation inequality. For real-valued (possibly negative) f supported on "
    "[-1/4, 1/4], max_t |(f*f)(t)| >= C3 (integral of f)^2. Find a step function f that makes "
    "R(f) = max_t |(f*f)(t)| / (integral f)^2 as SMALL as possible (an upper bound on C3). The "
    "construction is {\"values\": [h_0, ..., h_{N-1}], \"length\": N}: f equals h_i on the i-th of N "
    "equal steps covering [-1/4, 1/4] (dx = 1/(2N)). Values must be finite (negative allowed), "
    "N <= 100000. The grader computes, exactly for step functions, "
    "R = 2N * max|conv(h, h)| / sum(h)^2. "
    f"Score = {C3_BEST} / R (the constant function gives R = 2, score 0.7279)."
)


def score_c3(data: dict[str, Any]) -> EvalResult:
    h = _steps(data, None)
    if isinstance(h, EvalResult):
        return h
    total = float(h.sum())
    scale = float(np.abs(h).max())
    if scale == 0 or abs(total) <= 1e-12 * scale * len(h):
        return _fail("integral of f is (numerically) zero")
    n = len(h)
    r = 2.0 * n * float(np.abs(_autoconv(h)).max()) / total**2
    if not math.isfinite(r) or r <= 0:
        return _fail("non-finite ratio")
    score = C3_BEST / r
    return EvalResult(score, True, f"R = {r:.10f} ({score:.6f} of best known {C3_BEST}), N={n}",
                      {"objective": r, "length": n})


ERDOS_BRIEF = (
    "Erdős minimum overlap problem (upper bound on the constant M). Find a step function "
    "h: [0, 2] -> [0, 1] with integral of h equal to 1 that makes "
    "C(h) = max_k integral h(x) (1 - h(x + k)) dx as SMALL as possible, where h and 1 - h are "
    "both taken to be zero outside [0, 2]. The construction is "
    "{\"values\": [h_0, ..., h_{N-1}], \"length\": N}: h equals h_i on the i-th of N equal steps "
    "covering [0, 2] (dx = 2/N). Values must lie in [0, 1] (within 1e-9, then clipped), "
    "|sum(h) * dx - 1| <= 1e-6, N <= 100000. The grader computes, exactly for step functions, "
    "C = max(numpy.correlate(h, 1 - h, mode='full')) * dx. "
    f"Score = {ERDOS_BEST} / C (h = 1/2 everywhere gives C = 0.5, score 0.7618)."
)


def score_erdos(data: dict[str, Any]) -> EvalResult:
    h = _steps(data, 0.0)
    if isinstance(h, EvalResult):
        return h
    if np.any(h > 1 + 1e-9):
        i = int(np.argmax(h > 1 + 1e-9))
        return _fail(f"value {i}: above 1 ({h[i]})")
    h = np.minimum(h, 1.0)
    n = len(h)
    dx = 2.0 / n
    integral = float(h.sum()) * dx
    if abs(integral - 1.0) > 1e-6:
        return _fail(f"integral of h is {integral:.10f}, must be 1 within 1e-6")
    from scipy.signal import correlate

    corr = correlate(h, 1.0 - h, mode="full", method="direct" if n <= 20_000 else "fft")
    c = float(corr.max()) * dx
    if not math.isfinite(c) or c <= 0:
        return _fail("non-finite overlap")
    score = ERDOS_BEST / c
    return EvalResult(score, True, f"C = {c:.10f} ({score:.6f} of best known {ERDOS_BEST}), N={n}",
                      {"objective": c, "length": n})


# ── Binary merit factor (iteration 2: a frontier the model has not seen) ──────
# OpenAI's math release (github.com/openai/math, family 076, October 2026, after Opus 5.5's
# training cutoff) proves that the best merit factor at length N tends to infinity, disproving
# Turyn's/Golay's bounded-merit-factor belief. The proof is existential ("no effective convergence
# rate or signing algorithm"), so there is nothing to copy; what the model knows is the old
# picture: Legendre-type constructions plateau near 6.3421 (Jedwab–Katz–Schmidt 2013) and
# stochastic search does better at moderate N. Fixed prime lengths keep the classic constructions
# equally available to every arm. Score = F / 6.3421 (can exceed 1, especially at moderate N).

MF_REF = 6.3421


def _merit_brief(n: int) -> str:
    return (
        f"Binary merit factor at length N = {n}. Find a sequence a_0..a_{{N-1}} with every a_i in "
        "{-1, +1} maximising the merit factor F = N^2 / (2 E), where E = sum over k = 1..N-1 of "
        "C_k^2 and C_k = sum over i of a_i a_{i+k} is the aperiodic autocorrelation. The "
        f"construction is {{\"values\": [a_0, ..., a_{{N-1}}], \"length\": {n}}} with integer entries "
        "-1 or 1 only. The grader computes the C_k exactly in integers. "
        f"Score = F / {MF_REF}, where {MF_REF} is the best asymptotic merit factor of known explicit "
        "constructions; searched sequences can exceed it, so a score above 1 is not a record here "
        "(a uniformly random sequence has F near 1)."
    )


def _score_merit(n: int) -> Callable[[dict[str, Any]], EvalResult]:
    def score(data: dict[str, Any]) -> EvalResult:
        values = data.get("values")
        if data.get("length") != n or not isinstance(values, list) or len(values) != n:
            return _fail(f"need \"length\": {n} and exactly {n} values")
        if any(isinstance(v, bool) or v not in (-1, 1) for v in values):
            return _fail("every value must be the integer -1 or 1")
        a = np.asarray(values, dtype=np.int64)
        c = np.correlate(a, a, mode="full")[n:]  # C_1 .. C_{N-1}, exact in int64
        energy = int(np.dot(c, c))
        if energy == 0:
            return _fail("zero autocorrelation energy")
        f = n * n / (2.0 * energy)
        s = f / MF_REF
        return EvalResult(s, True, f"F = {f:.6f} (E = {energy}), score {s:.6f}",
                          {"objective": f, "energy": energy})
    return score


MERIT_SEED = '''\
import numpy as np


def main():
    n = {n}
    rng = np.random.default_rng(0)
    return {{"values": [int(x) for x in rng.choice([-1, 1], size=n)], "length": n}}
'''


STEP_SEED = '''\
def main():
    n = 600
    return {{"values": [{v}] * n, "length": n}}
'''


# ── Problem class ────────────────────────────────────────────────────────────


class MathProblem:
    artifact_name = "program.py"
    artifact_language = "python"
    scratch_tool = "python"
    has_holdout = False
    eval_timeout_s = 60

    def __init__(self, name: str, brief: str, best: float, seed: str,
                 scorer: Callable[[dict[str, Any]], EvalResult]) -> None:
        self.name = name
        self._statement = brief
        self.best = best
        self.seed = seed
        self.scorer = scorer
        self.brief = (
            f"# Problem: {name}\n\n{brief}\n\n"
            + PROGRAM_CONTRACT.format(limit=self.eval_timeout_s, best=best)
        )

    async def evaluate(self, artifact: str) -> EvalResult:
        with tempfile.TemporaryDirectory(prefix=f"swarm-{self.name}-") as tmp:
            root = Path(tmp)
            (root / "program.py").write_text(artifact, encoding="utf-8")
            res = await sandbox.run(
                [sandbox.PYTHON, "-I", str(RUNNER), "program.py", "out.json"],
                cwd=root, timeout_s=self.eval_timeout_s + 15, isolated=True,
            )
            if res.timed_out:
                return _fail(f"timed out after {self.eval_timeout_s + 15}s")
            if res.returncode != 0:
                return _fail(f"program failed (exit {res.returncode}): {sandbox.tail(res.stderr, 1200)}")
            try:
                data = json.loads((root / "out.json").read_text())
            except (OSError, json.JSONDecodeError) as exc:
                return _fail(f"no readable construction: {exc}")
        try:
            return self.scorer(data)
        except Exception as exc:  # a malformed construction must not crash the run
            return _fail(f"scorer error: {type(exc).__name__}: {exc}")

    async def validate(self, artifact: str) -> EvalResult | None:
        return None

    async def test(self, artifact: str) -> EvalResult | None:
        return None

    def workspace(self, root: Path) -> None:
        (root / "README.txt").write_text(
            "Scratch space. program.py written here by run_python is not graded; use evaluate.\n"
        )


PROBLEMS: dict[str, Callable[[], MathProblem]] = {
    "circle_packing": lambda: MathProblem("circle_packing", CP_BRIEF, CIRCLE_PACKING_BEST,
                                          CP_SEED, score_circle_packing),
    "heilbronn": lambda: MathProblem("heilbronn", HB_BRIEF, HEILBRONN_BEST, HB_SEED,
                                     score_heilbronn),
    "c2": lambda: MathProblem("c2", C2_BRIEF, C2_BEST, C2_SEED, score_c2),
    "c1": lambda: MathProblem("c1", C1_BRIEF, C1_BEST, STEP_SEED.format(v="1.0"), score_c1),
    "c3": lambda: MathProblem("c3", C3_BRIEF, C3_BEST, STEP_SEED.format(v="1.0"), score_c3),
    "erdos": lambda: MathProblem("erdos", ERDOS_BRIEF, ERDOS_BEST, STEP_SEED.format(v="0.5"),
                                 score_erdos),
    **{f"merit{n}": (lambda n=n: MathProblem(f"merit{n}", _merit_brief(n), MF_REF,
                                             MERIT_SEED.format(n=n), _score_merit(n)))
       for n in (307, 4099)},
}
