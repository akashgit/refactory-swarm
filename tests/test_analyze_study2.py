"""Self-test of the Study 2 analysis (scripts/analyze_study2.py) on simulated data.

With 6 problems and 8 runs per arm the design should detect a planted 0.8 sd effect almost always
(80% power at about 0.57 sd) and reject a true null about 5% of the time. Fewer permutations and
bootstrap resamples than the real analysis keep this fast; the decision rule is the same.
"""

import importlib.util
from pathlib import Path

import numpy as np

PATH = Path(__file__).resolve().parents[1] / "scripts" / "analyze_study2.py"


def _mod():
    spec = importlib.util.spec_from_file_location("analyze_study2", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.N_PERM, mod.N_BOOT = 1000, 300
    return mod


def _sim(rng, effect: float, k: int = 6, n: int = 8):
    G = {}
    for p in range(k):
        sd = rng.uniform(0.05, 0.3)       # problems differ in scale; d_p standardises
        base = rng.uniform(0.2, 0.8)
        G[f"p{p}"] = {"team": rng.normal(base, sd, n), "single": rng.normal(base + effect * sd, sd, n)}
    return G


def _decide(c) -> bool:
    return c["p"] < 0.05 and (c["lo"] > 0 or c["hi"] < 0)


def test_planted_effect_is_detected():
    mod = _mod()
    rng = np.random.default_rng(1)
    hits = sum(_decide(mod.contrast(_sim(rng, 0.8), rng)) for _ in range(20))
    assert hits >= 17, hits


def test_null_rejects_rarely():
    mod = _mod()
    rng = np.random.default_rng(2)
    hits = sum(_decide(mod.contrast(_sim(rng, 0.0), rng)) for _ in range(40))
    assert hits <= 6, hits


def test_sign_convention():
    mod = _mod()
    rng = np.random.default_rng(3)
    c = mod.contrast(_sim(rng, 1.5), rng)
    assert c["D"] > 0 and all(v > 0 for v in c["d"].values())
