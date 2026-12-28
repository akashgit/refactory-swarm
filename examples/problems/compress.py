"""Example problem file, graded with evaluate(): write a lossless compressor from scratch.

    swarm check examples/problems/compress.py
    swarm run --problem examples/problems/compress.py --budget 1 --model claude-haiku-5-5

evaluate() gets the candidate's source and runs it itself, in two separate subprocesses (compress,
then decompress without access to the original), so the decompressor cannot cheat by remembering
the input. The program's own size counts against it, so embedding the corpus does not pay.
This is an example of the evaluate() hook, not a hardened sandbox.
"""

import ast
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

NAME = "compress"
TIMEOUT_S = 60

_MODULES = ("json.encoder", "json.decoder", "textwrap", "csv")
FORBIDDEN = {"zlib", "lzma", "bz2", "gzip", "zipfile", "tarfile", "compression", "zstandard",
             "brotli", "lz4", "shutil", "subprocess", "ctypes", "importlib", "os", "socket"}


def _corpus() -> bytes:
    return b"".join(Path(importlib.util.find_spec(m).origin).read_bytes() for m in _MODULES)


CORPUS = _corpus()

BRIEF = f"""\
Write a lossless compressor for Python source code, from scratch.

program.py defines two functions:
    compress(data: bytes) -> bytes
    decompress(blob: bytes) -> bytes
decompress(compress(data)) must equal data exactly. The test input is {len(CORPUS)} bytes: the
standard-library sources of {", ".join(_MODULES)} concatenated (Python
{sys.version_info.major}.{sys.version_info.minor}). compress and decompress run in separate
processes, each within {TIMEOUT_S} s.

Score = original size / (compressed size + size of program.py in bytes); higher is better. The
seed (no compression) scores just under 1.0; zlib at level 9 would reach about 3.7 if it were
allowed. Pure Python only: importing {", ".join(sorted(FORBIDDEN))} is rejected, as are
__import__ and exec/eval.
"""

SEED = """\
def compress(data: bytes) -> bytes:
    return data


def decompress(blob: bytes) -> bytes:
    return blob
"""

_COMPRESS = """\
import importlib.util, sys
spec = importlib.util.spec_from_file_location("candidate", "program.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
out = m.compress(open("input.bin", "rb").read())
if not isinstance(out, (bytes, bytearray)):
    sys.exit("compress() must return bytes")
open("packed.bin", "wb").write(bytes(out))
"""

_DECOMPRESS = """\
import importlib.util, sys
spec = importlib.util.spec_from_file_location("candidate", "program.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
out = m.decompress(open("packed.bin", "rb").read())
if not isinstance(out, (bytes, bytearray)):
    sys.exit("decompress() must return bytes")
open("output.bin", "wb").write(bytes(out))
"""


def _forbidden(program: str) -> str | None:
    tree = ast.parse(program)
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for n in names:
            if n.split(".")[0] in FORBIDDEN:
                return f"import of {n} is not allowed"
        if isinstance(node, ast.Name) and node.id in ("__import__", "exec", "eval", "open"):
            return f"use of {node.id} is not allowed"
    return None


def _step(cwd: Path, script: str) -> str | None:
    try:
        r = subprocess.run([sys.executable, "-I", "-c", script], cwd=cwd, capture_output=True,
                           text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return f"timed out after {TIMEOUT_S}s"
    return None if r.returncode == 0 else (r.stderr.strip()[-800:] or f"exit {r.returncode}")


def evaluate(program: str):
    try:
        bad = _forbidden(program)
    except SyntaxError as exc:
        return None, f"syntax error: {exc}"
    if bad:
        return None, bad
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        a, b = Path(a), Path(b)
        (a / "program.py").write_text(program)
        (a / "input.bin").write_bytes(CORPUS)
        if err := _step(a, _COMPRESS):
            return None, f"compress failed: {err}"
        packed = (a / "packed.bin").read_bytes()
        (b / "program.py").write_text(program)
        (b / "packed.bin").write_bytes(packed)
        if err := _step(b, _DECOMPRESS):
            return None, f"decompress failed: {err}"
        out = (b / "output.bin").read_bytes()
    if out != CORPUS:
        first = next((i for i, (x, y) in enumerate(zip(out, CORPUS)) if x != y), min(len(out), len(CORPUS)))
        return None, f"round trip differs at byte {first} (got {len(out)} bytes, expected {len(CORPUS)})"
    size = len(packed) + len(program.encode())
    return len(CORPUS) / size, (f"ratio {len(CORPUS) / size:.4f}: {len(CORPUS)} bytes -> "
                                f"{len(packed)} compressed + {len(program.encode())} program")
