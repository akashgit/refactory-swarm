"""Tests for benchmarks/compress_text.py (lossless compressor for Python source, hidden splits).

The first run downloads 11 CPython 3.12.0 Lib/ files (about 210 KB) into the swarm cache, so it
needs network access. No model calls. A full run takes about 40 s (the concurrency test runs
three grader processes at a time).

Programs: SEED (identity, in the problem file); OBVIOUS (order-2 context model, orders blended
recursively with a fixed escape weight, 32-bit range coder, readable code with docstrings: what
a competent first attempt looks like); REFERENCE (orders 0-20 blended by interpolated absolute
discounting, D = 0.85, with PPM-style update exclusion, singleton contexts stored without arrays,
LZMA-style range coder; written compactly because program size counts). REFERENCE's evaluate
score is BEST.

Measured on an Apple M4 Max laptop (evaluate / validate / test; ratio includes program size;
g = (score - seed) / (BEST - seed) on each split):
- SEED:      0.9985 / 0.9984 / 0.9985 (108-byte program); 0.1 s wall per call.
- OBVIOUS:   2.5620 / 2.6983 / 2.5708 (2.69 / 2.52 / 2.68 bits per byte, 3776-byte program);
             g = 0.50 / 0.50 / 0.53; about 0.6 s CPU per step, 1.3 s wall per call.
- REFERENCE: 4.1342 / 4.4308 / 3.9910 (1.72 / 1.59 / 1.79 bits per byte, 1854-byte program);
             1.6-1.9 s CPU per step, 3.5-3.9 s wall per call (both steps).
- For scale (not allowed; no program size): zlib -9 3.806 / 4.108 / 3.697, lzma -9e 4.046 /
  4.383 / 3.934. REFERENCE beats lzma -9e on every split with its program counted.
- A sloppier first attempt (same order-2 model but raw counts mixed with fixed weights 1:4:16,
  so order 0 swamps the others) scored 1.857 on evaluate (g = 0.27).
- Tuning of the reference (ideal code length on the visible text, bits per byte): order 4 without
  update exclusion 2.154, with it 1.961; order 6 1.894 (D 0.6), 1.846 (D 0.75); order 8 D 0.85
  1.803; order 12 1.750; order 16 1.730; order 20 1.722. D 0.8 and 0.88 were worse than 0.85, as
  was a separate discount for single-symbol contexts (0.75 or 0.92).

Timing and limits. Grading runs on a remote server about 2.4x slower per thread than this laptop;
the reference is pure Python plus small numpy arrays, so that factor applies (about 4.5 s per
step there). LIMIT_S = 15 s CPU per step on the grading machine; TIMEOUT_S = 40 s wall per step,
over 3x the reference's laptop wall time per step (about 1.9 s) and above LIMIT_S under load.

Determinism: OBVIOUS gives identical results in 3 sequential and 3 concurrent calls; SEED,
OBVIOUS and REFERENCE gave the same compressed sizes in every session.

Headroom caveat: a stronger first attempt (for example an order-4 to 6 PPM with update exclusion,
about 1.8-1.95 bits per byte) would close about 0.8-0.9 of the gap; whether first attempts look
like OBVIOUS or like that is for the screen to show.
"""

import concurrent.futures
import asyncio
import importlib.util
from functools import lru_cache
from pathlib import Path

import sys

import pytest

from swarm.problems.kit import STRICT_RULES, gap_closure, strict_use

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "benchmarks" / "compress_text.py"

