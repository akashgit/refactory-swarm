"""Benchmark: HeuriGym pickup and delivery with time windows (PDPTW), Li & Lim 100-node instances.

    swarm check benchmarks/heurigym_pdptw.py

Task (HeuriGym's PDPTW problem): route at most V vehicles from a depot so that every pickup is
visited before its paired delivery on the same vehicle, every node is served inside its time
window, the load never exceeds the capacity, and the total travelled distance is minimal. V is set
to the fleet size of the best known solution, so the hard part is often finding any feasible plan.

Sources
- Problem statement, feasibility rules and reference costs: HeuriGym (Chen et al. 2025,
  arXiv 2506.07972), github.com/cornell-zhang/heurigym at commit
  a4cf0460152eb798f1b3a797ef22a08192661bf5, Apache-2.0. `_verify` reimplements
  pickup_delivery_time_windows/program/verifier.py and evaluator.py; `REFERENCE` is copied from
  pickup_delivery_time_windows/baseline/baseline.json (the SINTEF best known distances).
- Instances: huggingface.co/datasets/heurigen/heurigen-data at revision
  c11ab2db2824068e523ac4656a20a6f2581961b8, CC-BY-4.0 (HeuriGym authors), derived from Li & Lim
  (ICTAI 2001). Downloaded at first use, never stored in this repo.

Splits: HeuriGym ships 6 "demo" instances and 24 "eval" instances. The 6 demo instances are
visible (graded by evaluate, given to agents as files); the 24 eval instances are split by
instance family into two hidden halves of 12 for validate and test.

Score per instance (HeuriGym's normalize_score): min(1, reference / distance) if the plan is
feasible, else 0. The problem score is the mean over the split's instances, so 1.0 means matching
the best known distance on every instance (BEST = 1.0). This folds HeuriGym's yield (fraction
feasible) and quality into one number; feedback reports both.

Differences from HeuriGym, all deliberate:
- Compute: HeuriGym's leaderboard gives each instance 10-60 s on an 8-core machine. Here solve()
  gets PER_INSTANCE_S = 2 s on one core, so evaluate takes ~12 s and validate/test ~24 s.
- The verifier is stricter on two HeuriGym bugs: a node visited twice is rejected (HeuriGym's set
  check misses it) and the depot may not appear mid-route. Empty depot-depot routes are ignored
  rather than counted as vehicles. Time-window comparisons allow 1e-6 of float slack. Checked
  against HeuriGym's own verifier.py/evaluator.py: identical costs on 30 feasible plans and the
  same verdict on 120 mutated ones.
- As in HeuriGym, the return time to the depot is not checked against the depot's time window.
- HeuriGym's solver template rounds distances to 0 decimals while its verifier uses 2; the brief
  here states the verifier's rule, so that trap is gone.

Headroom warning: these 100-node instances are close to saturated for a competent search. STRONG
in tests/test_bench_heurigym_pdptw.py (regret insertion + LNS with a request bank, ~250 lines)
scores 0.994 / 0.991 / 0.990 on visible / validate / test, the same at 1, 2 and 4 s per
instance, and is feasible on all 30 instances even at 0.5 s. HeuriGym's low leaderboard yields
for PDPTW therefore reflect implementation failures (infeasible plans, timeouts), not search
difficulty: expect scores to be bimodal (near 0 until a working LNS exists, ~0.95-0.99 after).
The seed scores 0 on every split.

Determinism: the score is a function of what solve() returns within its time limit, so any
time-limited search depends on machine speed and load. Re-score finals together on an idle
machine before comparing them. STRONG re-scored 5 times (machine shared with other jobs):
visible 0.99441, validate 0.99143, test 0.99041, sd 0 on each (it converges in well under a
second; grading took 11.2 / 22.5 / 22.5 s). The same code cut to 40 ms of search (insertion
plus a few LNS steps) scores 0.663 visible (sd 0) and 0.7351 validate (sd 0.0005), so a search
still improving at the deadline shows small but nonzero noise.
"""

from __future__ import annotations

import json

from swarm.problems.kit import banned_use, cached_download, run_harness

NAME = "heurigym_pdptw"
PER_INSTANCE_S = 2.0       # wall-clock seconds solve() may use per instance (single core)
GRACE_S = 0.5              # tolerated overrun of PER_INSTANCE_S, measured inside the harness
TIMEOUT_S = 60
BEST = 1.0                 # min(1, reference/distance) = 1 on every instance, i.e. matching the
                           # SINTEF best known solutions listed in HeuriGym's baseline.json

