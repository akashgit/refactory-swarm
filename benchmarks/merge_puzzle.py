"""Benchmark: an original single-player stochastic puzzle, "triple stacks" (discrete planning
under uncertainty).

    uv run swarm check benchmarks/merge_puzzle.py

Rules (full statement in BRIEF). Five columns hold stacks of at most six pieces; a piece is a
level 1, 2, 3, ... Each turn a random piece (level 1, 2 or 3 with probabilities 0.6, 0.3, 0.1)
must be dropped on top of a column; the next piece is shown. Three equal pieces fuse into one
piece a level higher: either the top three of the column just played (vertical) or its top and
the tops of two neighbouring columns forming three adjacent columns (horizontal). Fusions chain on
the column just played; the k-th fusion of a move scores k * 3^L for three pieces of level L. A
full column only accepts a drop that fuses; the game ends when no column accepts the piece, or
after 500 moves. Score = points.

Design. Written for this benchmark; it is not a clone of 2048, Threes, Drop7, Tetris or Candy
Crush (no sliding, no gravity grid, no line clears). It shares the generic "three equal pieces fuse
into the next level" idea with Triple Town-style games, but the board mechanics (stacks where only
the tops interact, vertical and adjacent-column triples, chain multipliers, full columns that
only accept fusing drops) are its own. Earlier prototypes that failed the headroom criteria (in
tests/test_bench_merge_puzzle.py): pair fusion in stacks (a 1-ply heuristic was within 4-37% of
expectimax) and "clear the top pieces that sum to 10" (even always playing column 0 survived).

Splits: 24 games each with secret seeds (salted strings below, never shown to agents). evaluate =
visible (per-game feedback), validate = hidden A, test = hidden B (aggregate feedback only).
Split score = mean game score. Piece sequences do not depend on the moves.

Grading. Programs must pass kit.strict_use (allowlisted imports, plus merge_sim). The game runs in
a harness process (`run_harness`); the candidate's move() runs in a separate child process, in its
own subdirectory with no file shared with the harness, that only receives the observable state
(board, current piece, next piece, score, move number) as JSON over a pipe and returns one line
per move. The seeds, the RNG and future pieces never exist in the candidate's process. The
harness deletes its job file before starting the child, reads every reply strictly (at most
4096 bytes, exactly one of -1, 0, 1, 2, 3, 4, nothing extra; anything else makes the program
invalid) and records the choices. Its result is signed with an HMAC key that only the harness
and this process know; here the signature is checked and every game is replayed from its seed
and the recorded choices, so the scores are computed from scratch in this process and averaged
over exactly N_GAMES. The child starts with DETERMINISM_PRELUDE, PYTHONHASHSEED=0 and one BLAS
thread. The whole split must finish within TIMEOUT_S of wall time, otherwise the program is
invalid; the child also gets a CPU-time rlimit, and run_harness kills the whole session
afterwards.

BEST = the REFERENCE policy's evaluate score: depth-3 expectimax (the current piece, the shown
next piece, then an expectation over the unknown third piece), expanding only the 4 best moves by
a one-ply evaluation at the first two levels, with a memoised board evaluation whose 9 weights
were tuned by a (1+1)-ES on training games disjoint from the splits. It reaches the 500-move cap
in every game, so better play shows up as more and longer fusion chains; it is not optimal (the
full-width search scored about the same, and a better evaluation or deeper search can beat it).
Measured numbers (seed / random / greedy / OBVIOUS / 2-ply / REFERENCE, timings) are in the test
file.
Not a sandbox: banned_use stops casual file access, not a determined adversary (the process
separation is what protects the hidden games).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from swarm.problems.kit import DETERMINISM_PRELUDE, STRICT_RULES, run_harness, strict_use

NAME = "merge_puzzle"
TIMEOUT_S = 60             # hard wall-clock limit per grading call (one split, 24 games)
SCALE = "linear"
N_GAMES = 24
BEST = 12468.4            # REFERENCE under evaluate (tests/test_bench_merge_puzzle.py)
_SALT = "eed38e87e53db96f5606979c180d1ef6"   # secret: game seeds are f"{_SALT}:{split}:{k}"

SIM_SRC = '''\
"""Triple stacks: the exact rules used by the grader. Simulate locally with
play_game(move, seed, reset); any hashable seed works (the graded seeds are secret).
program.py may import this module when it is graded."""
import operator
import random

COLS = 5            # columns 0..4, left to right
HEIGHT = 6          # at most 6 pieces per column
MAX_MOVES = 500


def draw(rng):
    """A random piece: level 1 (p = 0.6), 2 (p = 0.3) or 3 (p = 0.1)."""
    r = rng.random()
    return 1 if r < 0.6 else (2 if r < 0.9 else 3)


def drop(board, c, p):
    """Return (board after dropping piece p on column c, points scored). No legality check.
    board is a tuple of COLS tuples, each listing a column's pieces from bottom to top."""
    cols = [list(col) for col in board]
    cols[c].append(p)
    points = chain = 0
    while True:
        col = cols[c]
        level = col[-1]
        if len(col) >= 3 and col[-2] == level and col[-3] == level:      # vertical triple
            del col[-2:]
            col[-1] = level + 1
        else:                                                           # horizontal triple
            for a, b in ((c - 2, c - 1), (c - 1, c + 1), (c + 1, c + 2)):
                if (a >= 0 and b < COLS and cols[a] and cols[b]
                        and cols[a][-1] == level and cols[b][-1] == level):
                    cols[a].pop()
                    cols[b].pop()
                    col[-1] = level + 1
                    break
            else:
                break
        chain += 1
        points += chain * 3 ** level
    return tuple(tuple(col) for col in cols), points


