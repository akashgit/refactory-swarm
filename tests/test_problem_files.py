"""Your own problem files: loading, error messages, graders, holdout, and a mock run."""

import asyncio
import textwrap
from pathlib import Path

import pytest

from swarm.cli import check
from swarm.config import load_file, resolve
from swarm.engine import run
from swarm.problem import get_problem
from swarm.problems.custom import TEMPLATE, _result

EXAMPLES = Path(__file__).parent.parent / "examples"


def write(tmp_path, body, name="p.py"):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body))
    return str(path)


@pytest.mark.parametrize("name", ["tsp.py", "compress.py"])
def test_example_problem_seed_is_valid(name):
    p = get_problem(str(EXAMPLES / "problems" / name))
    r = asyncio.run(p.evaluate(p.seed))
    assert r.valid and r.score > 0
    assert check(str(EXAMPLES / "problems" / name)) == 0


def test_template_is_a_working_problem(tmp_path):
    path = write(tmp_path, TEMPLATE, "my_problem.py")
    assert check(path) == 0


def test_config_finds_problem_file_next_to_it():
    spec = load_file(EXAMPLES / "tsp.toml")
    assert Path(spec["problem"]).exists()


def test_missing_fields_and_graders_are_reported(tmp_path):
    with pytest.raises(ValueError, match="SEED"):
        get_problem(write(tmp_path, 'BRIEF = "x"\ndef score(o): return 1\n'))
    with pytest.raises(ValueError, match="exactly one grader"):
        get_problem(write(tmp_path, 'BRIEF = "x"\nSEED = "y"\n'))
    with pytest.raises(ValueError, match="does not exist"):
        get_problem(str(tmp_path / "nope.py"))
    assert check(str(tmp_path / "nope.py")) == 2


def test_invalid_seed_fails_check(tmp_path):
    path = write(tmp_path, '''
        BRIEF = "x"
        SEED = "def main():\\n    return {}\\n"
        def score(o):
            return None, "empty"
    ''')
    assert check(path) == 1


def test_result_conventions():
    assert _result(2.5).score == 2.5 and _result(2.5).valid
    r = _result((0.5, "half"))
    assert r.valid and r.feedback == "half"
    assert not _result(None).valid
    assert not _result((None, "bad")).valid
    assert not _result(float("nan")).valid


def test_compress_example_rejects_library_and_memory_cheats():
    p = get_problem(str(EXAMPLES / "problems" / "compress.py"))
    zlib_prog = "import zlib\ndef compress(d): return zlib.compress(d)\ndef decompress(b): return zlib.decompress(b)\n"
    r = asyncio.run(p.evaluate(zlib_prog))
    assert not r.valid and "zlib" in r.feedback
    stash = "SAVED = []\ndef compress(d):\n    SAVED.append(d)\n    return b''\ndef decompress(b):\n    return SAVED[0] if SAVED else b''\n"
    r = asyncio.run(p.evaluate(stash))
    assert not r.valid and "round trip" in r.feedback


def test_holdout_graders_and_mock_run(tmp_path):
    path = write(tmp_path, '''
        NAME = "toy"
        BRIEF = "Return {'x': a number}; score is x, capped at 10."
        SEED = "def main():\\n    return {'x': 1.0}\\n"
        def score(o):
            return min(float(o["x"]), 10.0)
        def validate(program):
            return 0.5, "hidden check"
        def test(program):
            return 0.25
    ''')
    p = get_problem(path)
    assert p.has_holdout
    cfg = resolve({"problem": path, "mock": True, "budget": 1.0, "out": str(tmp_path / "runs"),
                   "name": "toy", "layout": "flat"})
    s = asyncio.run(run(cfg))
    assert s["errors"] == 0 and s["final"]["val"] == 0.5 and s["final"]["test"] == 0.25
    assert (tmp_path / "runs" / "toy" / "final_program.py").exists()


def test_gap_closure_linear_and_log():
    from swarm.problems.kit import gap_closure
    assert gap_closure(0.5, 0.0, 1.0) == 0.5
    assert abs(gap_closure(9.0, 1.0, 81.0, "log") - 0.5) < 1e-12   # 9x of 81x is halfway in log
    assert gap_closure(0.0, 1.0, 81.0, "log") == 0.0                # a failure counts as no gain
    assert gap_closure(0.5, 1.0, 81.0, "log") == 0.0                # slower than the seed: no gain
