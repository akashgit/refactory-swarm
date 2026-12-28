"""Example problem file, graded with score(): a short round trip through 200 cities.

    swarm check examples/problems/tsp.py
    swarm run --problem examples/problems/tsp.py --budget 1 --model claude-haiku-5-5

The candidate's main() reads cities.json (shipped via FILES) and returns a tour. Score 1.0 is the
nearest-neighbour tour, the seed (cities in index order) scores 0.14, plain 2-opt from the
nearest-neighbour tour reaches 1.22, and stronger local search (Or-opt, Lin-Kernighan) goes higher.

This shows how the interface works; it is not a good benchmark. In a $0.25 Haiku smoke run, the
first builds reached 1.274 within minutes, and 17 candidates never beat it.
"""

import json
import math
import random

NAME = "tsp200"
TIMEOUT_S = 60

_rng = random.Random(2026)
CITIES = [[round(_rng.random(), 6), round(_rng.random(), 6)] for _ in range(200)]
FILES = {"cities.json": json.dumps(CITIES)}


def _length(tour):
    return sum(math.dist(CITIES[a], CITIES[b]) for a, b in zip(tour, tour[1:] + tour[:1]))


def _nearest_neighbour():
    tour, left = [0], set(range(1, len(CITIES)))
    while left:
        here = CITIES[tour[-1]]
        nxt = min(left, key=lambda j: math.dist(here, CITIES[j]))
        tour.append(nxt)
        left.remove(nxt)
    return tour


NN_LENGTH = _length(_nearest_neighbour())

BRIEF = f"""\
Find a short closed tour (travelling salesman) through 200 cities in the unit square. The file
cities.json in the working directory holds a list of 200 [x, y] coordinates; city i is entry i.

main() returns {{"tour": [i0, i1, ..., i199]}}: every city index 0..199 exactly once. The tour
returns from the last city to the first. Score = {NN_LENGTH:.6f} / (your tour length), where
{NN_LENGTH:.6f} is the length of the nearest-neighbour tour from city 0. So 1.0 matches
nearest neighbour, and higher is better.
"""

SEED = """\
import json


def main():
    cities = json.load(open("cities.json"))
    return {"tour": list(range(len(cities)))}
"""


def score(output):
    tour = output.get("tour")
    if not isinstance(tour, list) or sorted(tour) != list(range(len(CITIES))):
        return None, "tour must list every city index 0..199 exactly once"
    length = _length(tour)
    return NN_LENGTH / length, f"tour length {length:.6f} (nearest-neighbour tour {NN_LENGTH:.6f})"