_REV = "c11ab2db2824068e523ac4656a20a6f2581961b8"
_URL = ("https://huggingface.co/datasets/heurigen/heurigen-data/resolve/" + _REV
        + "/pickup_delivery_time_windows/{}.pdptw")

# name: (path in the dataset, sha256, best known distance from HeuriGym's baseline.json)
_INSTANCES = {
    "lc101": ("demo/lc101", "e5099e4596a88d17ed699a28a98c88f6113856958a2d3618254c56e04af78abc", 828.94),
    "lc201": ("demo/lc201", "f04232dc4c33d389a3a87b284df8bb91364e40c5c2420fd4614f9d2c23493818", 591.56),
    "lr101": ("demo/lr101", "ee69bf9d77593d7a4ce9f0581df19fb9b8574619e89aa4185f55c4056a0e95b4", 1650.8),
    "lr201": ("demo/lr201", "e4f90356f3c28b2dfe97e7ac66be1b6102c5ea30413d5f28e53b153fb21dc0f2", 1253.23),
    "lrc101": ("demo/lrc101", "b395cf110730a4472bf98e485c03a89b0aa3b7fd0d07fc1b84604bd7e9c7ec38", 1708.8),
    "lrc201": ("demo/lrc201", "3ab89f259589e18fc45850cb9413f4a965b06053bdbff77e06f389f16eb2eea7", 1406.94),
    "lc102": ("eval/lc_100/lc102", "1023f5c43541845d3e5783893d8d04c7116838fe13c6a3662cc7fedd4548ef01", 828.94),
    "lc103": ("eval/lc_100/lc103", "1a36a8dceffab03df3185884ebd900d6f68b529c74468779ba0dff4477fe56bc", 1035.35),
    "lc104": ("eval/lc_100/lc104", "2f37fe1fc8d1132d5f43dd46bcafd9a88085a7b3e554ed820c749dd696cdeffe", 860.01),
    "lc105": ("eval/lc_100/lc105", "d929243b8e35738139a420c649a794d29bfc103a26a804faa52b58942418b3a9", 828.94),
    "lc106": ("eval/lc_100/lc106", "42a4a0bb97570357239aacad7f7eb19f9534d30d865e20c179ddbc0090f39987", 828.94),
    "lc107": ("eval/lc_100/lc107", "8e4552535279129e9223af43350b1cb166b3b4139bf328a75f1d4b45b3649397", 828.94),
    "lc108": ("eval/lc_100/lc108", "9258173b6ed3295e0ebff051be303223b0e8e24918270b312b5f367a2375c6cb", 826.44),
    "lc109": ("eval/lc_100/lc109", "7c78c4c0c95344253fdfcd621dfe767e7c85c8ffea609b628cbba1436bdbcee1", 1000.6),
    "lc202": ("eval/lc_100/lc202", "54e7a387983f53be4bf3fbd0d529282df28173691f880da814da2e9b1b9ce084", 591.56),
    "lc203": ("eval/lc_100/lc203", "5fa0c75dcce33acab4c0477f3bd9dbe547750c27762f8946a4b8d24b810678d1", 591.17),
    "lc204": ("eval/lc_100/lc204", "8233d7a7a2afe930b351153e23de8b5a64960cfd62f41c4597c011e45a96f31d", 590.6),
    "lc205": ("eval/lc_100/lc205", "01845f0b51dca9d2886b4944d091b945c7dd3ca645a413d30bfe12dc7343720e", 588.88),
    "lc206": ("eval/lc_100/lc206", "97594d6f70075f24aa2472d892f337bbc1dbfd927509afcad1bf63cf4ecd58ed", 588.49),
    "lc207": ("eval/lc_100/lc207", "4c02cd87fee1b85f7f087cc869560df166b631a9512b033029f3224c41f32832", 588.29),
    "lc208": ("eval/lc_100/lc208", "93de2b55e07fc543045cd950378a31b7a850e5cbc3d35cada2a37cd210f2311b", 588.32),
    "lr102": ("eval/lr_100/lr102", "c5bb7b0420d2117643cdcd022e581d366757b6b396b5269d82552afb72c04c6c", 1487.57),
    "lr103": ("eval/lr_100/lr103", "da7b9fe89540895557da7774af45e246771bff7843d6ccce8bb5a13d4ea113ed", 1292.68),
    "lr104": ("eval/lr_100/lr104", "ed5dfb919f91c3b408a5a54ef28a1013b18ea3744fe006b22f0c4f0d77a09890", 1013.39),
    "lr105": ("eval/lr_100/lr105", "ed4a062312aee48a09b85f62104294655870141150609aaf3ba3b24225116a54", 1377.11),
    "lr106": ("eval/lr_100/lr106", "40a301b80e355a308ec4aa331a216174e1d1ff2b1c9867152d64cf35d402cd65", 1252.62),
    "lr107": ("eval/lr_100/lr107", "aceede4160d704bc5f4bf71305dd28ceeb73a05466b578b2375ac04be008351f", 1111.31),
    "lr108": ("eval/lr_100/lr108", "a1949c94b528fc711e725d146520e39f7486bc2139441c561bf6c50a51b51b83", 968.97),
    "lr109": ("eval/lr_100/lr109", "c3be92e41b4318dc42187b1b2899faa0412b5d8a97854deddaceb4c060e3e5e7", 1208.96),
    "lr110": ("eval/lr_100/lr110", "c7644033e4f3fe13e01cd7b94e7be13943ba35ebfb2c72d9a78235355cad2790", 1159.35),
}
REFERENCE = {name: ref for name, (_, _, ref) in _INSTANCES.items()}

