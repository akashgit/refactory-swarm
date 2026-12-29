"""Helpers for writing problem files: cached downloads, banned-import checks, and running a
candidate inside a harness script in a separate Python process.

    from swarm.problems.kit import cached_download, banned_use, run_harness
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

CACHE = Path(os.environ.get("SWARM_CACHE", Path.home() / ".cache" / "swarm-benchmarks"))

# Modules and names a pure-computation candidate never needs: file, process and network access,
# and ways around an import check.
IO_MODULES = {"os", "sys", "io", "pathlib", "subprocess", "socket", "shutil", "importlib",
              "builtins", "ctypes", "pickle", "marshal", "glob", "tempfile", "http", "ftplib",
              "multiprocessing", "urllib.request", "asyncio", "signal", "resource", "gc",
              "inspect", "code", "codeop", "runpy", "zipimport", "pty", "fcntl", "mmap",
              "__main__", "cffi"}
IO_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars",
            "breakpoint", "input", "__builtins__", "__loader__", "__spec__"}


# Clocks, threads and entropy sources. Ban these (with IO_MODULES) when a search task must give
# the same answer however busy the machine is: programs then budget by iteration count, not time.
CLOCK_MODULES = {"time", "datetime", "timeit", "sched", "threading", "_thread", "concurrent",
                 "selectors", "select", "secrets", "uuid", "queue"}
CLOCK_NAMES = {"SystemRandom", "urandom", "perf_counter", "process_time", "monotonic",
               "time_ns", "getrandom"}
# Attribute names that reach a clock or entropy through an allowed module (random.SystemRandom,
# random._os, np.datetime64("now")): pass as banned_use(..., attrs=CLOCK_ATTRS).
CLOCK_ATTRS = CLOCK_NAMES | {"datetime64", "_os", "_time", "_sys", "_urandom", "_inst"}

# Run first in a harness (before importing program.py) so unseeded randomness is reproducible:
# random's global state and random.Random() default to seed 0, and so do numpy's legacy global
# state, RandomState() and default_rng(). Together with PYTHONHASHSEED=0 (set by run_harness) a program that
# reads no clock gives the same output on every run.
DETERMINISM_PRELUDE = """
import random as _random
_random.seed(0)
class _SeededRandom(_random.Random):
    def __init__(self, x=None):
        super().__init__(0 if x is None else x)
_random.Random = _SeededRandom
try:
    import numpy as _np
    _np.random.seed(0)
    _default_rng = _np.random.default_rng
    def _seeded_rng(seed=None, *a, **k):
        return _default_rng(0 if seed is None else seed, *a, **k)
    _np.random.default_rng = _seeded_rng
    _RandomState = _np.random.RandomState
    class _SeededRandomState(_RandomState):
        def __init__(self, seed=None):
            super().__init__(0 if seed is None else seed)
    _np.random.RandomState = _SeededRandomState
except ImportError:
    pass
"""


def cached_download(url: str, sha256: str, name: str) -> Path:
    """Download `url` once into the cache (SWARM_CACHE, default ~/.cache/swarm-benchmarks) and
    verify its SHA-256. The file is only ever read as data."""
    path = CACHE / name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"swarm: downloading {url}", file=sys.stderr)
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha256:
        raise ValueError(f"{url}: sha256 {digest} does not match the pinned {sha256}")
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


def banned_use(program: str, modules: set[str] = IO_MODULES, names: set[str] = IO_NAMES,
               attrs: set[str] = frozenset()) -> str | None:
    """Return why `program` is rejected (a banned import, name, or attribute in `attrs`), or None.
    Not a sandbox: it stops honest mistakes and casual shortcuts, not a determined adversary."""
    try:
        tree = ast.parse(program)
    except SyntaxError as exc:
        return f"syntax error: {exc}"
    for node in ast.walk(tree):
        found: list[str] = []
        if isinstance(node, ast.Import):
            found = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            found = [base] + [f"{base}.{a.name}" for a in node.names]
        for mod in found:
            parts = mod.split(".")
            if any(".".join(parts[:i]) in modules for i in range(1, len(parts) + 1)):
                return f"import of {mod} is not allowed"
        if isinstance(node, ast.Name) and node.id in names:
            return f"use of {node.id} is not allowed"
        if isinstance(node, ast.Attribute) and node.attr in attrs:
            return f"use of .{node.attr} is not allowed"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr not in (
                "__init__", "__name__", "__class__", "__dict__", "__len__", "__iter__", "__next__",
                "__eq__", "__lt__", "__hash__", "__repr__", "__str__", "__getitem__", "__contains__"):
            return f"use of {node.attr} is not allowed"
    return None


def run_harness(program: str, harness: str, files: dict[str, str | bytes] | None = None,
                timeout_s: float = 60, read: str = "out.json") -> tuple[Any, str | None]:
    """Write program.py and `files` into a fresh temp dir, run `harness` (Python source that
    imports program.py and writes `read`) with an isolated interpreter, and return
    (parsed JSON output, None) or (None, error)."""
    with tempfile.TemporaryDirectory(prefix="swarm-harness-") as tmp:
        root = Path(tmp)
        (root / "program.py").write_text(program, encoding="utf-8")
        for name, data in (files or {}).items():
            (root / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LANG": "en_US.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0", "OMP_NUM_THREADS": "1",
               "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
               "VECLIB_MAXIMUM_THREADS": "1"}
        try:
            # -s -P instead of -I: the same isolation from user site-packages and the current
            # directory, but the (minimal, fixed) environment is honoured, so PYTHONHASHSEED and
            # the BLAS thread limits take effect.
            r = subprocess.run([sys.executable, "-s", "-P", "-c", harness], cwd=root, env=env,
                               capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return None, f"timed out after {timeout_s:g}s"
        if r.returncode != 0:
            return None, (r.stderr.strip()[-1200:] or f"exit {r.returncode}")
        try:
            return json.loads((root / read).read_text()), None
        except (OSError, json.JSONDecodeError) as exc:
            return None, f"harness wrote no readable {read}: {exc}"


def gap_closure(score: float, seed: float, best: float, scale: str = "linear") -> float:
    """Progress from the seed (0) to BEST (1). On a log scale (multiplicative scores such as
    speedups), scores at or below the seed's count as 0, including failures that score 0."""
    import math

    if scale == "log":
        if seed <= 0 or best <= seed:
            raise ValueError("log-scale gap closure needs 0 < seed < BEST")
        return math.log(max(score, seed) / seed) / math.log(best / seed)
    return (score - seed) / (best - seed)
