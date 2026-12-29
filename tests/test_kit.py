"""Problem-file kit: strict_use allowlist, the determinism prelude, run_harness's output key and
process control, and (on Linux with user namespaces) the sandbox isolation."""

import asyncio
import json

import pytest

from swarm import sandbox
from swarm.problems.kit import DETERMINISM_PRELUDE, run_harness, strict_use

HARNESS = DETERMINISM_PRELUDE + """
import json, importlib.util as u
s = u.spec_from_file_location("program", "program.py"); m = u.module_from_spec(s)
s.loader.exec_module(m)
json.dump({"v": m.f()}, open("out.json", "w"))
"""


@pytest.mark.parametrize("program", [
    "import numpy as np\nfrom collections import deque\ndef f(x):\n    return np.sort(x)\n",
    "import random, heapq, itertools, math\nfrom scipy.optimize import minimize\n",
    "class A:\n    def f(self):\n        return self._x\n",
    "from collections import namedtuple\nP = namedtuple('P', 'a b')\nP(1, 2)._replace(a=3)\n",
    "print('{:.2f}'.format(1.0))\nif __name__ == '__main__':\n    pass\n",
    "import numpy as np\nnp.lib.stride_tricks.sliding_window_view(np.arange(5), 3)\n",
])
def test_strict_use_accepts_plain_computation(program):
    assert strict_use(program) is None


@pytest.mark.parametrize("program", [
    "import pydoc",                                  # re-exports everything (locate, pipepager)
    "import fileinput",
    "from xmlrpc.client import gzip_encode",
    "from dataclasses import sys",                   # allowed module re-exporting a banned one
    "import typing\ntyping.warnings",
    "import random\nrandom._inst",                   # private attribute on a module
    "def g(o):\n    return o._x",
    "x.__dict__",
    "f.__globals__",
    "g.gi_frame.f_back",
    "getattr(a, 'b')",
    "import numpy as np\nnp.load('x')",
    "import numpy as np\na.tofile('x')",
    "import numpy.lib.format",
    "from numpy.random import PCG64",
    "import numpy as np\nnp.random.SeedSequence()",
    "import numpy as np\nnp.datetime64('now')",
    "import numpy as np\nnp.array('now', dtype='M8[s]')",
    "from scipy.optimize import milp\nmilp(c, options={'time_limit': 1})",
    "solve(x, timeout=3)",
    "'{0.__globals__}'.format(f)",
    "class V:\n    __array_interface__ = {}\n",
    "class V:\n    def __getattr__(self, n):\n        return 1\n",
    "import numpy as np\nnp.lib.stride_tricks.as_strided(a, (3,), (8,))",
    "from . import x",
    "exit()",
])
def test_strict_use_refuses_escapes(program):
    assert strict_use(program) is not None


def test_strict_use_allow_and_deny():
    assert strict_use("import lander_sim") is not None
    assert strict_use("import lander_sim", allow={"lander_sim"}) is None
    assert strict_use("import scipy.optimize", deny={"scipy.optimize"}) is not None
    assert strict_use("x.load()") is not None


def test_prelude_seeds_everything_and_keeps_isinstance():
    program = (
        "import random, numpy as np, scipy.optimize as so\n"
        "def f():\n"
        "    random.seed(); np.random.seed()\n"
        "    r = random.Random(); s = np.random.RandomState(); r.seed(); s.seed()\n"
        "    ok = isinstance(random.Random(), random.Random) and isinstance(np.random.RandomState(1), np.random.RandomState)\n"
        "    so.basinhopping(lambda x: (x[0] - 1) ** 2, [0.0], niter=2)\n"
        "    return [ok, random.random(), np.random.rand(), r.random(), s.rand(), np.random.default_rng().random()]\n")
    a, err = run_harness(program, HARNESS)
    assert err is None, err
    b, _ = run_harness(program, HARNESS)
    assert a == b and a["v"][0] is True


def test_forged_output_then_exit_is_rejected():
    forge = ("import json\ndef f():\n    json.dump({'v': 999}, open('out.json', 'w'))\n"
             "    raise SystemExit(0)\n")
    out, err = run_harness(forge, HARNESS)
    assert out is None and "SystemExit" in err


def test_output_rewritten_at_shutdown_is_ignored():
    late = ("import json\nclass D:\n    def __del__(self):\n"
            "        json.dump({'v': 999}, open('out.json', 'w'))\n"
            "KEEP = D()\ndef f():\n    return 1\n")
    out, err = run_harness(late, HARNESS)
    assert err is None and out == {"v": 1}