# HeuriGym's demo split is visible. Its eval split (8 lc1, 7 lc2, 9 lr1 instances) is dealt in turn
# within each family to validate and test; lc208 goes to test so both halves have 12.
SPLITS = {
    "visible": ["lc101", "lc201", "lr101", "lr201", "lrc101", "lrc201"],
    "validate": ["lc102", "lc104", "lc106", "lc108", "lc202", "lc204", "lc206",
                 "lr102", "lr104", "lr106", "lr108", "lr110"],
    "test": ["lc103", "lc105", "lc107", "lc109", "lc203", "lc205", "lc207", "lc208",
             "lr103", "lr105", "lr107", "lr109"],
}

_TEXT: dict[str, str] = {}


def _text(name: str) -> str:
    if name not in _TEXT:
        path, sha, _ = _INSTANCES[name]
        _TEXT[name] = cached_download(_URL.format(path), sha,
                                      f"heurigym-pdptw-{_REV[:8]}/{name}.pdptw").read_text()
    return _TEXT[name]


def parse(text: str) -> dict:
    """Instance file -> {"vehicles", "capacity", "depot", "nodes": {id: {...}}} (HeuriGym's
    read_instance, as a plain dict)."""
    inst = {"vehicles": 0, "capacity": 0.0, "depot": 0, "nodes": {}}
    section = None
    depots = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("VEHICLES"):
            inst["vehicles"] = int(line.split(":")[1])
        elif line.startswith("CAPACITY"):
            inst["capacity"] = float(line.split(":")[1])
        elif line.startswith(("NODE_COORD_SECTION", "PICKUP_AND_DELIVERY_SECTION", "DEPOT_SECTION")):
            section = line
        elif line.startswith("EOF"):
            break
        elif not line or section is None:
            continue
        elif section == "NODE_COORD_SECTION":
            i, x, y = line.split()
            inst["nodes"][int(i)] = {"x": float(x), "y": float(y)}
        elif section == "PICKUP_AND_DELIVERY_SECTION":
            p = line.split()
            inst["nodes"][int(p[0])].update(
                demand=float(p[1]), early=float(p[2]), late=float(p[3]), service=float(p[4]),
                pickup=int(p[5]), delivery=int(p[6]))
        elif section == "DEPOT_SECTION" and line != "-1":
            depots.append(int(line))
    inst["depot"] = depots[0]
    return inst


