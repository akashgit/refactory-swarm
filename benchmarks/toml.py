"""Benchmark: a TOML 1.0.0 decoder written from scratch, graded by the official toml-test suite.

    swarm check benchmarks/toml.py

Data: toml-test v2.2.0 (github.com/toml-lang/toml-test, MIT), the 205 valid and 474 invalid
documents listed for TOML 1.0.0, downloaded at first use and never stored in this repo. Within
each test directory (e.g. valid/string, invalid/table), documents are dealt in turn to visible,
visible, validate, test: about 50% visible (graded by evaluate, given to the agents), 25% hidden
for validate (final-answer selection), 25% hidden for test (reported only).

Score = V × (1 + I) / 2, where V is the fraction of valid documents decoded to exactly the
expected values and I the fraction of invalid documents rejected (any exception). A decoder that
rejects everything scores 0; one that decodes perfectly but accepts everything scores 0.5. The
score is deterministic. BEST = 1.0; the standard library's tomllib, which is banned here,
scores exactly 1.0 on every split.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import math
import re
import tarfile

from swarm.problems.kit import IO_MODULES, banned_use, cached_download, run_harness

NAME = "toml"
TIMEOUT_S = 60
BEST = 1.0
PER_DOC_S = 2.0

_TAR = cached_download("https://codeload.github.com/toml-lang/toml-test/tar.gz/refs/tags/v2.2.0",
                       "fdab2779b3902eb08030f389a5d53e95c5b49404149ac6f2eda5227a5363c232",
                       "toml-test-2.2.0/src.tar.gz")


def _load() -> list[dict]:
    """[{name, kind: valid|invalid, toml: bytes, expected: parsed JSON or None}] for TOML 1.0.0."""
    with tarfile.open(_TAR) as t:
        root = "toml-test-2.2.0/tests/"
        listed = t.extractfile(root + "files-toml-1.0.0").read().decode().split()
        docs = []
        for name in sorted(n for n in listed if n.endswith(".toml")):
            kind = name.split("/")[0]
            raw = t.extractfile(root + name).read()
            expected = None
            if kind == "valid":
                expected = json.loads(t.extractfile(root + name[:-5] + ".json").read())
            docs.append({"name": name, "kind": kind, "toml": raw, "expected": expected})
    return docs


DOCS = _load()


def _split() -> dict[str, list[dict]]:
    parts: dict[str, list[dict]] = {"visible": [], "validate": [], "test": []}
    order = ("visible", "visible", "validate", "test")
    groups: dict[str, list[dict]] = {}
    for d in DOCS:
        groups.setdefault("/".join(d["name"].split("/")[:2]), []).append(d)
    for docs in groups.values():
        for i, d in enumerate(docs):
            parts[order[i % 4]].append(d)
    return parts


SPLITS = _split()


def _visible_file() -> str:
    out = []
    for d in SPLITS["visible"]:
        try:
            text = d["toml"].decode("utf-8")
        except UnicodeDecodeError:
            text = None
        out.append({"name": d["name"], "kind": d["kind"], "toml": text,
                    "toml_base64": base64.b64encode(d["toml"]).decode(), "expected": d["expected"]})
    return json.dumps(out, indent=1)


FILES = {"toml_tests.json": _visible_file()}

_counts = {k: (sum(d["kind"] == "valid" for d in v), sum(d["kind"] == "invalid" for d in v))
           for k, v in SPLITS.items()}

BRIEF = f"""\
Implement a TOML 1.0.0 decoder from scratch, in pure Python.

program.py defines `loads(data: bytes) -> dict`. It decodes a complete TOML document, given as raw
bytes (decode UTF-8 strictly yourself), into Python values: dict for tables, list for arrays, str,
int, float (including inf and nan), bool, datetime.datetime (timezone-aware for offset date-times,
naive for local date-times), datetime.date and datetime.time. It must raise an exception (any
kind) for every document that is not valid TOML 1.0.0, so be strict.

