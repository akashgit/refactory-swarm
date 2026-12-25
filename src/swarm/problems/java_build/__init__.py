"""Java build: write one build.sh that compiles and runs any small Java source tree.

A generalization of Refactory v2's `java_build_pack`. Six train trees are visible to agents (and
graded by `evaluate`); twelve holdout trees with new layouts are split into validation (seen only
by the global layer) and test (reported only).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ... import sandbox
from ...problem import EvalResult

ITEMS = Path(__file__).parent / "items"


def _jdk_bin() -> str:
    for cand in ("/opt/homebrew/opt/openjdk/bin", "/usr/local/opt/openjdk/bin"):
        if (Path(cand) / "javac").exists():
            return cand
    found = shutil.which("javac")
    return str(Path(found).resolve().parent) if found else "/usr/bin"


JDK_BIN = _jdk_bin()
PATH = f"{JDK_BIN}:/usr/bin:/bin:/usr/sbin:/sbin"

BRIEF = f"""\
# Problem: java_build

Write ONE POSIX shell script, `build.sh`, that builds and runs *any* small Java source tree of the
kind a developer hands over: flat sources, Maven or Gradle layouts, multi-module projects, resources,
dependency jars, service loaders, non-default source encodings, Java modules, test sources that must
not be compiled, and so on. The script is graded on trees it has never seen, so it must work from
what it finds in the tree, not from knowledge of particular examples.

How the grader runs it, for each tree:
- the tree is copied to a fresh directory, which is the current directory when the script runs;
- it runs `sh /path/to/build.sh ARG1 ARG2 ...`: the positional parameters are the program's
  arguments and must reach `main` unchanged (they may contain spaces or glob characters);
- the program's stdin is the script's stdin;
- the script's stdout must be exactly what the program prints (compare is exact, apart from
  trailing whitespace at the very end). Send all build noise to stderr or nowhere.
- 60 s limit per tree. PATH is `{PATH}` (JDK 27: javac, java, jar; plus sh, find, sed, awk,
  grep, sort and the usual Unix tools). There is NO Maven, NO Gradle and NO network: build files
  such as pom.xml or build.gradle are only metadata the script may read (main class, source
  directories, encodings, modules, dependencies in the tree).

Score = fraction of trees whose output is correct. The visible example trees (with their expected
output) are in ./examples/ in your scratch directory; `sh run_example.sh <name> <build.sh>` runs one
exactly as the grader does. The hidden trees differ from the examples, so think about the general
class of Java projects, not just the examples.
"""

SEED = """\
#!/bin/sh
# Compile every .java file and run Main.
set -e
mkdir -p out
javac -d out $(find . -name '*.java') 1>&2
java -cp out Main "$@"
"""

RUN_EXAMPLE = """\
#!/bin/sh
# usage: sh run_example.sh <example-name> <path/to/build.sh>
set -e
name="$1"; script="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
cp -R "$here/examples/$name/tree/." "$work/"
args=$(python3 -c 'import json,sys,shlex; print(" ".join(shlex.quote(a) for a in json.load(open(sys.argv[1]))["args"]))' "$here/examples/$name/item.json")
python3 -c 'import json,sys; sys.stdout.write(json.load(open(sys.argv[1])).get("stdin",""))' "$here/examples/$name/item.json" > "$work/.stdin"
cd "$work"
eval "sh \\"$script\\" $args" < .stdin > "$work/.stdout" || echo "(build.sh exited $?)" >&2
if [ "$(cat "$work/.stdout")" = "$(cat "$here/examples/$name/expected.txt")" ]; then echo PASS; else
  echo FAIL; echo "--- got:"; head -c 1500 "$work/.stdout"; echo; echo "--- expected:";
  head -c 1500 "$here/examples/$name/expected.txt"; echo; fi