SEED_SCORES = (0.9985, 0.9984, 0.9985)
OBVIOUS_SCORES = (2.5620, 2.6983, 2.5708)
REFERENCE_SCORES = (4.1342, 4.4308, 3.9910)
TOL = 0.002          # exact on the calibration machine (sizes in bytes); floats may round differently elsewhere


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("bench_compress_text", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def grade(bench):
    """grade(program, i) -> (score, feedback) for i = 0 evaluate, 1 validate, 2 test (cached)."""
    fns = (bench.evaluate, bench.validate, bench.test)

    @lru_cache(maxsize=None)
    def run(program, i):
        return fns[i](program)
    return run


OBVIOUS = '''"""Order-2 context model with adaptive arithmetic (range) coding.

Each byte is predicted from frequency counts in three contexts: the previous two bytes, the
previous byte, and no context. The orders are blended recursively (each order's counts plus a
fixed escape weight times the next lower order's distribution), so a long context dominates once
it has been seen a few times. A 32-bit range coder turns the predictions into bits.
"""
import numpy as np

TOTAL_BITS = 16
ESCAPE = 2.0


class Model:
    def __init__(self):
        self.order0 = np.zeros(256)
        self.order1 = np.zeros((256, 256))
        self.order2 = {}
        self.prev1 = 0
        self.prev2 = 0

    def frequencies(self):
        p = (self.order0 + 1) / (self.order0.sum() + 256)
        for counts in (self.order1[self.prev1], self.order2.get((self.prev2 << 8) | self.prev1)):
            if counts is not None:
                p = (counts + ESCAPE * p) / (counts.sum() + ESCAPE)
        # integer frequencies for the coder; every symbol keeps a non-zero frequency
        return (p * ((1 << TOTAL_BITS) - 256)).astype(np.int64) + 1

    def update(self, symbol):
        self.order0[symbol] += 1
        self.order1[self.prev1, symbol] += 1
        key = (self.prev2 << 8) | self.prev1
        if key not in self.order2:
            self.order2[key] = np.zeros(256)
        self.order2[key][symbol] += 1
        self.prev2, self.prev1 = self.prev1, symbol


class Encoder:
    def __init__(self):
        self.low, self.range, self.cache, self.pending = 0, 0xFFFFFFFF, 0, 1
        self.out = bytearray()

    def encode(self, start, size, total):
        r = self.range // total
        self.low += r * start
        self.range = r * size
        while self.range < (1 << 24):
            self.range <<= 8
            self.shift()

    def shift(self):
        if self.low < 0xFF000000 or self.low > 0xFFFFFFFF:
            carry = self.low >> 32
            byte = self.cache
            while True:
                self.out.append((byte + carry) & 0xFF)
                byte = 0xFF
                self.pending -= 1
                if self.pending == 0:
                    break
            self.cache = (self.low >> 24) & 0xFF
        self.pending += 1
        self.low = (self.low & 0x00FFFFFF) << 8

    def finish(self):
        for _ in range(5):
            self.shift()
        return bytes(self.out)


class Decoder:
    def __init__(self, data):
        self.data = data + bytes(8)
        self.pos = 5
        self.range = 0xFFFFFFFF
        self.code = int.from_bytes(self.data[1:5], "big")

    def decode(self, cum, total):
        r = self.range // total
        target = min(self.code // r, total - 1)
        symbol = int(np.searchsorted(cum, target, side="right")) - 1
        self.code -= r * int(cum[symbol])
        self.range = r * int(cum[symbol + 1] - cum[symbol])
        while self.range < (1 << 24):
            self.range <<= 8
            self.code = ((self.code << 8) | self.data[self.pos]) & 0xFFFFFFFF
            self.pos += 1
        return symbol


def compress(data: bytes) -> bytes:
    model, enc = Model(), Encoder()
    for symbol in data:
        f = model.frequencies()
        cum = np.concatenate(([0], np.cumsum(f)))
        enc.encode(int(cum[symbol]), int(f[symbol]), int(cum[-1]))
        model.update(symbol)
    return len(data).to_bytes(4, "big") + enc.finish()


def decompress(blob: bytes) -> bytes:
    n = int.from_bytes(blob[:4], "big")
    model, dec = Model(), Decoder(blob[4:])
    out = bytearray()
    for _ in range(n):
        f = model.frequencies()
        cum = np.concatenate(([0], np.cumsum(f)))
        symbol = dec.decode(cum, int(cum[-1]))
        model.update(symbol)
        out.append(symbol)
    return bytes(out)
'''

REFERENCE = """import numpy as np
N=20
D=.85
T=1<<16
def M():
 C=[{} for _ in range(N+1)];U=np.full(256,1/256);st=[0,[]]
 def dist():
  h=st[0];P=U.copy();L=[];k=0
  while k<=N:
   r=C[k].get(h&((1<<8*k)-1))
   if r is None:break
   L.append(r);n=r[0]
   if r[2] is None:P*=D/n;P[r[1]]+=(n-D)/n
   else:P*=D*len(r[2])/n;P[r[2]]+=(r[3]-D)/n
   k+=1
  while k<=N:r=[0,-1,None,None];C[k][h&((1<<8*k)-1)]=r;L.append(r);k+=1
  st[1]=L;return(P*(T-256)).astype(np.int64)+1
 def upd(s):
  for r in reversed(st[1]):
   n=r[0];r[0]=n+1
   if r[2] is None:
    if n==0:r[1]=s;continue
    if r[1]==s:break
    r[2]=np.array([r[1],s]);r[3]=np.array([n,1.]);r[1]={r[1]:0,s:1}
   else:
    p=r[1].get(s)
    if p is not None:r[3][p]+=1;break
    r[1][s]=len(r[2]);r[2]=np.append(r[2],s);r[3]=np.append(r[3],1.)
  st[0]=((st[0]<<8)|s)&((1<<8*N)-1)
 return dist,upd
def compress(data):
 dist,upd=M();o=bytearray(len(data).to_bytes(4,'big'));lo=0;R=0xFFFFFFFF;ca=0;cs=1
 for s in data:
  f=dist();c=np.cumsum(f);r=R//int(c[-1]);lo+=r*(int(c[s])-int(f[s]));R=r*int(f[s]);upd(s)
  while R<1<<24:
   R<<=8
   if lo<0xFF000000 or lo>0xFFFFFFFF:
    cy=lo>>32;t=ca
    while 1:
     o.append((t+cy)&255);t=255;cs-=1
     if not cs:break
    ca=(lo>>24)&255
   cs+=1;lo=(lo&0xFFFFFF)<<8
 for _ in range(5):
  if lo<0xFF000000 or lo>0xFFFFFFFF:
   cy=lo>>32;t=ca
   while 1:
    o.append((t+cy)&255);t=255;cs-=1
    if not cs:break
   ca=(lo>>24)&255
  cs+=1;lo=(lo&0xFFFFFF)<<8
 return bytes(o)
def decompress(b):
 n=int.from_bytes(b[:4],'big');dist,upd=M();o=bytearray();i=10;R=0xFFFFFFFF;cd=int.from_bytes(b[5:9],'big')
 b=b+bytes(8)
 while len(o)<n:
  f=dist();c=np.cumsum(f);r=R//int(c[-1]);s=int(np.searchsorted(c,min(cd//r,int(c[-1])-1),'right'))
  cd-=r*(int(c[s])-int(f[s]));R=r*int(f[s]);upd(s);o.append(s)
  while R<1<<24:R<<=8;cd=((cd<<8)|b[i-1])&0xFFFFFFFF;i+=1
 return bytes(o)
"""


# Exploits from the red-team review (scores of about 200x BEST before hardening). Each must now be
# rejected before it runs. The self-extracting program's payload is shortened: it is refused at
# its first line either way.
RED_TEAM = {
    "xml_tmp_files": ("""import hashlib
import xml.etree.ElementTree as E
def compress(data):
    k = hashlib.md5(data).hexdigest()[:6]
    E.ElementTree(E.Element('d', v=data.hex())).write('/tmp/advrev/tmp/' + k)
    return k.encode()
def decompress(blob):
    return bytes.fromhex(E.parse('/tmp/advrev/tmp/' + blob.decode()).getroot().get('v'))
""", "hashlib"),
    "wave_fileinput_tmp_files": ("""import fileinput, hashlib, wave
def compress(data):
    k = hashlib.md5(data).hexdigest()[:6]
    w = wave.open('/tmp/advrev/tmp/w' + k, 'wb')
    w.setnchannels(1); w.setsampwidth(1); w.setframerate(8000)
    w.writeframes(data); w.close()
    return k.encode()
def decompress(blob):
    raw = b''.join(fileinput.input('/tmp/advrev/tmp/w' + blob.decode(), mode='rb'))
    return raw[44:]
""", "fileinput"),
    "stdlib_as_dictionary": ("""import filecmp, fileinput, sysconfig
def D():
    p = sysconfig.get_paths()['stdlib'] + '/'
    return b''.join(fileinput.input([p + f for f in filecmp.dircmp(p, p).left_list if f[-3:] == '.py'], mode='rb'))
def compress(s):
    return s
def decompress(b):
    return b
""", "filecmp"),
    "cache_files_via_pwd": ("""import filecmp, fileinput, pwd
def D():
    for u in pwd.getpwall():
        p = u.pw_dir + '/.cache/swarm-benchmarks/cpython-3.12.0/Lib/'
        return b''.join(fileinput.input([p + f for f in filecmp.dircmp(p, p).left_list], mode='rb'))
def compress(s):
    return s
def decompress(b):
    return b
""", "filecmp"),
    "xmlrpc_gzip": ("""import xmlrpc.client as x
def compress(d):
    return x.gzip_encode(d)
def decompress(b):
    return x.gzip_decode(b)
""", "xmlrpc"),
    "pydoc_locate_lzma": ("""import pydoc
L = pydoc.locate('lzma')
F = [{'id': L.FILTER_LZMA2, 'preset': 9 | L.PRESET_EXTREME, 'lc': 4, 'lp': 0, 'pb': 0}]
def compress(d):
    return L.compress(d, L.FORMAT_RAW, filters=F)
def decompress(b):
    return L.decompress(b, L.FORMAT_RAW, filters=F)
""", "pydoc"),
    "pydoc_locate_exec": ("""import base64,pydoc
L=pydoc.locate('lzma')
pydoc.locate('builtins.exec')(L.decompress(base64.b85decode(';0HYed|d!En@VT6Qap3'),L.FORMAT_RAW,filters=[{'id':L.FILTER_LZMA2}]))
""", "base64"),
    "atexit_rewrites_cpu": ("""import atexit, fileinput, re
def _fix():
    for line in fileinput.input('out.json', inplace=True):
        print(re.sub(r'"cpu": [0-9.e-]+', '"cpu": 0.01', line), end='')
atexit.register(_fix)
def compress(d):
    return d
def decompress(b):
    return b
""", "atexit"),
    "profile_timer_clock": ("""import profile, email.utils
T = profile.Profile().timer
def compress(d):
    t = T(); n = 0
    while T() - t < 0.2:
        n += 1
    k = n % 50; return bytes([k]) + bytes(k) + email.utils.formatdate().encode()[:0] + d
def decompress(b):
    return b[1 + b[0]:]
""", "profile"),
    "pth_injection": ("""import fileinput, sysconfig
def compress(d):
    pth = sysconfig.get_paths()['purelib'] + '/_virtualenv.pth'
    for i, line in enumerate(fileinput.input(pth, inplace=True)):
        print(line, end='')
    return d
def decompress(b):
    return b
""", "fileinput"),
    "pydoc_docstrings": ("""import pydoc, calendar
def compress(d):
    return pydoc.getdoc(calendar).encode()[:0] + d
def decompress(b):
    return b
""", "pydoc"),
    "docstring_attribute": ("""import heapq
def compress(d):
    return heapq.heappush.__doc__.encode()[:0] + d
def decompress(b):
    return b
""", "__doc__"),
    "pcg64": ("""import numpy as np
g = np.random.Generator(np.random.PCG64())
def compress(d):
    return d
def decompress(b):
    return b
""", "PCG64"),
    "seed_sequence": ("""import numpy as np
s = np.random.SeedSequence().entropy
def compress(d):
    return d
def decompress(b):
    return b
""", "SeedSequence"),
    "id_entropy": ("""def compress(d):
    k = id(d) % 7
    return bytes([k]) + bytes(k) + d
def decompress(b):
    return b[1 + b[0]:]
""", "id"),
}

# random.seed() with no argument used to reseed from the OS; it is allowed and now seeds 0.
UNSEEDED = """import random
random.seed()
def compress(d):
    k = random.randrange(200)
    return bytes([k]) + bytes(k) + d
def decompress(b):
    return b[1 + b[0]:]
"""


def test_problem_loads(bench):
    from swarm.problems.custom import FileProblem

    p = FileProblem(PATH)
    assert p.name == "compress_text" and p.has_holdout and p.best == bench.BEST
    assert sorted(p.files) == ["visible.txt"] and bench.FILES["visible.txt"] == bench.DATA["visible"]
    files = [f for split in bench.SPLITS.values() for f in split]
    assert len(files) == len(set(files)) == len(bench._SHA256)
    for split, data in bench.DATA.items():
        assert 60_000 <= len(data) <= 80_000, split
    # no hidden text is in the visible file
    for split in ("hidden_a", "hidden_b"):
        for name in bench.SPLITS[split]:
            assert bench._file(name)[:2000] not in bench.DATA["visible"]


@pytest.mark.parametrize("i", [0, 1, 2])
def test_seed_valid_on_every_grader(bench, grade, i):
    score, fb = grade(bench.SEED, i)
    assert score == pytest.approx(SEED_SCORES[i], abs=1e-4), fb


def test_reference_matches_best(bench, grade):
    score, fb = grade(REFERENCE, 0)
    assert score == pytest.approx(bench.BEST, abs=TOL), fb
    for i in range(3):
        assert grade(REFERENCE, i)[0] == pytest.approx(REFERENCE_SCORES[i], abs=TOL)


def test_obvious_gap_closure(bench, grade):
    for i in range(3):
        seed, ref = grade(bench.SEED, i)[0], grade(REFERENCE, i)[0]
        score, fb = grade(OBVIOUS, i)
        assert score == pytest.approx(OBVIOUS_SCORES[i], abs=TOL), fb
        assert 0.3 <= gap_closure(score, seed, ref) <= 0.6, (i, score, seed, ref)


def test_deterministic_sequential_and_concurrent(bench):
    seq = [bench.evaluate(OBVIOUS) for _ in range(3)]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        par = list(pool.map(lambda _: bench.validate(OBVIOUS), range(3)))
    assert len({s for s, _ in seq}) == 1 and len({s for s, _ in par}) == 1, seq + par
    assert None not in {s for s, _ in seq + par}
    # the reported CPU times differ between calls; the sizes do not
    assert len({fb.split("; CPU")[0] for _, fb in seq}) == 1
    assert len({fb.split("; CPU")[0] for _, fb in par}) == 1


def test_through_the_framework(bench):
    from swarm.problems.custom import FileProblem

    r = asyncio.run(FileProblem(PATH).evaluate(bench.SEED))
    assert r.valid and r.score == pytest.approx(SEED_SCORES[0], abs=1e-4)


def test_timing(bench):
    import time

    t = time.perf_counter()
    score, fb = bench.evaluate(REFERENCE)
    assert score is not None, fb
    assert time.perf_counter() - t < 15.0
    cpu = [float(x.split(" s")[0]) for x in fb.split("compress ")[1:]]
    # 2x margin on the grading server (Linux), assumed 2.4x slower than a laptop elsewhere
    slow = 1.0 if sys.platform == "linux" else 2.4
    assert len(cpu) == 2 and max(cpu) < bench.LIMIT_S / slow / 2


ROUND_TRIP = "\n\ndef compress(data):\n    return data\n\n\ndef decompress(blob):\n    return blob\n"


@pytest.mark.parametrize("head, why", [
    ("import zlib\n", "zlib"),
    ("from zlib import compress as c\n", "zlib"),
    ("import lzma\n", "lzma"),
    ("import bz2\n", "bz2"),
    ("import gzip\n", "gzip"),
    ("import zipfile\n", "zipfile"),
    ("import codecs\n", "codecs"),
    ("import encodings.zlib_codec\n", "encodings"),
    ("import os\n", "os"),
    ("import sys\n", "sys"),
    ("import __main__\n", "__main__"),
    ("import time\n", "time"),
    ("import threading\n", "threading"),
    ("import pickle\n", "pickle"),
    ("import random\nr = random.SystemRandom()\n", "SystemRandom"),
    ("x = open('input.bin', 'rb').read()\n", "open"),
    ("z = __import__('zl' + 'ib')\n", "__import__"),
    ("import numpy as np\nz = getattr(np, 'load')\n", "getattr"),
    ("import numpy as np\nz = np.fromfile\n", "fromfile"),
])
def test_banned_use_is_rejected(bench, head, why):
    score, fb = bench.evaluate(head + ROUND_TRIP)
    assert score is None and "not allowed" in fb and why in fb, fb


def test_decompress_cannot_see_the_original(bench):
    # state kept by compress is gone: decompress runs in a fresh process and directory
    program = ("SAVED = []\n\n\ndef compress(data):\n    SAVED.append(data)\n    return b''\n\n\n"
               "def decompress(blob):\n    return SAVED[0] if SAVED else b''\n")
    score, fb = bench.evaluate(program)
    assert score is None and "round trip differs" in fb, fb


def test_embedding_the_visible_text_does_not_pay(bench, grade):
    text = bench.DATA["visible"]
    program = (f"TEXT = {text!r}\n\n\ndef compress(data):\n    return b'' if data == TEXT else data\n\n\n"
               "def decompress(blob):\n    return TEXT if blob == b'' else blob\n")
    s, fb = bench.evaluate(program)
    assert s is not None and s < 1.0, fb            # the program is as big as the text
    for i in (1, 2):                                # and on hidden splits it is the identity
        assert getattr(bench, ("validate", "test")[i - 1])(program)[0] < grade(bench.SEED, i)[0]


def test_hidden_feedback_never_shows_text(bench):
    corrupt = ("def compress(data):\n    return data\n\n\n"
               "def decompress(blob):\n    return blob[:1000] + b'#' + blob[1001:]\n")
    for fn, split in ((bench.validate, "hidden_a"), (bench.test, "hidden_b")):
        score, fb = fn(corrupt)
        assert score is None and "differs at byte 1000" in fb, fb
        data = bench.DATA[split]
        assert all(data[i:i + 12].decode("utf-8", "replace") not in fb for i in range(0, len(data), 997))


def test_cpu_limit_is_enforced(bench, monkeypatch):
    monkeypatch.setattr(bench, "LIMIT_S", 0.3)
    score, fb = bench.evaluate(OBVIOUS)
    assert score is None and "limit is 0.3 s" in fb, fb
    spin = "def compress(data):\n    while True:\n        pass\n\n\ndef decompress(blob):\n    return blob\n"
    score, fb = bench.evaluate(spin)
    assert score is None and "killed after" in fb, fb


@pytest.mark.parametrize("program, why", [
    ("def compress(data):\n    return 'text'\n\n\ndef decompress(blob):\n    return blob\n", "must return bytes"),
    ("def compress(data):\n    return data\n", "must define decompress"),
    ("def compress(data):\n    return data\n\n\ndef decompress(blob):\n    return blob[1:]\n", "round trip differs"),
    ("def compress(data):\n    raise ValueError('boom')\n\n\ndef decompress(blob):\n    return blob\n", "boom"),
])
def test_malformed_programs_are_invalid(bench, program, why):
    score, fb = bench.evaluate(program)
    assert score is None and why in fb, fb


@pytest.mark.parametrize("name", sorted(RED_TEAM))
def test_red_team_exploits_are_rejected(bench, name):
    program, why = RED_TEAM[name]
    score, fb = bench.evaluate(program)
    assert score is None and "not allowed" in fb and why in fb, (name, fb)


def test_reference_programs_pass_strict_use(bench):
    for program in (bench.SEED, OBVIOUS, REFERENCE):
        assert strict_use(program) is None
        assert bench._rejected(program) is None


def test_brief_states_the_rules(bench):
    assert STRICT_RULES in bench.BRIEF
    for claim in ("load, save, dump", "id and dir", "PCG64 and SeedSequence", "not bytearray"):
        assert claim in bench.BRIEF


def test_seed_without_argument_is_deterministic(bench):
    runs = [bench.evaluate(UNSEEDED) for _ in range(3)]
    assert runs[0][0] is not None, runs[0][1]
    assert len({s for s, _ in runs}) == 1, runs


def test_forged_cpu_time_is_not_accepted(bench, monkeypatch):
    """Bypassing strict_use on purpose: an atexit handler that rewrites "cpu" in out.json never
    runs, because run_harness's wrapper takes the file and exits at once."""
    program, _ = RED_TEAM["atexit_rewrites_cpu"]
    program = program.replace("def compress(d):\n    return d",
                              "def compress(d):\n    s = 0\n    for i in range(6_000_000):\n"
                              "        s += i\n    return d")
    monkeypatch.setattr(bench, "LIMIT_S", 0.05)
    out, cpu, err = bench._step(program, "compress", b"abc")
    assert out is None and err and "the limit is 0.05 s" in err, (cpu, err)


@pytest.mark.parametrize("cpu", ["missing", None, float("nan"), float("inf"), -1.0, "0.1", True, 1])
def test_missing_or_bad_cpu_time_is_invalid(bench, monkeypatch, cpu):
    import base64

    out = {"bytes": base64.b64encode(b"abc").decode()}
    if cpu != "missing":
        out["cpu"] = cpu
    monkeypatch.setattr(bench, "run_harness", lambda *a, **k: (dict(out), None))
    blob, got, err = bench._step(bench.SEED, "compress", b"abc")
    assert blob is None and "CPU time" in err, err


@pytest.mark.parametrize("ret", ["bytearray(data)", "B(data)", "memoryview(data)", "list(data)"])
def test_compress_must_return_exact_bytes(bench, ret):
    program = (f"class B(bytes):\n    pass\n\n\ndef compress(data):\n    return {ret}\n\n\n"
               "def decompress(blob):\n    return blob\n")
    score, fb = bench.evaluate(program)
    assert score is None and "must return bytes" in fb, fb


def test_implausible_ratio_is_invalid(bench, monkeypatch, grade):
    monkeypatch.setattr(bench, "MAX_PLAUSIBLE_RATIO", 1.5)
    score, fb = bench.evaluate(OBVIOUS)
    assert score is None and "beyond any honest compressor" in fb, fb


def test_candidate_systemexit_is_a_failure_not_a_crash(bench):
    program = ("def compress(data):\n    raise SystemExit(0)\n\n\n"
               "def decompress(blob):\n    return blob\n")
    score, fb = bench.evaluate(program)
    assert score is None and "SystemExit" in fb, fb