def dist(a: dict, b: dict) -> float:
    """Travel distance and time between two nodes, exactly as in HeuriGym's utils.py."""
    return round(((b["x"] - a["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5, 2)


def _verify(inst: dict, routes) -> tuple[float | None, int, str]:
    """(distance or None if infeasible, routes used, reason). Reimplements HeuriGym's verifier
    (plus the duplicate and mid-route depot checks it lacks) and evaluator."""
    nodes, depot, eps = inst["nodes"], inst["depot"], 1e-6
    if not isinstance(routes, list):
        return None, 0, "solve() must return a list of routes"
    used = []
    for k, r in enumerate(routes, 1):
        if not isinstance(r, list) or not all(type(v) is int for v in r):
            return None, 0, f"route {k} is not a list of node ids (ints)"
        if len(r) < 2 or r[0] != depot or r[-1] != depot:
            return None, 0, f"route {k} does not start and end at the depot (node {depot})"
        if len(r) > 2:
            used.append(r)
    total = sum(dist(nodes[a], nodes[b]) for r in used for a, b in zip(r, r[1:])
                if a in nodes and b in nodes)
    n_used = len(used)
    if n_used > inst["vehicles"]:
        return None, n_used, (f"uses {n_used} routes but only {inst['vehicles']} vehicles are "
                              f"available (distance would be {total:.2f})")
    seen: set[int] = set()
    for k, r in enumerate(used, 1):
        t, load = 0.0, 0.0
        position = {v: i for i, v in enumerate(r)}
        for i in range(1, len(r) - 1):
            v = r[i]
            if v == depot:
                return None, n_used, f"route {k}: the depot appears mid-route (position {i})"
            if v not in nodes:
                return None, n_used, f"route {k}: unknown node {v}"
            if v in seen:
                return None, n_used, f"node {v} is visited more than once"
            seen.add(v)
            node = nodes[v]
            arrival = t + dist(nodes[r[i - 1]], node)
            if arrival > node["late"] + eps:
                return None, n_used, (f"route {k}: node {v} reached at {arrival:.2f}, after its "
                                      f"time window [{node['early']:g}, {node['late']:g}] closes")
            t = max(arrival, node["early"]) + node["service"]
            load += node["demand"]
            if load > inst["capacity"] + eps:
                return None, n_used, (f"route {k}: load {load:g} exceeds capacity "
                                      f"{inst['capacity']:g} at node {v}")
            if node["pickup"] == 0:   # a pickup: its delivery must follow on this route
                if position.get(node["delivery"], -1) <= i:
                    return None, n_used, (f"route {k}: pickup {v} without its delivery "
                                          f"{node['delivery']} later on the same route")
            elif position.get(node["pickup"], len(r)) >= i:
                return None, n_used, (f"route {k}: delivery {v} without its pickup "
                                      f"{node['pickup']} earlier on the same route")
    missing = set(nodes) - {depot} - seen
    if missing:
        return None, n_used, (f"{len(missing)} nodes are not visited, e.g. "
                              f"{sorted(missing)[:8]}")
    return total, n_used, ""


_HARNESS = """\
import importlib.util, json, time
inst = json.load(open("instance.json"))
inst["nodes"] = {int(k): v for k, v in inst["nodes"].items()}
out = {"error": None, "routes": None}
t0 = time.perf_counter()
try:
    spec = importlib.util.spec_from_file_location("program", "program.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    routes = m.solve(inst, LIMIT)
    out["routes"] = [[int(v) if int(v) == v else repr(v) for v in r] for r in routes]
except Exception as exc:
    out["error"] = f"{type(exc).__name__}: {exc}"[:600]
out["elapsed"] = time.perf_counter() - t0
json.dump(out, open("out.json", "w"))
"""


def _grade(program: str, names: list[str], detail: bool) -> tuple[float | None, str]:
    bad = banned_use(program)
    if bad:
        return None, f"rejected: {bad}"
    harness = _HARNESS.replace("LIMIT", repr(PER_INSTANCE_S))
    scores, lines, feasible = [], [], 0
    for name in names:
        inst = parse(_text(name))
        out, err = run_harness(program, harness, {"instance.json": json.dumps(inst)},
                               timeout_s=PER_INSTANCE_S + GRACE_S + 3)
        ref = REFERENCE[name]
        s, routes_used, msg = 0.0, 0, ""
        if err:
            msg = f"program failed: {err}"
        elif out["error"]:
            msg = f"solve() raised {out['error']}"
        elif out["elapsed"] > PER_INSTANCE_S + GRACE_S:
            msg = f"took {out['elapsed']:.2f} s, over the {PER_INSTANCE_S:g} s limit"
        else:
            cost, routes_used, why = _verify(inst, out["routes"])
            if cost is None:
                msg = f"infeasible: {why}"
            else:
                s = min(1.0, ref / cost) if cost > 0 else 1.0
                feasible += 1
                msg = (f"feasible, {routes_used}/{inst['vehicles']} vehicles, distance {cost:.2f} "
                       f"(reference {ref:g})")
        if out and not err and "elapsed" in out:
            msg += f", {out['elapsed']:.1f} s"
        scores.append(s)
        lines.append(f"  {name}: score {s:.4f}; {msg}")
    total = sum(scores) / len(scores)
    head = (f"score {total:.4f} = mean over {len(names)} instances of min(1, reference/distance), "
            f"0 if infeasible; feasible on {feasible}/{len(names)}")
    if not detail:
        return total, head + "\n" + "\n".join(line.split(";")[0] for line in lines)
    return total, head + "\n" + "\n".join(lines)


def evaluate(program: str):
    return _grade(program, SPLITS["visible"], detail=True)


def validate(program: str):
    return _grade(program, SPLITS["validate"], detail=False)


def test(program: str):
    return _grade(program, SPLITS["test"], detail=False)


FILES = {f"{name}.pdptw": _text(name) for name in SPLITS["visible"]}

BRIEF = f"""\
Pickup and delivery with time windows (PDPTW), from the HeuriGym benchmark (Li & Lim instances,
about 100 nodes = 50 pickup/delivery pairs). Write program.py defining

    def solve(instance: dict, time_limit: float) -> list[list[int]]

returning one route per vehicle used. Each route is a list of node ids that starts and ends at
the depot, e.g. [1, 33, 34, 32, 1].

instance = {{"vehicles": V, "capacity": Q, "depot": 1,
            "nodes": {{id: {{"x", "y", "demand", "early", "late", "service", "pickup", "delivery"}}}}}}
For a pickup node, "pickup" is 0 and "delivery" is the id of its paired delivery node; for a
delivery node, "delivery" is 0 and "pickup" is its pickup's id. Pickup demand is positive, the
paired delivery's demand is its negative; the depot has demand 0.

A plan is feasible when:
- at most V routes visit any node (V is the fleet size of the best known solution, so it is tight;
  routes that are just [depot, depot] are ignored);
- every non-depot node is visited exactly once, and the depot appears only at the two ends;
- each pickup comes before its delivery, on the same route;
- the load (running sum of demands along the route, starting at 0) never exceeds Q;
- time windows: travel time = distance d(a, b) = round(sqrt((xa-xb)^2 + (ya-yb)^2), 2). A vehicle
  leaves the depot at time 0; arriving at node v at time t, it must have t <= late(v) (1e-6
  slack), waits until early(v) if early, then spends service(v). The return time to the depot is
  not checked.

Score per instance: min(1, reference / total distance) if feasible, else 0, where the reference
is the best known distance (SINTEF records, as used by HeuriGym). The problem score is the mean
over instances; 1.0 means matching the best known solution everywhere.

solve() gets {PER_INSTANCE_S:g} s of wall-clock time per instance (time_limit) on one CPU core;
returning after {PER_INSTANCE_S + GRACE_S:g} s, or raising, scores 0 for that instance, so watch
the clock (time.perf_counter) and return your best feasible plan. Each instance runs in a fresh
process; nothing carries over between instances. Standard library, numpy and scipy only; file,
process and network access (open, os, sys, subprocess, multiprocessing, ...) is rejected.

Graded instances: the 6 visible ones (HeuriGym's demo set: lc101, lc201, lr101, lr201, lrc101,
lrc201, given as .pdptw files in your working directory in the original text format) and 24
hidden ones of the same families (lc1, lc2, lr1). Clustered (lc), random (lr) and mixed (lrc)
layouts; type 1 has short horizons and many vehicles, type 2 long horizons and 3-4 vehicles.
Finding a feasible plan with only V vehicles is the main difficulty on many instances.
"""

SEED = '''\
import math


def solve(instance, time_limit):
    """Weak baseline: take requests in order of pickup opening time and append each pickup and
    delivery to the end of the first route that stays feasible, opening a new route if none."""
    nodes, depot, cap = instance["nodes"], instance["depot"], instance["capacity"]

    def d(a, b):
        return round(((nodes[a]["x"] - nodes[b]["x"]) ** 2 + (nodes[a]["y"] - nodes[b]["y"]) ** 2) ** 0.5, 2)

    def feasible(route):
        t, load = 0.0, 0.0
        for a, b in zip(route, route[1:-1]):
            t += d(a, b)
            if t > nodes[b]["late"]:
                return False
            t = max(t, nodes[b]["early"]) + nodes[b]["service"]
            load += nodes[b]["demand"]
            if load > cap:
                return False
        return True

    pickups = sorted((v for v in nodes if v != depot and nodes[v]["pickup"] == 0),
                     key=lambda v: nodes[v]["early"])
    routes = []
    for p in pickups:
        q = nodes[p]["delivery"]
        for r in routes:
            trial = r[:-1] + [p, q, depot]
            if feasible(trial):
                r[:] = trial
                break
        else:
            routes.append([depot, p, q, depot])
    return routes
'''
