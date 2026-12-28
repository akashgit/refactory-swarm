"""Benchmark: a CommonMark (0.31.2) Markdown-to-HTML converter written from scratch.

    swarm check benchmarks/commonmark.py

Data: the 652 examples of the CommonMark spec 0.31.2 (spec.commonmark.org, CC BY-SA 4.0),
downloaded at first use and never stored in this repo. Within each spec section, examples are
dealt in turn to visible, visible, validate, test: about 50% visible (graded by evaluate, given to
the agents in spec_examples.json), 25% hidden for validate (final-answer selection) and 25% hidden
for test (reported only, never used during a run).

Score: the fraction of examples whose output matches the reference HTML after normalisation.
Normalisation follows the spirit of the spec's own test normaliser: whitespace is collapsed outside
<pre> and around block tags, attributes are sorted, and character references are resolved. The
score is deterministic. BEST = 1.0, which mature implementations (cmark, commonmark.js) reach.
"""

from __future__ import annotations

import json
import re
from html import escape
from html.entities import name2codepoint
from html.parser import HTMLParser

from swarm.problems.kit import banned_use, cached_download, run_harness

NAME = "commonmark"
TIMEOUT_S = 60
BEST = 1.0
PER_EXAMPLE_S = 2.0

_SPEC = cached_download("https://spec.commonmark.org/0.31.2/spec.json",
                        "d431b29d97b6f73e69d547109cf5081578fac931e72afe95639ebe766c1b2a20",
                        "commonmark-0.31.2/spec.json")
EXAMPLES = json.loads(_SPEC.read_text(encoding="utf-8"))


def _split() -> dict[str, list[dict]]:
    parts: dict[str, list[dict]] = {"visible": [], "validate": [], "test": []}
    order = ("visible", "visible", "validate", "test")
    by_section: dict[str, list[dict]] = {}
    for ex in EXAMPLES:
        by_section.setdefault(ex["section"], []).append(ex)
    for section in by_section.values():
        for i, ex in enumerate(sorted(section, key=lambda e: e["example"])):
            parts[order[i % 4]].append(ex)
    return parts


SPLITS = _split()

FILES = {"spec_examples.json": json.dumps(
    [{k: ex[k] for k in ("example", "section", "markdown", "html")} for ex in SPLITS["visible"]],
    indent=1)}

BRIEF = f"""\
Implement a CommonMark 0.31.2 Markdown-to-HTML converter from scratch, in pure Python.

program.py defines `to_html(markdown: str) -> str`, which returns the HTML a reference CommonMark
implementation (cmark) produces: core CommonMark only, no extensions (no tables, strikethrough,
task lists or autolinks without angle brackets). Match cmark's output conventions, e.g.
`<p>a</p>\\n`, `<hr />\\n`, `<br />\\n`, `<img src="..." alt="..." />`, `<pre><code class="language-x">`,
entity and percent-encoding rules for link destinations.

Grading runs to_html on spec examples (at most {PER_EXAMPLE_S:g} s each) and counts the
fraction whose output matches the expected HTML after whitespace normalisation. You are graded on
{len(SPLITS["visible"])} visible examples. They are in spec_examples.json in your scratch directory
(fields: example, section, markdown, html), and feedback shows failures. The final answer is
chosen and reported on hidden examples from the same sections, so implement the spec. Do not
special-case examples.

Allowed imports: the standard library's re, html, html.entities, string, unicodedata,
urllib.parse, collections, itertools, functools, dataclasses, typing, enum. File, process and
network access (open, os, sys, io, subprocess, ...) and exec/eval are rejected.
"""

SEED = '''\
import html


def to_html(markdown: str) -> str:
    """A crude start: blank-line-separated blocks become paragraphs, text is escaped."""
    blocks = [b.strip() for b in markdown.split("\\n\\n") if b.strip()]
    return "".join(f"<p>{html.escape(b, quote=False)}</p>\\n" for b in blocks)
'''

_HARNESS = f"""\
import json, signal, importlib.util
spec = importlib.util.spec_from_file_location("candidate", "program.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
cases = json.load(open("cases.json"))
def _alarm(signum, frame):
    raise TimeoutError
signal.signal(signal.SIGALRM, _alarm)
out = []
for md in cases:
    try:
        signal.setitimer(signal.ITIMER_REAL, {PER_EXAMPLE_S})
        h = m.to_html(md)
        signal.setitimer(signal.ITIMER_REAL, 0)
        out.append(h if isinstance(h, str) else None)
    except BaseException as exc:
        signal.setitimer(signal.ITIMER_REAL, 0)
        out.append({{"error": type(exc).__name__ + ": " + str(exc)[:200]}})
json.dump(out, open("out.json", "w"))
"""

# ── HTML normalisation (compare structure, not incidental whitespace) ───────────────────────

