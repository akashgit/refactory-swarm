"""Config file and flag resolution."""

from pathlib import Path

import pytest

from swarm.config import TEMPLATE, describe, load_file, resolve

EXAMPLES = sorted(Path(__file__).parent.parent.joinpath("examples").glob("*.toml"))


def test_template_round_trip(tmp_path):
    f = tmp_path / "swarm.toml"
    f.write_text(TEMPLATE.format(name="swarm.toml", layout="flat"))
    cfg = resolve(load_file(f))
    assert (cfg.arm, cfg.islands, cfg.slots_per_island) == ("flat", 1, 4)
    assert cfg.model == "claude-haiku-5-5" and cfg.allocation == "rules"


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_resolve(path):
    cfg = resolve(load_file(path))
    assert describe(cfg)
    agents = cfg.islands * cfg.slots_per_island
    assert agents == (1 if cfg.arm == "single" else 6)


@pytest.mark.parametrize("layout,agents,groups,shape", [
    ("flat", 6, None, (1, 6)), ("best-of-n", 8, None, (1, 8)), ("single", 6, None, (1, 1)),
    ("islands", 6, 3, (3, 2)), ("swarm", 9, 3, (3, 3)), ("swarm", 8, 2, (2, 4)),
])
def test_team_shape(layout, agents, groups, shape):
    cfg = resolve({"problem": "c2", "layout": layout, "agents": agents, "groups": groups})
    assert (cfg.islands, cfg.slots_per_island) == shape


def test_legacy_flags():
    cfg = resolve({"problem": "c2", "arm": "swarm", "islands": 3, "slots": 2, "no_migrant": True})
    assert (cfg.arm, cfg.islands, cfg.slots_per_island, cfg.migrate_elite) == ("swarm", 3, 2, False)
    assert cfg.label == "swarm-nomig"


def test_shares_imply_fixed_and_normalise():
    cfg = resolve({"problem": "c2", "shares": "build=3,review=1"})
    assert cfg.allocation == "fixed"
    assert cfg.shares["build"] == pytest.approx(0.75) and cfg.shares["research"] == 0


@pytest.mark.parametrize("spec,msg", [
    ({"layout": "swarm", "agents": 7}, "multiple of groups"),
    ({"layout": "ring"}, "unknown layout"),
    ({"stages": "greedy"}, "unknown stage allocation"),
    ({"shares": "build=1,reviw=1"}, "unknown stage"),
    ({"shares": "review=1"}, "build share must be > 0"),
    ({"migrate": "everything"}, "unknown migrate"),
    ({"models": {"reviewer": "x"}}, "not a stage"),
])
def test_errors(spec, msg):
    with pytest.raises(ValueError, match=msg):
        resolve({"problem": "c2", **spec})


def test_unknown_key_suggests(tmp_path):
    f = tmp_path / "bad.toml"
    f.write_text('problem = "c2"\n[team]\nlayot = "flat"\n')
    with pytest.raises(ValueError, match="did you mean 'layout'"):
        load_file(f)
