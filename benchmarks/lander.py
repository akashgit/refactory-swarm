"""Benchmark: land a 2D rocket on a pad under unobserved wind (continuous control).

    uv run swarm check benchmarks/lander.py

Task: program.py defines act(obs) -> (throttle, turn), called every 0.05 s of a deterministic 2D
lander simulation (gravity, a main engine along the body axis whose acceleration depends on the
remaining fuel, a rotation control with limited angular acceleration, at most 500 steps). Seeded,
unobserved wind (a random mean, two Ornstein-Uhlenbeck processes and decaying gusts, weaker near
the ground) makes open-loop plans fail, so feedback and disturbance estimation matter. Initial
states vary widely: up to 160 m from the pad, falling at up to 20 m/s, tilted, with 70-320 kg of
fuel. The per-episode score rewards a safe touchdown on the pad (more for precision, softness and
fuel left) and gives smaller, continuous credit for crashes, misses and time-outs.

Splits: 50 episodes each, from the same distribution, with secret seeds (salted strings below,
never shown to agents). evaluate = visible (per-episode feedback), validate = hidden A, test =
hidden B (aggregate feedback only). Split score = mean episode score.

Grading. Programs must pass kit.strict_use (allowlisted imports, plus lander_sim). The simulator
runs in a harness process (`run_harness`); the candidate's act() runs in a separate child process,
in its own subdirectory with no file shared with the harness, that only ever receives
observations (8 numbers per step) over a pipe and sends back one line per step. The seeds, the
RNG and the simulator state never exist in the candidate's process. The harness deletes its job
file before starting the child, reads every reply strictly (at most 4096 bytes, ASCII, exactly
two plain decimal numbers, finite and in range, nothing extra; anything else makes the program
invalid), and records the actions it applied. Its result is signed with an HMAC key that only
the harness and this process know; here the signature is checked and every episode is replayed
from its seed and the recorded actions, so the scores are computed from scratch in this process
and averaged over exactly N_EPISODES. The child starts with DETERMINISM_PRELUDE, PYTHONHASHSEED=0
and one BLAS thread; floats cross the pipe as repr() strings (exact). The whole split must finish
within TIMEOUT_S of wall time, otherwise the program is invalid; the child also gets a CPU-time
rlimit, and run_harness kills the whole session afterwards.

Measured numbers (seed / OBVIOUS / REFERENCE, timings) are in tests/test_bench_lander.py.
BEST is the REFERENCE controller's evaluate score: a braking-curve guidance law (suicide-burn
style vertical profile, lateral bang-bang braking curve, a glide-slope floor that keeps the
lander high until it is over the pad) with thrust allocation that gives vertical control
priority, an attitude loop sized to the rotation limit, a wind estimator from the exact
dynamics, and a fuel check that gives up on the pad and lands softly when the remaining delta-v
cannot cover the approach. Its 25 constants were tuned by a (1+1) evolution strategy on 96
training seeds that are disjoint from the three splits. It is not optimal: it loses 6-10 of 50
episodes, mostly low-fuel starts at the edge of feasibility, so a stronger policy can exceed BEST
(a safe landing scores about 80-90).

Caveats: libm differences between platforms could change trajectories in the last bits; scores
are exactly reproducible on one machine. Not a sandbox: banned_use stops casual file access, not
a determined adversary (the process separation is what protects the hidden episodes).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets

from swarm.problems.kit import DETERMINISM_PRELUDE, STRICT_RULES, run_harness, strict_use

NAME = "lander"
TIMEOUT_S = 60             # hard wall-clock limit per grading call (one split, 50 episodes)
SCALE = "linear"
N_EPISODES = 50
BEST = 73.71               # REFERENCE under evaluate (tests/test_bench_lander.py)
_SALT = "dd0c8c9d42dedd82466f624b6481f5d2"   # secret: episode seeds are f"{_SALT}:{split}:{k}"

SIM_SRC = '''\
"""Lander simulator: the exact dynamics, wind model, initial-state sampler and per-episode score
used by the grader. Simulate locally with run_episode(act, seed, reset); any hashable seed works
(the graded seeds are secret). program.py may import this module when it is graded."""
import math
import random

DT = 0.05                 # s per step
MAX_STEPS = 500           # 25 s
GRAVITY = 3.0             # m/s^2, downward
DRY_MASS = 1000.0         # kg
MAX_THRUST = 8000.0       # N at throttle 1
BURN_RATE = 10.0          # kg/s of fuel at throttle 1
RCS_RATE = 0.5            # kg/s of fuel at |turn| = 1
ANG_ACCEL = 1.2           # rad/s^2 at |turn| = 1
PAD_HALF_WIDTH = 8.0      # the pad is |x| <= 8 m on flat ground y = 0
X_LIMIT, Y_LIMIT = 400.0, 500.0
MAX_VY, MAX_VX, MAX_ANGLE, MAX_OMEGA = 2.0, 1.0, 0.2, 0.5   # safe touchdown limits


def initial_state(rng):
    return {"x": rng.uniform(-160.0, 160.0), "y": rng.uniform(80.0, 260.0),
            "vx": rng.uniform(-12.0, 12.0), "vy": rng.uniform(-20.0, 4.0),
            "angle": rng.uniform(-0.5, 0.5), "omega": rng.uniform(-0.4, 0.4),
            "fuel": rng.uniform(70.0, 320.0)}


def height_factor(y):
    return 0.6 + 0.4 * min(1.0, max(y, 0.0) / 100.0)


class Wind:
    """Wind accelerations (m/s^2). step(y) is called once per simulation step, before the move,
    with the height at the start of the step."""

    def __init__(self, rng):
        self.rng = rng
        self.mean = rng.uniform(-1.5, 1.5)
        self.ou_x = rng.gauss(0.0, 0.5)
        self.ou_y = rng.gauss(0.0, 0.25)
        self.gust = 0.0
        self.ax = math.exp(-DT / 3.0)
        self.ay = math.exp(-DT / 2.0)
        self.sx = 0.5 * math.sqrt(1.0 - self.ax ** 2)
        self.sy = 0.25 * math.sqrt(1.0 - self.ay ** 2)
        self.ag = math.exp(-DT / 1.0)

    def step(self, y):
        r = self.rng
        self.ou_x = self.ax * self.ou_x + self.sx * r.gauss(0.0, 1.0)
        self.ou_y = self.ay * self.ou_y + self.sy * r.gauss(0.0, 1.0)
        self.gust *= self.ag
        if r.random() < 0.2 * DT:
            self.gust += r.uniform(-3.0, 3.0)
        h = height_factor(y)
        return h * (self.mean + self.ou_x + self.gust), h * self.ou_y


def clip_action(throttle, turn):
    """Out-of-range values are clipped; NaN counts as 0 (no thrust, no turn)."""
    throttle = 0.0 if throttle != throttle else min(1.0, max(0.0, throttle))
    turn = 0.0 if turn != turn else min(1.0, max(-1.0, turn))
    return throttle, turn


def run_episode(act, seed, reset=None):
    """Simulate one episode; act(obs) -> (throttle, turn). Returns the raw outcome."""
    rng = random.Random(seed)
    s = initial_state(rng)
    wind = Wind(rng)
    x, y, vx, vy, ang, om, fuel = (s[k] for k in ("x", "y", "vx", "vy", "angle", "omega", "fuel"))
    fuel0 = fuel
    if reset is not None:
        reset()
    end, steps = "timeout", MAX_STEPS
    for k in range(MAX_STEPS):
        throttle, turn = act((x, y, vx, vy, ang, om, fuel, k))
        throttle, turn = clip_action(float(throttle), float(turn))
        if fuel <= 0.0:
            throttle = turn = 0.0
        wx, wy = wind.step(y)
        acc = throttle * MAX_THRUST / (DRY_MASS + fuel)
        vx += (acc * math.sin(ang) + wx) * DT
        vy += (acc * math.cos(ang) - GRAVITY + wy) * DT
        x += vx * DT
        y += vy * DT
        om += turn * ANG_ACCEL * DT
        ang += om * DT
        ang = (ang + math.pi) % (2.0 * math.pi) - math.pi
        fuel = max(0.0, fuel - (throttle * BURN_RATE + abs(turn) * RCS_RATE) * DT)
        if y <= 0.0:
            end, steps, y = "touchdown", k + 1, 0.0
            break
        if abs(x) > X_LIMIT or y > Y_LIMIT:
            end, steps = "out", k + 1
            break
    return {"end": end, "steps": steps, "x": x, "y": y, "vx": vx, "vy": vy, "angle": ang,
            "omega": om, "fuel": fuel, "fuel0": fuel0,
            "start": [s[k] for k in ("x", "y", "vx", "vy", "angle", "omega", "fuel")]}


def landed(r):
    return (r["end"] == "touchdown" and abs(r["x"]) <= PAD_HALF_WIDTH and abs(r["vy"]) <= MAX_VY
            and abs(r["vx"]) <= MAX_VX and abs(r["angle"]) <= MAX_ANGLE
            and abs(r["omega"]) <= MAX_OMEGA)


def score_episode(r):
    if r["end"] == "out":
        return 0.0
    if r["end"] == "timeout":
        return (10.0 * math.exp(-math.hypot(r["x"], r["y"]) / 50.0)
                * math.exp(-math.hypot(r["vx"], r["vy"]) / 10.0))
    if landed(r):
        return (50.0 + 15.0 * (1.0 - abs(r["x"]) / PAD_HALF_WIDTH)
                + 10.0 * (1.0 - abs(r["vy"]) / MAX_VY) + 25.0 * r["fuel"] / r["fuel0"])
    off = max(0.0, abs(r["x"]) - PAD_HALF_WIDTH)
    excess = (max(0.0, abs(r["vy"]) - MAX_VY) + max(0.0, abs(r["vx"]) - MAX_VX)
              + 5.0 * max(0.0, abs(r["angle"]) - MAX_ANGLE)
              + 2.0 * max(0.0, abs(r["omega"]) - MAX_OMEGA))
    return 40.0 * math.exp(-off / 30.0) * math.exp(-excess / 4.0)
'''

_SIM: dict = {}
exec(compile(SIM_SRC, "lander_sim.py", "exec"), _SIM)
FILES = {"lander_sim.py": SIM_SRC}

BRIEF = f"""\
Land a rocket on a pad in a 2D simulation with unobserved wind. program.py defines
    act(obs) -> (throttle, turn)