def legal_moves(board, p):
    """Columns that accept piece p: any column with fewer than HEIGHT pieces, and a full column
    if the drop fuses at least once and leaves it with at most HEIGHT pieces."""
    out = []
    for c in range(COLS):
        if len(board[c]) < HEIGHT:
            out.append(c)
        else:
            nb, pts = drop(board, c, p)
            if pts > 0 and len(nb[c]) <= HEIGHT:
                out.append(c)
    return out


def play_game(move, seed, reset=None):
    """Play one game; move(state) -> column. Returns the raw outcome."""
    rng = random.Random(seed)
    board = ((),) * COLS
    piece, nxt = draw(rng), draw(rng)
    score, illegal = 0, 0
    if reset is not None:
        reset()
    end, moves = "move cap", MAX_MOVES
    for m in range(MAX_MOVES):
        legal = legal_moves(board, piece)
        if not legal:
            end, moves = "no legal move", m
            break
        c = move({"board": board, "piece": piece, "next": nxt, "score": score, "move": m})
        try:
            c = -1 if isinstance(c, bool) else operator.index(c)
        except TypeError:
            c = -1
        if c not in legal:
            c = legal[0]                # an illegal or non-integer choice plays the first legal column
            illegal += 1
        board, pts = drop(board, c, piece)
        score += pts
        piece, nxt = nxt, draw(rng)
    return {"score": score, "moves": moves, "end": end, "illegal": illegal,
            "max_level": max((max(col) for col in board if col), default=0),
            "board": [list(col) for col in board]}