_BLOCK = {"article", "header", "aside", "hgroup", "blockquote", "hr", "iframe", "body", "li",
          "map", "button", "object", "canvas", "ol", "caption", "output", "col", "p",
          "colgroup", "pre", "dd", "progress", "dir", "section", "dl", "script", "div",
          "table", "dt", "tbody", "fieldset", "tfoot", "figcaption", "th", "figure", "thead",
          "footer", "tr", "form", "ul", "h1", "h2", "h3", "h4", "h5", "h6", "video", "nav",
          "audio", "td"}
_WS = re.compile(r"\s+")


class _Normaliser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.last = "starttag"
        self.last_tag = ""
        self.in_pre = False

    def _rstrip(self) -> None:
        if self.out:
            self.out[-1] = self.out[-1].rstrip()

    def handle_data(self, data: str) -> None:
        after_tag = self.last in ("starttag", "endtag")
        if after_tag and self.last_tag == "br":
            data = data.lstrip("\n")
        if not self.in_pre:
            data = _WS.sub(" ", data)
            if after_tag and self.last_tag in _BLOCK:
                data = data.lstrip() if self.last == "starttag" else data.strip()
        self.out.append(data)
        self.last = "data"

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "pre":
            self.in_pre = True
        if tag in _BLOCK:
            self._rstrip()
        s = "<" + tag
        for k, v in sorted(attrs, key=lambda a: (a[0], a[1] or "")):
            s += f' {k}="{escape(v, quote=True)}"' if v is not None else f" {k}"
        self.out.append(s + ">")
        self.last_tag, self.last = tag, "starttag"

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)
        self.last = "endtag"

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre":
            self.in_pre = False
        elif tag in _BLOCK:
            self._rstrip()
        self.out.append(f"</{tag}>")
        self.last_tag, self.last = tag, "endtag"

    def handle_comment(self, data: str) -> None:
        self.out.append(f"<!--{data}-->")
        self.last = "comment"

    def handle_decl(self, data: str) -> None:
        self.out.append(f"<!{data}>")
        self.last = "decl"

    unknown_decl = handle_decl

    def handle_pi(self, data: str) -> None:
        self.out.append(f"<?{data}>")
        self.last = "pi"

    def _char(self, c: str | None, fallback: str) -> None:
        self.out.append(fallback if c is None else
                        {"<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;"}.get(c, c))
        self.last = "ref"

    def handle_entityref(self, name: str) -> None:
        cp = name2codepoint.get(name)
        self._char(chr(cp) if cp is not None else None, f"&{name};")

    def handle_charref(self, name: str) -> None:
        try:
            c = chr(int(name[1:], 16) if name[:1] in "xX" else int(name))
        except (ValueError, OverflowError):
            c = None
        self._char(c, f"&#{name};")


_CHUNK = re.compile(r"(<!\[CDATA\[.*?\]\]>|<[^>]*>|[^<]+)", re.S)


def normalise(html: str) -> str:
    p = _Normaliser()
    try:
        for m in _CHUNK.finditer(html):
            chunk = m.group(0)
            if chunk.startswith("<![CDATA["):
                p.out.append(chunk)
            else:
                p.feed(chunk)
        p.close()
    except Exception:  # unparseable output: compare it verbatim
        return html.strip()
    return "".join(p.out).strip()


_EXPECTED = {ex["example"]: normalise(ex["html"]) for ex in EXAMPLES}

# ── grading ──────────────────────────────────────────────────────────────────


def _grade(program: str, split: str, detail: bool):
    if bad := banned_use(program):
        return None, bad
    cases = SPLITS[split]
    outs, err = run_harness(program, _HARNESS,
                            {"cases.json": json.dumps([ex["markdown"] for ex in cases])},
                            timeout_s=TIMEOUT_S)
    if err:
        return None, f"program failed: {err}"
    passed: dict[str, list[int]] = {}
    failures = []
    errors = 0
    for ex, got in zip(cases, outs):
        ok = isinstance(got, str) and normalise(got) == _EXPECTED[ex["example"]]
        if isinstance(got, dict):
            errors += 1
        tally = passed.setdefault(ex["section"], [0, 0])
        tally[0] += ok
        tally[1] += 1
        if not ok:
            failures.append((ex, got))
    n_pass = sum(p for p, _ in passed.values())
    score = n_pass / len(cases)
    if not detail:
        return score, f"{n_pass}/{len(cases)} hidden examples pass"
    lines = [f"{n_pass}/{len(cases)} visible examples pass ({score:.3f}); "
             f"{errors} raised an error or timed out."]
    weak = sorted(passed.items(), key=lambda kv: kv[1][0] / kv[1][1])
    lines.append("By section (pass/total), weakest first: "
                 + "; ".join(f"{s} {p}/{t}" for s, (p, t) in weak))
    for ex, got in failures[:3]:
        shown = got.get("error") if isinstance(got, dict) else got
        lines.append(f"\nExample {ex['example']} ({ex['section']}):\nmarkdown: {ex['markdown']!r}\n"
                     f"expected: {ex['html']!r}\ngot:      {str(shown)[:400]!r}")
    return score, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "visible", detail=True)


def validate(program: str):
    return _grade(program, "validate", detail=False)


def test(program: str):
    return _grade(program, "test", detail=False)