which is called once per time step. Higher scores are better.

Dynamics (SI units; the exact code is in lander_sim.py, provided). dt = 0.05 s, at most 500
steps (25 s) per episode. State: x (m; the pad is centred at x = 0), y (m, height above flat
ground), vx, vy (m/s), angle (rad; 0 = upright, positive tilts the thrust toward +x), omega
(rad/s), fuel (kg). Each step, in this order:
    throttle = clip(throttle, 0, 1); turn = clip(turn, -1, 1); NaN counts as 0;
        with no fuel left (fuel <= 0) both are 0
    (wx, wy) = wind accelerations for this step (below; unobserved)
    a = throttle * 8000 / (1000 + fuel)          (8000 N engine, 1000 kg dry mass)
    vx += (a sin(angle) + wx) dt;   vy += (a cos(angle) - 3.0 + wy) dt   (gravity 3.0 m/s^2)
    x += vx dt;   y += vy dt
    omega += 1.2 turn dt;   angle += omega dt, wrapped to [-pi, pi)
    fuel = max(0, fuel - (10 throttle + 0.5 |turn|) dt)
The episode ends at touchdown (y <= 0 after a step), out of bounds (|x| > 400 or y > 500), or
after 500 steps (time-out).

Observation: obs = (x, y, vx, vy, angle, omega, fuel, step): the state at the start of the step
as 7 floats, plus the step index 0..499. The wind is not observed, but the dynamics above are
exact, so it can be estimated from how the velocity changed compared with your last command.