'''

_SIM: dict = {}
exec(compile(SIM_SRC, "merge_sim.py", "exec"), _SIM)
FILES = {"merge_sim.py": SIM_SRC}

BRIEF = f"""\
Play a single-player stochastic puzzle, "triple stacks", for as many points as possible.
program.py defines
    move(state) -> int
which is called once per turn and returns the column to drop the current piece on.

Rules (exact code in merge_sim.py, provided).
- Board: 5 columns (0 to 4, left to right). Each holds a stack of at most 6 pieces. A piece is
  a positive integer, its level. The board starts empty.
- Each turn a random piece arrives: level 1, 2 or 3 with probabilities 0.6, 0.3 and 0.1,
  independent of everything else. You see the current piece and the next one; later pieces are
  unknown.
- You drop the current piece on top of a column c. Then, on column c only, repeat:
    1. vertical: if the top three pieces of c are equal (level L), they fuse into one piece of
       level L + 1 on top of c;
    2. otherwise horizontal: if the top piece of c (level L) equals the top pieces of two other
       columns that form three adjacent columns with c, checked in the order (c-2, c-1),
       (c-1, c+1), (c+1, c+2), those two top pieces are removed and the top of c becomes L + 1;
    3. otherwise stop.
  The k-th fusion of a move (k = 1, 2, ...) scores k * 3^L, where L is the level of the three
  fused pieces. Example: columns 0, 1, 2 hold [2], [2, 1, 1], [2] and you drop a 1 on column 1.
  The three 1s fuse into a 2 (3 points), so column 1 is [2, 2]; its top 2 and the tops of
  columns 0 and 2 then fuse horizontally: columns 0 and 2 lose their 2s and column 1 becomes
  [2, 3] (2 * 9 = 18 points, 21 for the move).
- Legal moves: any column with fewer than 6 pieces, and a full column only if the drop fuses at
  least once and leaves at most 6 pieces in it. If move() returns anything other than a legal
  column (an int; numpy integers are accepted, bool is not), the lowest-numbered legal column is
  played instead.
- The game ends when no column accepts the current piece, or after 500 moves. Score = total
  points.
A split's score is the mean over its {N_GAMES} games. evaluate uses {N_GAMES} fixed games and reports each
one. The hidden checks use two other sets of {N_GAMES} games from the same distribution (different
secret seeds), so tuning to the visible games does not help.

State passed to move(): a dict with
    "board": tuple of 5 tuples of ints, each column from bottom to top, e.g. ((3, 2), (), (1,), ...)
    "piece": the current piece (int), "next": the next piece (int),
    "score": points so far (int), "move": number of moves played so far (0..499).
It is a fresh copy every turn; changing it has no effect.

Rules for the program. move(state) must return a column; an exception makes the program
invalid. Module-level state is allowed; if program.py defines reset(), it is called before each
game. The games of a split run in a fixed order in one process, separate from the game itself.
{STRICT_RULES} You may also import merge_sim (provided). Also refused: numpy raw-memory access
(as_strided, byte_bounds, __array_interface__, __array_struct__, __dlpack__, also in strings).
Compute limit: all {N_GAMES} games of a split (up to {N_GAMES * 500} calls to move) must finish within
{TIMEOUT_S} s of wall time on the grading machine, or the program is invalid. The grading machine
may be slower than the machine that runs your scratch code: size any lookahead using the time
reported in your own evaluate feedback, and leave a wide margin.
Files: merge_sim.py holds the exact rules: drop(board, c, p), legal_moves(board, p), and
play_game(move, seed, reset=None) to play any number of games locally (any seed; the graded seeds
are secret). It is also next to program.py when graded, so program.py may import it.
The seed program always plays the lowest-numbered legal column and scores about 150.
"""

SEED = '''\
def move(state):
    return 0        # column 0; when column 0 does not accept the piece, the lowest legal column is played
'''

# The policy server runs in the candidate's process (untrusted). It converts move's return value
# as documented (an int 0..4, anything else -1 = "illegal") and sends it as text; the harness
# re-checks it.
_SERVER = DETERMINISM_PRELUDE + r'''
import importlib.util, json, operator, os, sys, traceback
_out, _inp = sys.stdout, sys.stdin
sys.stdout = sys.stderr
sys.path.insert(0, os.getcwd())


def _send(s):
    _out.write(s + "\n")
    _out.flush()


def _fail(prefix):
    _text = prefix + traceback.format_exc(limit=-4)
    if len(_text) > 1500:
        _text = _text[:800] + " [...] " + _text[-700:]
    _send("E " + json.dumps(_text))
    raise SystemExit(0)


try:
    _spec = importlib.util.spec_from_file_location("program", "program.py")
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["program"] = _mod
    _spec.loader.exec_module(_mod)
except BaseException:
    _fail("importing program.py failed: ")
_move = getattr(_mod, "move", None)
_reset = getattr(_mod, "reset", None)
if not callable(_move):
    _send("E " + json.dumps("program.py must define a function move(state)"))
    raise SystemExit(0)
_send("OK")
for _line in _inp:
    if _line[0] == "R":
        if callable(_reset):
            try:
                _reset()
            except BaseException:
                _fail("reset() raised: ")
        _send("OK")
        continue
    _s = json.loads(_line[2:])
    _state = {"board": tuple(tuple(c) for c in _s["board"]), "piece": _s["piece"],
              "next": _s["next"], "score": _s["score"], "move": _s["move"]}
    try:
        _a = _move(_state)
    except BaseException:
        _fail("move(state) raised: ")
    try:
        _c = -1 if isinstance(_a, bool) else int(operator.index(_a))
    except BaseException:
        _c = -1
    _send(str(_c) if 0 <= _c < 5 else "-1")
'''

# The harness (trusted) owns the game. It reads every reply strictly (size cap, exactly one of
# -1, 0, 1, 2, 3, 4, nothing extra) and records the choices. Its result is signed with a key the
# policy process never sees; the parent verifies the signature and replays every game from its
# seed and the recorded choices.
_DRIVER = r'''
import hashlib, hmac, json, os, resource, select, subprocess, sys, time