Grading uses the official toml-test suite: Score = V × (1 + I) / 2, where V is the fraction of
valid documents decoded exactly right and I is the fraction of invalid documents rejected.
Rejecting everything scores 0. Each document gets at most {PER_DOC_S:g} s. You are graded on
{_counts["visible"][0]} valid and {_counts["visible"][1]} invalid visible documents. They are in
toml_tests.json in your scratch directory (fields: name, kind, toml, toml_base64, expected; expected
uses toml-test's tagged JSON, e.g. {{"type": "integer", "value": "42"}}), and feedback lists
failures. The final answer is chosen and reported on hidden documents from the same categories, so
implement the specification. Do not special-case tests.

Allowed: the standard library's re, datetime, math, string, unicodedata, collections, itertools,
functools, dataclasses, typing, enum. tomllib and any TOML library are banned, as are file, process
and network access (open, os, sys, io, subprocess, ...) and exec/eval.
"""

SEED = '''\
def _value(v: str):
    v = v.strip()
    if v.startswith('"') and v.endswith('"') and len(v) >= 2:
        return v[1:-1]
    if v in ("true", "false"):
        return v == "true"
    return int(v)


def loads(data: bytes) -> dict:
    """A crude start: top-level `key = value` lines with basic strings, integers and booleans."""
    out = {}
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            raise ValueError(f"cannot parse line: {line!r}")
        out[key.strip()] = _value(value)
    return out
'''

_HARNESS = f"""\
import base64, datetime, json, math, signal, importlib.util
spec = importlib.util.spec_from_file_location("candidate", "program.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
def tag(v):
    if isinstance(v, bool):
        return {{"type": "bool", "value": "true" if v else "false"}}
    if isinstance(v, int):
        return {{"type": "integer", "value": str(v)}}
    if isinstance(v, float):
        s = "nan" if math.isnan(v) else ("inf" if v > 0 else "-inf") if math.isinf(v) else repr(v)
        return {{"type": "float", "value": s}}
    if isinstance(v, str):
        return {{"type": "string", "value": v}}
    if isinstance(v, datetime.datetime):
        return {{"type": "datetime" if v.tzinfo is not None else "datetime-local", "value": v.isoformat()}}
    if isinstance(v, datetime.date):
        return {{"type": "date-local", "value": v.isoformat()}}
    if isinstance(v, datetime.time):
        return {{"type": "time-local", "value": v.isoformat()}}
    if isinstance(v, list):
        return [tag(x) for x in v]
    if isinstance(v, dict):
        return {{str(k): tag(x) for k, x in v.items()}}
    raise TypeError("unsupported value type " + type(v).__name__)
def _alarm(signum, frame):
    raise TimeoutError("took longer than {PER_DOC_S}s")
signal.signal(signal.SIGALRM, _alarm)
out = []
for b64 in json.load(open("cases.json")):
    try:
        signal.setitimer(signal.ITIMER_REAL, {PER_DOC_S})
        r = m.loads(base64.b64decode(b64))
        t = tag(r) if isinstance(r, dict) else None
        signal.setitimer(signal.ITIMER_REAL, 0)
        out.append({{"ok": t}} if t is not None else {{"error": "loads() did not return a dict"}})
    except BaseException as exc:
        signal.setitimer(signal.ITIMER_REAL, 0)
        out.append({{"error": type(exc).__name__ + ": " + str(exc)[:200]}})
json.dump(out, open("out.json", "w"))
"""

# ── comparison in toml-test's tagged JSON ───────────────────────────────────────────────────

_FRAC = re.compile(r"(\.\d{6})\d+")


def _dt(s: str) -> str:
    s = s.replace(" ", "T").replace("t", "T").replace("z", "Z")
    return _FRAC.sub(r"\1", s)


def _float(s: str) -> float:
    return float(s.replace("_", ""))


def _same(exp, got) -> bool:
    if isinstance(exp, dict) and set(exp) == {"type", "value"} and isinstance(exp["type"], str):
        if not isinstance(got, dict) or got.get("type") != exp["type"]:
            return False
        t, a, b = exp["type"], exp["value"], got.get("value")
        try:
            if t == "integer":
                return int(a) == int(b)
            if t == "float":
                fa, fb = _float(a), _float(b)
                return math.isnan(fb) if math.isnan(fa) else fa == fb
            if t in ("datetime", "datetime-local"):
                x, y = dt.datetime.fromisoformat(_dt(a)), dt.datetime.fromisoformat(_dt(b))
                return x == y and x.utcoffset() == y.utcoffset()
            if t == "date-local":
                return dt.date.fromisoformat(a) == dt.date.fromisoformat(b)
            if t == "time-local":
                return dt.time.fromisoformat(_dt(a)) == dt.time.fromisoformat(_dt(b))
        except (ValueError, TypeError):
            return False
        return a == b
    if isinstance(exp, dict):
        return isinstance(got, dict) and set(exp) == set(got) and all(_same(exp[k], got[k]) for k in exp)
    if isinstance(exp, list):
        return isinstance(got, list) and len(exp) == len(got) and all(map(_same, exp, got))
    return False


def _grade(program: str, split: str, detail: bool):
    if bad := banned_use(program, modules=IO_MODULES | {"tomllib", "toml", "tomli", "tomlkit", "_tomllib"}):
        return None, bad
    docs = SPLITS[split]
    outs, err = run_harness(program, _HARNESS,
                            {"cases.json": json.dumps([base64.b64encode(d["toml"]).decode() for d in docs])},
                            timeout_s=TIMEOUT_S)
    if err:
        return None, f"program failed: {err}"
    v_ok = v_n = i_ok = i_n = 0
    fails = []
    for d, o in zip(docs, outs):
        if d["kind"] == "valid":
            v_n += 1
            ok = "ok" in o and _same(d["expected"], o["ok"])
            v_ok += ok
        else:
            i_n += 1
            ok = "error" in o
            i_ok += ok
        if not ok:
            fails.append((d, o))
    V, I = v_ok / v_n, i_ok / i_n
    score = V * (1 + I) / 2
    head = (f"score {score:.4f} = V {V:.3f} × (1 + I {I:.3f}) / 2: valid decoded right {v_ok}/{v_n}, "
            f"invalid rejected {i_ok}/{i_n}")
    if not detail:
        return score, head
    lines = [head]
    for d, o in fails[:4]:
        try:
            text = d["toml"].decode("utf-8")
        except UnicodeDecodeError:
            text = f"(invalid UTF-8) {d['toml'][:120]!r}"
        if d["kind"] == "valid":
            got = o.get("error") or json.dumps(o.get("ok"))[:300]
            lines.append(f"\n{d['name']}: should decode.\ntoml: {text[:300]!r}\n"
                         f"expected: {json.dumps(d['expected'])[:300]}\ngot: {got}")
        else:
            lines.append(f"\n{d['name']}: should be rejected, but was accepted.\ntoml: {text[:300]!r}")
    return score, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "visible", detail=True)


def validate(program: str):
    return _grade(program, "validate", detail=False)


def test(program: str):
    return _grade(program, "test", detail=False)