Wind, drawn per episode from a seeded random process: wx = h(y) (M + ox + gust), wy = h(y) oy,
with h(y) = 0.6 + 0.4 min(1, y/100) (weaker near the ground). M ~ U(-1.5, 1.5) m/s^2 is constant in
an episode; ox and oy are Ornstein-Uhlenbeck processes (sd 0.5 and 0.25 m/s^2, correlation times
3 s and 2 s); each step, with probability 0.2 dt, a gust of U(-3, 3) m/s^2 is added to `gust`,
which decays by exp(-dt / 1 s) per step.
Initial states (uniform per episode): x in [-160, 160], y in [80, 260], vx in [-12, 12],
vy in [-20, 4], angle in [-0.5, 0.5], omega in [-0.4, 0.4], fuel in [70, 320] kg. Some episodes
start far away, falling fast, tilted or short of fuel; the 25 s limit is tight for slow
descents.

Score per episode (0 to 100):
- safe landing (touchdown with |x| <= 8, |vy| <= 2, |vx| <= 1, |angle| <= 0.2, |omega| <= 0.5):
      50 + 15 (1 - |x|/8) + 10 (1 - |vy|/2) + 25 fuel_left / fuel_at_start
- any other touchdown (crash or off the pad): 40 exp(-off/30) exp(-excess/4), where
      off = max(0, |x| - 8) and excess = max(0, |vy| - 2) + max(0, |vx| - 1)
      + 5 max(0, |angle| - 0.2) + 2 max(0, |omega| - 0.5)
