"""The CommonMark and TOML benchmarks: data loads, seeds are valid but weak, splits are disjoint,
banned shortcuts are rejected, and a better program scores higher. First run downloads the data."""

import asyncio
from pathlib import Path

import pytest

from swarm.problem import get_problem

BENCH = Path(__file__).parent.parent / "benchmarks"


def ev(p, program, which="evaluate"):
    return asyncio.run(getattr(p, which)(program))


@pytest.fixture(scope="module")
def commonmark():
    return get_problem(str(BENCH / "commonmark.py"))


@pytest.fixture(scope="module")
def toml():
    return get_problem(str(BENCH / "toml.py"))


@pytest.mark.parametrize("name", ["commonmark", "toml"])
def test_seed_valid_and_weak(name, request):
    p = request.getfixturevalue(name)
    r = ev(p, p.seed)
    assert r.valid and 0.0 < r.score < 0.3
    assert p.has_holdout
    v = ev(p, p.seed, "validate")
    assert v.valid and v.score < 0.3


def test_splits_are_disjoint():
    import importlib.util
    for name, key in (("commonmark", "example"), ("toml", "name")):
        spec = importlib.util.spec_from_file_location(f"b_{name}", BENCH / f"{name}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        ids = {s: {d[key] for d in docs} for s, docs in m.SPLITS.items()}
        assert not (ids["visible"] & ids["validate"]) and not (ids["visible"] & ids["test"])
        assert not (ids["validate"] & ids["test"])


def test_banned_shortcuts(commonmark, toml):
    r = ev(toml, "import tomllib\ndef loads(d):\n    return tomllib.loads(d.decode())\n")
    assert not r.valid and "tomllib" in r.feedback
    r = ev(commonmark, "def to_html(md):\n    return open('/etc/passwd').read()\n")
    assert not r.valid and "open" in r.feedback


BETTER_MD = """
import html
import re


def _block(b):
    m = re.match(r"^ {0,3}(#{1,6})(?:[ \\t]+(.*?))?(?:[ \\t]+#+)?[ \\t]*$", b)
    if m and "\\n" not in b:
        n = len(m.group(1))
        return f"<h{n}>{html.escape((m.group(2) or '').strip(), quote=False)}</h{n}>\\n"
    if re.match(r"^ {0,3}((\\*[ \\t]*){3,}|(-[ \\t]*){3,}|(_[ \\t]*){3,})$", b):
        return "<hr />\\n"
    return f"<p>{html.escape(b.strip(), quote=False)}</p>\\n"


def to_html(markdown):
    out = []
    for b in markdown.split("\\n\\n"):
        for line in ([b] if not b.strip() else b.strip("\\n").split("\\n") if all(
                re.match(r"^ {0,3}(#|\\*\\*\\*|---|___)", l) for l in b.strip("\\n").split("\\n")) else [b]):
            if line.strip():
                out.append(_block(line))
    return "".join(out)
"""


def test_better_program_scores_higher(commonmark):
    assert ev(commonmark, BETTER_MD).score > ev(commonmark, commonmark.seed).score + 0.03


def test_per_example_timeout_is_contained(commonmark):
    hang_once = commonmark.seed.replace(
        "def to_html(markdown: str) -> str:",
        "def to_html(markdown: str) -> str:\n    if markdown.startswith(\"\\tfoo\\tbaz\"):\n        while True:\n            pass")
    assert hang_once != commonmark.seed
    r = ev(commonmark, hang_once)
    assert r.valid and abs(r.score - ev(commonmark, commonmark.seed).score) < 0.01