"""


@dataclass
class Item:
    name: str
    root: Path
    args: list[str]
    stdin: str
    expected: str


def _load(split_dir: Path) -> list[Item]:
    items = []
    for d in sorted(p for p in split_dir.iterdir() if p.is_dir()):
        meta = json.loads((d / "item.json").read_text())
        items.append(Item(d.name, d, list(meta.get("args", [])), meta.get("stdin", "") or "",
                          (d / "expected.txt").read_text(encoding="utf-8")))
    return items


class JavaBuildProblem:
    name = "java_build"
    artifact_name = "build.sh"
    artifact_language = "sh"
    scratch_tool = "bash"
    has_holdout = True
    eval_timeout_s = 60
    brief = BRIEF
    seed = SEED
    scratch_env = {"PATH": PATH, "JAVA_HOME": str(Path(JDK_BIN).parent)}
    _sem: asyncio.Semaphore | None = None

    def __init__(self, hard: bool = False, mixed: bool = False) -> None:
        self.train = _load(ITEMS / "train")
        holdout = _load(ITEMS / "holdout")
        self.val = holdout[0::2]
        self.test_items = holdout[1::2]
        if hard:
            # java_build_hard: validation and test each get half of the original holdout plus half
            # of the harder trees (filtering, annotation processors, Kotlin DSL, JPMS multi-module...).
            extra = _load(ITEMS / "hard")
            self.name = "java_build_hard"
            self.val = self.val + extra[0::2]
            self.test_items = self.test_items + extra[1::2]
        if mixed:
            # java_build_mixed: half of the hard trees join train, so the local grader does not
            # saturate after one candidate; validation and test split the remaining hard trees.
            extra = _load(ITEMS / "hard")
            self.name = "java_build_mixed"
            self.train = self.train + extra[0::2]
            rest = extra[1::2]
            self.val = self.val + rest[0::2]
            self.test_items = self.test_items + rest[1::2]

    def _semaphore(self) -> asyncio.Semaphore:
        if JavaBuildProblem._sem is None:
            JavaBuildProblem._sem = asyncio.Semaphore(4)
        return JavaBuildProblem._sem

    async def _run_item(self, script: str, item: Item) -> tuple[bool, str]:
        async with self._semaphore():
            with tempfile.TemporaryDirectory(prefix="swarm-java-") as tmp:
                root = Path(tmp)
                shutil.copytree(item.root / "tree", root / "tree")
                (root / "build.sh").write_text(script, encoding="utf-8")
                res = await sandbox.run(
                    ["/bin/sh", str(root / "build.sh"), *item.args], cwd=root / "tree",
                    timeout_s=self.eval_timeout_s, env=dict(self.scratch_env),
                    stdin=item.stdin,
                )
        if res.timed_out:
            return False, f"{item.name}: timed out"
        if res.stdout.rstrip() == item.expected.rstrip():
            return True, f"{item.name}: PASS"
        got, exp = res.stdout.splitlines(), item.expected.splitlines()
        first = next((i for i in range(max(len(got), len(exp)))
                      if i >= len(got) or i >= len(exp) or got[i] != exp[i]), 0)
        g = got[first] if first < len(got) else "<missing>"
        e = exp[first] if first < len(exp) else "<extra output>"
        return False, (f"{item.name}: FAIL (exit {res.returncode}); first difference at line "
                       f"{first + 1}: got {g[:200]!r}, expected {e[:200]!r}; stderr tail: "
                       f"{sandbox.tail(res.stderr, 600)!r}")

    async def _grade(self, script: str, items: list[Item], detail: bool) -> EvalResult:
        if not script.strip():
            return EvalResult(0.0, False, "empty script")
        results = await asyncio.gather(*(self._run_item(script, it) for it in items))
        passed = sum(ok for ok, _ in results)
        score = passed / len(items)
        lines = [msg for _, msg in results] if detail else [
            f"{it.name}: {'PASS' if ok else 'FAIL'}" for it, (ok, _) in zip(items, results)]
        return EvalResult(score, True, f"{passed}/{len(items)} trees correct.\n" + "\n".join(lines),
                          {"passed": passed, "total": len(items),
                           "items": {it.name: ok for it, (ok, _) in zip(items, results)}})

    async def evaluate(self, artifact: str) -> EvalResult:
        return await self._grade(artifact, self.train, detail=True)

    async def validate(self, artifact: str) -> EvalResult | None:
        return await self._grade(artifact, self.val, detail=False)

    async def test(self, artifact: str) -> EvalResult | None:
        return await self._grade(artifact, self.test_items, detail=False)

    def workspace(self, root: Path) -> None:
        ex = root / "examples"
        for it in self.train:
            dest = ex / it.name
            shutil.copytree(it.root / "tree", dest / "tree")
            shutil.copy(it.root / "item.json", dest / "item.json")
            shutil.copy(it.root / "expected.txt", dest / "expected.txt")
        (root / "run_example.sh").write_text(RUN_EXAMPLE)
