"""Stage allocation policies."""

from collections import Counter

import pytest

from swarm.stages import (DEFAULT_SHARES, MIN_BUILD_SHARE, STAGES, StageState, normalize,
                          shares_from_ratings)


def test_normalize():
    s = normalize({"build": 2, "review": 2})
    assert s == {"research": 0, "strategize": 0, "build": 0.5, "review": 0.5}


def test_ratings_weight_and_floor():
    s = shares_from_ratings({"research": 3, "strategize": 3, "build": 0, "review": 3})
    assert s["build"] == pytest.approx(MIN_BUILD_SHARE)
    assert sum(s.values()) == pytest.approx(1)
    low = shares_from_ratings({"research": 0, "strategize": 0, "build": 3, "review": 0})
    assert low["build"] > DEFAULT_SHARES["build"]


def test_pick_follows_shares():
    st = StageState(mode="fixed", base=normalize({"build": 0.5, "review": 0.25, "strategize": 0.25}))
    for _ in range(400):
        st.started[st.pick(["build", "review", "strategize"])] += 1
    total = sum(st.started.values())
    assert st.started["build"] / total == pytest.approx(0.5, abs=0.02)
    assert st.started["review"] / total == pytest.approx(0.25, abs=0.02)


def test_pick_respects_feasibility():
    st = StageState(mode="fixed", base=normalize({"build": 0.1, "review": 0.9}))
    assert st.pick(["build"]) == "build"


def test_adaptive_stall_and_failures():
    st = StageState(mode="adaptive", base=dict(DEFAULT_SHARES), stall_builds=4)
    base = st.shares()
    for _ in range(8):
        st.record_build(improved=False, made=2, valid=2)
    stalled = st.shares()
    assert stalled["research"] > base["research"] and stalled["strategize"] > base["strategize"]
    assert stalled["build"] >= MIN_BUILD_SHARE - 1e-9
    st.record_build(improved=True, made=2, valid=0)
    st.record_build(improved=True, made=2, valid=0)
    failing = st.shares()
    assert failing["review"] > base["review"]


def test_fixed_ignores_history():
    st = StageState(mode="fixed", base=dict(DEFAULT_SHARES))
    for _ in range(10):
        st.record_build(improved=False, made=1, valid=0)
    assert st.shares() == DEFAULT_SHARES