job = json.load(open("job.json"))
os.remove("job.json")                     # nothing secret is left on disk for the child
KEY = job["key"].encode()
t0 = time.monotonic()
deadline = t0 + job["limit"]
os.mkdir("policy")                        # the child's own directory: no file is shared with it
for _name in ("program.py", "merge_sim.py"):
    os.replace(_name, os.path.join("policy", _name))
MAX_LINE = 4096
CHOICES = {"-1": -1, "0": 0, "1": 1, "2": 2, "3": 3, "4": 4}


def _limit():
    resource.setrlimit(resource.RLIMIT_CPU, (job["cpu"], job["cpu"] + 1))
    # Linux: a user namespace of its own leaves the child no capabilities over this process,
    # so even code that escaped the static checks cannot ptrace it or read /proc/<ppid>/mem.
    if hasattr(os, "unshare"):
        try:
            os.unshare(os.CLONE_NEWUSER)
        except OSError:
            pass


proc = subprocess.Popen([sys.executable, "-s", "-P", "-c", job["server"]], cwd="policy",
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        preexec_fn=_limit)
fd = proc.stdout.fileno()
buf = [b""]
choices = []


class Fail(Exception):
    pass


def readline():
    while b"\n" not in buf[0]:
        if len(buf[0]) > MAX_LINE:
            raise Fail("malformed: a reply longer than 4096 bytes")
        left = deadline - time.monotonic()
        if left <= 0:
            raise Fail("timeout")
        ready, _, _ = select.select([fd], [], [], left)
        if not ready:
            raise Fail("timeout")
        chunk = os.read(fd, 65536)
        if not chunk:
            raise Fail("dead")
        buf[0] += chunk
    line, _, buf[0] = buf[0].partition(b"\n")
    if len(line) > MAX_LINE:
        raise Fail("malformed: a reply longer than 4096 bytes")
    try:
        text = line.decode("ascii")
    except UnicodeDecodeError:
        raise Fail("malformed: a reply that is not ASCII text")
    if text.startswith("E "):
        raise Fail(text)
    return text


def send(text):
    try:
        proc.stdin.write(text.encode())
        proc.stdin.flush()
    except (BrokenPipeError, OSError):
        raise Fail("dead")


def remote_move(state):
    send("S " + json.dumps(state, separators=(",", ":")) + "\n")
    line = readline()
    if line not in CHOICES or buf[0]:
        raise Fail("malformed: the reply " + repr(line[:64]) + " is not a column")
    c = CHOICES[line]
    choices[-1].append(c)
    return c


def remote_reset():
    send("R\n")
    if readline() != "OK" or buf[0]:
        raise Fail("malformed: unexpected reply to reset")


result = None
try:
    if readline() != "OK" or buf[0]:
        raise Fail("malformed: unexpected first reply")
    games = []
    for seed in job["seeds"]:
        choices.append([])
        games.append(play_game(remote_move, seed, remote_reset))
    result = {"games": games, "choices": choices, "wall": time.monotonic() - t0}
except Exception as exc:
    msg = str(exc) if isinstance(exc, Fail) else f"malformed reply ({type(exc).__name__})"
    where = f"game {max(len(choices), 1)} of {len(job['seeds'])}"
    if msg == "timeout":
        msg = (f"timed out: the split did not finish within {job['limit']:g} s of wall time "
               f"(stopped in {where})")
    elif msg == "dead":
        msg = f"the policy process exited unexpectedly in {where} (exit status {proc.poll()})"
    elif msg.startswith("E "):
        try:
            msg = str(json.loads(msg[2:]))[:2000] + f" (in {where})"
        except ValueError:
            msg = f"malformed error message from the policy process (in {where})"
    else:
        msg = f"{msg} (in {where})"
    result = {"error": msg}
finally:
    proc.kill()
    proc.wait()
payload = json.dumps(result, separators=(",", ":"))
with open("out.json", "w") as fh:
    json.dump({"payload": payload,
               "mac": hmac.new(KEY, payload.encode(), hashlib.sha256).hexdigest()}, fh)