- time-out: 10 exp(-hypot(x, y)/50) exp(-hypot(vx, vy)/10)
- out of bounds: 0
A split's score is the mean over its {N_EPISODES} episodes. evaluate uses {N_EPISODES} fixed episodes and
reports each one. The hidden checks use two other sets of {N_EPISODES} episodes from the same
distribution (different secret seeds), so tuning to the visible episodes does not help.

Rules. act(obs) receives a plain tuple and must return two numbers (throttle, turn); they are
clipped to their ranges and NaN counts as 0, as above. Anything else, or an exception, makes the
program invalid. Module-level state is allowed (e.g. a wind estimate); if program.py defines
reset(), it is called before each episode. The episodes of a split run in a fixed order in one
process, separate from the simulator. {STRICT_RULES} You may also import lander_sim (provided). Also refused: numpy raw-memory access
(as_strided, byte_bounds, __array_interface__, __array_struct__, __dlpack__, also in strings).
Compute limit: all {N_EPISODES} episodes of a split (up to {N_EPISODES * 500} calls to act) must finish within
{TIMEOUT_S} s of wall time on the grading machine, or the program is invalid. The grading machine
may be slower than the machine that runs your scratch code: size any rollouts or search using
the time reported in your own evaluate feedback, and leave a wide margin.
Files: lander_sim.py holds the exact dynamics, wind model, initial-state sampler and score, and
run_episode(act, seed, reset=None) to simulate any number of episodes locally (any seed; the
graded seeds are secret). It is also next to program.py when graded, so program.py may import
it (e.g. for constants or model rollouts).
The seed program does nothing (throttle 0) and crashes in every episode: score about 0.
"""

SEED = '''\
def act(obs):
    x, y, vx, vy, angle, omega, fuel, step = obs
    return (0.0, 0.0)          # engine off: free fall
'''

# The policy server runs in the candidate's process (untrusted). It converts act's return value
# as documented (two numbers, clipped, NaN -> 0) and sends it as text; the harness re-checks it.
_SERVER = DETERMINISM_PRELUDE + r'''
import importlib.util, json, os, sys, traceback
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
_act = getattr(_mod, "act", None)
_reset = getattr(_mod, "reset", None)
if not callable(_act):
    _send("E " + json.dumps("program.py must define a function act(obs)"))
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
    _p = _line.split()
    _obs = tuple(float(v) for v in _p[1:8]) + (int(_p[8]),)
    try:
        _a = _act(_obs)
        _t, _r = _a
        _t, _r = float(_t), float(_r)
    except BaseException:
        _fail("act(obs) must return two numbers; it failed with: ")
    _t = 0.0 if _t != _t else min(1.0, max(0.0, _t))
    _r = 0.0 if _r != _r else min(1.0, max(-1.0, _r))
    _send(repr(_t) + " " + repr(_r))
'''

# The harness (trusted) owns the simulator. It reads every reply strictly (size cap, ASCII, two
# finite decimal numbers in range, nothing extra) and records the actions it applied. Its result
# is signed with a key the policy process never sees; the parent verifies the signature and
# replays every episode from its seed and the recorded actions.
_DRIVER = r'''
import hashlib, hmac, json, math, os, re, resource, select, subprocess, sys, time

job = json.load(open("job.json"))
os.remove("job.json")                     # nothing secret is left on disk for the child
KEY = job["key"].encode()
t0 = time.monotonic()
deadline = t0 + job["limit"]
os.mkdir("policy")                        # the child's own directory: no file is shared with it
for _name in ("program.py", "lander_sim.py"):
    os.replace(_name, os.path.join("policy", _name))
MAX_LINE = 4096
NUM = re.compile(r"-?[0-9]+(\.[0-9]+)?(e[-+]?[0-9]+)?")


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
actions = []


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


def remote_act(obs):
    send("A " + " ".join(repr(v) for v in obs) + "\n")
    line = readline()
    parts = line.split(" ")
    if len(line) > 64 or len(parts) != 2 or not all(NUM.fullmatch(p) for p in parts) or buf[0]:
        raise Fail("malformed: the reply " + repr(line[:64]) + " is not two plain numbers")
    t, r = float(parts[0]), float(parts[1])
    if not (math.isfinite(t) and math.isfinite(r) and 0.0 <= t <= 1.0 and -1.0 <= r <= 1.0):
        raise Fail("malformed: the action " + repr(line[:64]) + " is out of range")
    actions[-1].append([t, r])
    return t, r


def remote_reset():
    send("R\n")
    if readline() != "OK" or buf[0]:
        raise Fail("malformed: unexpected reply to reset")


result = None
try:
    if readline() != "OK" or buf[0]:
        raise Fail("malformed: unexpected first reply")
    episodes = []
    for seed in job["seeds"]:
        actions.append([])
        episodes.append(run_episode(remote_act, seed, remote_reset))
    result = {"episodes": episodes, "actions": actions, "wall": time.monotonic() - t0}
except Exception as exc:
    msg = str(exc) if isinstance(exc, Fail) else f"malformed reply ({type(exc).__name__})"
    where = f"episode {max(len(actions), 1)} of {len(job['seeds'])}"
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
    return strict_use(program, allow={"lander_sim"})


def _seeds(split: str) -> list[str]:
    return [f"{_SALT}:{split}:{k}" for k in range(N_EPISODES)]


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
    """Recompute every episode from its seed and the recorded actions (exact types and counts);
    return (episodes, wall seconds, None) or (None, None, error)."""
    bad = (None, None, "harness output is malformed")
    if set(data) != {"episodes", "actions", "wall"}:
        return bad
    acts, reported, wall = data["actions"], data["episodes"], data["wall"]
    if (type(acts) is not list or type(reported) is not list or len(acts) != N_EPISODES
            or len(reported) != N_EPISODES or type(wall) is not float or not 0.0 <= wall < 1e6):
        return bad
    episodes = []
    for seed, seq, rep in zip(_seeds(split), acts, reported):
        if type(seq) is not list or not 1 <= len(seq) <= _SIM["MAX_STEPS"]:
            return bad
        for a in seq:
            if (type(a) is not list or len(a) != 2 or type(a[0]) is not float
                    or type(a[1]) is not float or not 0.0 <= a[0] <= 1.0 or not -1.0 <= a[1] <= 1.0):
                return bad
        it = iter(seq)
        used = [0]

        def act(obs, it=it, used=used):
            used[0] += 1
            t, r = next(it)
            return t, r

        try:
            r = _SIM["run_episode"](act, seed)
        except StopIteration:
            return None, None, "harness output is malformed (too few actions)"
        if used[0] != len(seq):
            return None, None, "harness output is malformed (too many actions)"
        if json.loads(json.dumps(r)) != rep:
            return None, None, "harness output does not match the replayed episode"
        episodes.append(r)
    return episodes, wall, None


def _run(program: str, split: str):
    """Run one split. Returns (episodes, wall seconds, None) or (None, None, error)."""
    if bad := _rejected(program):
        return None, None, bad
    key = secrets.token_hex(32)
    job = {"seeds": _seeds(split), "limit": TIMEOUT_S, "cpu": TIMEOUT_S + 5, "server": _SERVER,
           "key": key}
    out, err = run_harness(program, _HARNESS, {"job.json": json.dumps(job), "lander_sim.py": SIM_SRC},
                           timeout_s=TIMEOUT_S + 30)
    if err:
        return None, None, f"program failed: {err[-1500:]}"
    data, err = _verify(out, key)
    if err:
        return None, None, err
    if "error" in data:
        return None, None, str(data["error"])[:2000]
    return _replay(data, split)


def _summary(eps: list[dict], scores: list[float]) -> str:
    n = len(eps)
    kinds = {k: sum(1 for r in eps if r["end"] == k) for k in ("touchdown", "timeout", "out")}
    ok = [r for r in eps if _SIM["landed"](r)]
    crashed = kinds["touchdown"] - len(ok)
    fuel = (sum(r["fuel"] / r["fuel0"] for r in ok) / len(ok)) if ok else 0.0
    srt = sorted(scores)
    return (f"{len(ok)}/{n} safe landings, {crashed} crashes or misses, {kinds['timeout']} time-outs, "
            f"{kinds['out']} out of bounds; mean fuel left on safe landings {fuel:.0%}; "
            f"episode scores min {srt[0]:.1f}, median {srt[n // 2]:.1f}, max {srt[-1]:.1f}")


def _why(r: dict) -> str:
    if r["end"] != "touchdown":
        return r["end"]
    if _SIM["landed"](r):
        return "landed"
    bad = []
    if abs(r["x"]) > _SIM["PAD_HALF_WIDTH"]:
        bad.append("off pad")
    for key, lim in (("vy", "MAX_VY"), ("vx", "MAX_VX"), ("angle", "MAX_ANGLE"), ("omega", "MAX_OMEGA")):
        if abs(r[key]) > _SIM[lim]:
            bad.append(f"|{key}|>{_SIM[lim]:g}")
    return "crash: " + ", ".join(bad)


def _grade(program: str, split: str, visible: bool):
    eps, wall, err = _run(program, split)
    if err:
        return None, err
    scores = [float(_SIM["score_episode"](r)) for r in eps]
    if len(scores) != N_EPISODES or not all(math.isfinite(s) and 0.0 <= s <= 100.0 for s in scores):
        return None, "invalid episode scores"
    score = sum(scores) / N_EPISODES
    title = "visible episodes" if visible else "hidden episodes"
    lines = [f"{title}: score {score:.3f} (mean of {N_EPISODES} episodes); {_summary(eps, scores)}; "
             f"wall time {wall:.1f} s of the {TIMEOUT_S} s limit"]
    if visible:
        lines.append(" ep  score  outcome                  steps      x      vx      vy  angle  "
                     "fuel left/start   start (x, y, vx, vy, angle, omega, fuel)")
        for i, (r, s) in enumerate(zip(eps, scores)):
            st = ", ".join(f"{v:.1f}" for v in r["start"])
            lines.append(f"{i:3d} {s:6.1f}  {_why(r):24s} {r['steps']:5d} {r['x']:7.1f} {r['vx']:7.2f} "
                         f"{r['vy']:7.2f} {r['angle']:6.2f}  {r['fuel']:5.0f}/{r['fuel0']:5.0f}     ({st})")
    return score, "\n".join(lines)


def evaluate(program: str):
    return _grade(program, "evaluate", True)


def validate(program: str):
    return _grade(program, "validate", False)


def test(program: str):
    return _grade(program, "test", False)