def test_harness_timeout():
    out, err = run_harness("def f():\n    while True:\n        pass\n", HARNESS, timeout_s=2)
    assert out is None and "timed out" in err


@pytest.mark.skipif(not sandbox.isolation_available(), reason="needs Linux user namespaces")
def test_isolation_hides_home_tmp_network_and_repeats_id():
    spy = ("import os, glob, socket\n"
           "def f():\n"
           "    r = {'home': os.listdir(os.path.expanduser('~')) if os.path.isdir(os.path.expanduser('~')) else [],\n"
           "         'shm': glob.glob('/dev/shm/*'), 'tmp': sorted(os.listdir('/tmp')), 'cwd': os.getcwd(),\n"
           "         'procs': len([p for p in os.listdir('/proc') if p.isdigit()]), 'id': id(object())}\n"
           "    try:\n"
           "        socket.create_connection(('1.1.1.1', 53), timeout=2); r['net'] = True\n"
           "    except OSError:\n"
           "        r['net'] = False\n"
           "    import numpy\n"
           "    try:\n"
           "        open(os.path.join(os.path.dirname(numpy.__file__), 'x.pth'), 'w'); r['venv_writable'] = True\n"
           "    except OSError:\n"
           "        r['venv_writable'] = False\n"
           "    return r\n")
    a, err = run_harness(spy, HARNESS)
    assert err is None, err
    b, _ = run_harness(spy, HARNESS)
    v = a["v"]
    assert v["cwd"] == sandbox.WORK and v["tmp"] == [".work"] and v["shm"] == []
    assert not v["net"] and not v["venv_writable"] and v["procs"] <= 4
    assert a["v"]["id"] == b["v"]["id"]


@pytest.mark.skipif(not sandbox.isolation_available(), reason="needs Linux user namespaces")
def test_isolated_scratch_sees_only_its_directory(tmp_path):
    work = sandbox.REPO / "runs" / "_isolation_test"
    work.mkdir(parents=True, exist_ok=True)
    (work / "scratch.py").write_text(
        "import os, json\nopen('made.txt', 'w').write('x')\n"
        "print(json.dumps([os.getcwd(), os.path.isdir(%r)]))\n" % str(sandbox.REPO / "benchmarks"))
    res = asyncio.run(sandbox.run([sandbox.PYTHON, "-I", "scratch.py"], cwd=work, timeout_s=30,
                                  isolated=True))
    assert res.returncode == 0, res.stderr
    cwd, sees_benchmarks = json.loads(res.stdout)
    assert cwd == sandbox.WORK and not sees_benchmarks and (work / "made.txt").exists()


@pytest.mark.parametrize("program", [
    "import functools\n@functools.singledispatch\ndef d(x):\n    return x\n",
    "def g(a: 'evil'):\n    return a\n",
    "def g(a) -> 'evil':\n    return a\n",
    "x: list['evil'] = []\n",
    "from functools import update_wrapper\n",
    "import functools\nfunctools.wraps(f)\n",
    "class A:\n    __annotations__ = {'x': int}\n",
    "class G:\n    def __setattr__(self, k, v):\n        pass\n",
    "class G:\n    def __init_subclass__(cls):\n        pass\n",
    "class A(metaclass=M):\n    pass\n",
    "import numpy as np\nnp.random.mtrand.RandomState()\n",
    "import random\nrandom.Random.mro()[1]()\n",
    "import numpy as np\nnp.random.default_rng(0).bit_generator\n",
    "type(x)\n",
])
def test_strict_use_refuses_code_execution_and_entropy_routes(program):
    assert strict_use(program) is not None


def test_strict_use_accepts_ordinary_classes():
    program = ("from dataclasses import dataclass\n@dataclass\nclass P:\n    x: int = 0\n"
               "    def __post_init__(self):\n        pass\n    def __lt__(self, o):\n"
               "        return self.x < o.x\n    def __add__(self, o):\n        return P(self.x + o.x)\n"
               "def f(a: int, b: list[int]) -> float:\n    return 1.0\n")
    assert strict_use(program) is None


def test_run_harness_reports_kernel_cpu_time():
    usage = {}
    out, err = run_harness("def f():\n    s = 0\n    for i in range(3_000_000):\n        s += i\n"
                           "    return s\n", HARNESS, usage=usage)
    assert err is None and usage["cpu_s"] > 0.05