'''

_HARNESS = SIM_SRC + _DRIVER


# numpy views of arbitrary memory (by address); strict_use allows them. Checked as substrings,
# so string constants are caught too.
_RAW_MEMORY = ("as_strided", "byte_bounds", "array_interface", "array_struct", "dlpack")


def _rejected(program: str) -> str | None:
    for word in _RAW_MEMORY:
        if word in program:
            return f"{word} is not allowed (no raw memory access)"
    return strict_use(program, allow={"merge_sim"})


def _seeds(split: str) -> list[str]:
    return [f"{_SALT}:{split}:{k}" for k in range(N_GAMES)]


def _verify(out, key: str):
    """Check the harness output's signature; return (payload dict, None) or (None, error)."""
    try:
        if (type(out) is not dict or set(out) != {"payload", "mac"}
                or type(out["payload"]) is not str or type(out["mac"]) is not str):
            return None, "harness output is malformed"
        good = hmac.new(key.encode(), out["payload"].encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, out["mac"]):
            return None, "harness output failed its integrity check"
        data = json.loads(out["payload"])
    except (ValueError, UnicodeError):
        return None, "harness output is malformed"
    if type(data) is not dict:
        return None, "harness output is malformed"
    return data, None


def _replay(data: dict, split: str):
    """Recompute every game from its seed and the recorded choices (exact types and counts);
    return (games, wall seconds, None) or (None, None, error)."""
    bad = (None, None, "harness output is malformed")
    if set(data) != {"games", "choices", "wall"}:
        return bad
    picks, reported, wall = data["choices"], data["games"], data["wall"]
    if (type(picks) is not list or type(reported) is not list or len(picks) != N_GAMES
            or len(reported) != N_GAMES or type(wall) is not float or not 0.0 <= wall < 1e6):
        return bad
    games = []
    for seed, seq, rep in zip(_seeds(split), picks, reported):
        if (type(seq) is not list or len(seq) > _SIM["MAX_MOVES"]
                or any(type(c) is not int or not -1 <= c <= 4 for c in seq)):
            return bad
        it = iter(seq)
        used = [0]

        def move(state, it=it, used=used):
            used[0] += 1
            return next(it)

        try:
            g = _SIM["play_game"](move, seed)
        except StopIteration:
            return None, None, "harness output is malformed (too few choices)"
        if used[0] != len(seq):
            return None, None, "harness output is malformed (too many choices)"
        if json.loads(json.dumps(g)) != rep:
            return None, None, "harness output does not match the replayed game"
        games.append(g)
    return games, wall, None


def _run(program: str, split: str):
    """Run one split. Returns (games, wall seconds, None) or (None, None, error)."""
    if bad := _rejected(program):
        return None, None, bad
    key = secrets.token_hex(32)
    job = {"seeds": _seeds(split), "limit": TIMEOUT_S, "cpu": TIMEOUT_S + 5, "server": _SERVER,
           "key": key}
    out, err = run_harness(program, _HARNESS, {"job.json": json.dumps(job), "merge_sim.py": SIM_SRC},
                           timeout_s=TIMEOUT_S + 30)
    if err:
        return None, None, f"program failed: {err[-1500:]}"
    data, err = _verify(out, key)
    if err:
        return None, None, err
    if "error" in data:
        return None, None, str(data["error"])[:2000]
    return _replay(data, split)


def _grade(program: str, split: str, visible: bool):
    games, wall, err = _run(program, split)
    if err:
        return None, err
    scores = [g["score"] for g in games]
    if len(scores) != N_GAMES or any(type(s) is not int or s < 0 for s in scores):
        return None, "invalid game scores"
    score = sum(scores) / N_GAMES
    srt = sorted(scores)
    capped = sum(1 for g in games if g["end"] == "move cap")
    illegal = sum(g["illegal"] for g in games)
    moves = sum(g["moves"] for g in games) / N_GAMES
    title = "visible games" if visible else "hidden games"
    lines = [f"{title}: score {score:.1f} (mean of {N_GAMES} games); game scores min {srt[0]}, median "
             f"{srt[N_GAMES // 2]}, max {srt[-1]}; {capped}/{N_GAMES} games reached the 500-move cap, "
             f"mean length {moves:.0f} moves; {illegal} illegal choices replaced; wall time "
             f"{wall:.1f} s of the {TIMEOUT_S} s limit"]
    if visible:
        lines.append("game  score  moves  end            top level  final board (bottom to top)")
        for i, (g, s) in enumerate(zip(games, scores)):
            board = " | ".join(",".join(str(v) for v in col) or "-" for col in g["board"])
            lines.append(f"{i:4d} {s:6d} {g['moves']:6d}  {g['end']:14s} {g['max_level']:9d}  {board}")
    return score, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "evaluate", True)


def validate(program: str):
    return _grade(program, "validate", False)


def test(program: str):
    return _grade(program, "test", False)
