#!/usr/bin/env python3
"""Verify the java_build benchmark items against their reference builds.

For every item under items/{train,holdout,hard}/<name>/ this script copies tree/ to
a fresh temporary directory, runs the item's reference.sh there (JDK prepended
to PATH, args from item.json as positional parameters, item.json stdin piped
in) and checks that stdout equals expected.txt byte for byte.

It also checks item structure and tree hygiene (no compiled classes or build
output directories left in tree/, except where an item ships them on purpose;
see INTENTIONAL_BUILD_OUTPUT).

Usage (stdlib only):
    python3 -I verify_items.py                 # verify all items once
    python3 -I verify_items.py --repeat 2      # run each item twice (determinism)
    python3 -I verify_items.py --lang C        # run under LANG=C / LC_ALL=C
    python3 -I verify_items.py flat jpms_module
    python3 -I verify_items.py --write-expected NAME...   # regenerate expected.txt

Exit status is non-zero if any item fails.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ITEMS_DIR = HERE / "items"
SPLITS = ("train", "holdout", "hard")
REQUIRED_ENTRIES = {"tree", "item.json", "expected.txt", "reference.sh"}
DEFAULT_JDK_BIN = "/opt/homebrew/opt/openjdk/bin"
BUILD_OUTPUT_DIRS = {"out", "target", "build", "bin", ".gradle"}
# (split, item) -> top-level tree dirs whose build output is part of the item.
# hard/stale_target deliberately ships a stale Maven target/ (old classes, old
# jar, stale generated sources) as a trap.
INTENTIONAL_BUILD_OUTPUT = {("hard", "stale_target"): {"target"}}
TIMEOUT_SECONDS = 120


@dataclass
class Item:
    split: str
    name: str
    path: Path

    @property
    def tree(self) -> Path:
        return self.path / "tree"


@dataclass
class Result:
    item: Item
    ok: bool = True
    seconds: float = 0.0
    notes: list[str] = field(default_factory=list)

    def fail(self, note: str) -> None:
        self.ok = False
        self.notes.append(note)


def discover(names: list[str]) -> list[Item]:
    items = []
    for split in SPLITS:
        split_dir = ITEMS_DIR / split
        if not split_dir.is_dir():
            continue
        for p in sorted(split_dir.iterdir()):
            if p.is_dir() and (not names or p.name in names):
                items.append(Item(split, p.name, p))
    if names:
        missing = set(names) - {i.name for i in items}
        if missing:
            sys.exit(f"unknown item(s): {', '.join(sorted(missing))}")
    return items


def load_spec(item: Item) -> tuple[list[str], str]:
    spec = json.loads((item.path / "item.json").read_text(encoding="utf-8"))
    if set(spec) != {"args", "stdin"}:
        raise ValueError(f"item.json keys must be exactly args/stdin, got {sorted(spec)}")
    args, stdin = spec["args"], spec["stdin"]
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ValueError("item.json 'args' must be a list of strings")
    if not isinstance(stdin, str):
        raise ValueError("item.json 'stdin' must be a string")
    return args, stdin


def check_structure(item: Item, result: Result, write_expected: bool) -> None:
    entries = {p.name for p in item.path.iterdir()}
    if write_expected:
        entries.add("expected.txt")
    if entries != REQUIRED_ENTRIES:
        extra = sorted(entries - REQUIRED_ENTRIES)
        missing = sorted(REQUIRED_ENTRIES - entries)
        result.fail(f"item dir entries wrong (extra={extra}, missing={missing})")
    if not item.tree.is_dir():
        return
    allowed = INTENTIONAL_BUILD_OUTPUT.get((item.split, item.name), set())
    for p in item.tree.rglob("*"):
        rel = p.relative_to(item.tree)
        if rel.parts[0] in allowed:
            continue
        if p.is_dir() and p.name in BUILD_OUTPUT_DIRS:
            result.fail(f"build output dir in tree: {rel}")
        elif p.is_file() and p.suffix == ".class":
            result.fail(f"compiled class in tree: {rel}")


def run_reference(item: Item, args: list[str], stdin: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory(prefix=f"java_build_{item.name}_") as tmp:
        work = Path(tmp) / "tree"
        shutil.copytree(item.tree, work, symlinks=True)
        return subprocess.run(
            ["sh", str(item.path / "reference.sh"), *args],
            cwd=work,
            input=stdin.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            timeout=TIMEOUT_SECONDS,
        )


def first_difference(expected: bytes, actual: bytes) -> str:
    exp_lines = expected.decode("utf-8", "replace").splitlines()
    act_lines = actual.decode("utf-8", "replace").splitlines()
    for n, (e, a) in enumerate(zip(exp_lines, act_lines), start=1):
        if e != a:
            return f"line {n}: expected {e!r}, got {a!r}"
    if len(exp_lines) != len(act_lines):
        return f"expected {len(exp_lines)} lines, got {len(act_lines)}"
    return "trailing bytes/newline differ"


def verify(item: Item, env: dict[str, str], repeat: int, write_expected: bool) -> Result:
    result = Result(item)
    check_structure(item, result, write_expected)
    try:
        args, stdin = load_spec(item)
    except (OSError, ValueError) as exc:
        result.fail(f"bad item.json: {exc}")
        return result

    expected_path = item.path / "expected.txt"
    outputs: list[bytes] = []
    start = time.monotonic()
    for run in range(1, repeat + 1):
        try:
            proc = run_reference(item, args, stdin, env)
        except subprocess.TimeoutExpired:
            result.fail(f"run {run}: timed out after {TIMEOUT_SECONDS}s")
            break
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
            result.fail(f"run {run}: exit {proc.returncode}: {' | '.join(err)}")
            break
        outputs.append(proc.stdout)
    result.seconds = (time.monotonic() - start) / max(1, len(outputs))

    if not result.ok or not outputs:
        return result
    if any(o != outputs[0] for o in outputs[1:]):
        result.fail(f"non-deterministic: {first_difference(outputs[0], next(o for o in outputs if o != outputs[0]))}")
        return result
    actual = outputs[0]
    try:
        actual.decode("utf-8")
    except UnicodeDecodeError as exc:
        result.fail(f"stdout is not valid UTF-8: {exc}")
        return result

    if write_expected:
        expected_path.write_bytes(actual)
        result.notes.append(f"wrote expected.txt ({len(actual)} bytes)")
        return result
    if not expected_path.is_file():
        result.fail("expected.txt missing")
        return result
    expected = expected_path.read_bytes()
    if actual != expected:
        result.fail(f"stdout mismatch: {first_difference(expected, actual)}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("items", nargs="*", help="item names to check (default: all)")
    parser.add_argument("--repeat", type=int, default=1, help="runs per item; outputs must be identical")
    parser.add_argument("--jdk-bin", default=os.environ.get("JAVA_BUILD_JDK_BIN", DEFAULT_JDK_BIN),
                        help=f"directory with javac/java/jar (default {DEFAULT_JDK_BIN})")
    parser.add_argument("--lang", help="set LANG and LC_ALL to this value for the reference runs")
    parser.add_argument("--write-expected", action="store_true",
                        help="write the reference stdout to expected.txt instead of comparing")
    opts = parser.parse_args()

    jdk_bin = Path(opts.jdk_bin)
    if not (jdk_bin / "javac").exists():
        sys.exit(f"javac not found in {jdk_bin}")
    env = dict(os.environ)
    env["PATH"] = f"{jdk_bin}{os.pathsep}{env.get('PATH', '')}"
    for var in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH"):
        env.pop(var, None)
    if opts.lang is not None:
        env["LANG"] = env["LC_ALL"] = opts.lang

    items = discover(opts.items)
    if not items:
        sys.exit(f"no items found under {ITEMS_DIR}")

    results = [verify(item, env, max(1, opts.repeat), opts.write_expected) for item in items]

    name_w = max(len(r.item.name) for r in results)
    print(f"{'split':<8} {'item':<{name_w}}  {'status':<6} {'time':>6}  notes")
    print(f"{'-' * 8} {'-' * name_w}  {'-' * 6} {'-' * 6}  {'-' * 5}")
    for r in results:
        status = "PASS" if r.ok else "FAIL"
        notes = "; ".join(r.notes)
        print(f"{r.item.split:<8} {r.item.name:<{name_w}}  {status:<6} {r.seconds:>5.2f}s  {notes}")
    failed = sum(not r.ok for r in results)
    print(f"\n{len(results) - failed}/{len(results)} passed"
          + (f" (each run {opts.repeat}x)" if opts.repeat > 1 else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
