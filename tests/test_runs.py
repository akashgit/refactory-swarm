"""Every example configuration runs end to end with the mock agent (no model calls)."""

import asyncio
from pathlib import Path

import pytest

from swarm.config import load_file, resolve
from swarm.engine import run

EXAMPLES = sorted(Path(__file__).parent.parent.joinpath("examples").glob("*.toml"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example_runs_in_mock_mode(path, tmp_path):
    spec = {**load_file(path), "mock": True, "budget": 1.0, "out": str(tmp_path), "name": path.stem}
    cfg = resolve(spec)
    s = asyncio.run(run(cfg))
    assert s["errors"] == 0
    assert s["candidates_valid"] > 0
    started = {}
    for isl in s["islands"]:
        for k, v in isl["stages"]["started"].items():
            started[k] = started.get(k, 0) + v
    if cfg.arm == "bon":
        assert set(started) == {"build"}
    else:
        assert started.get("build", 0) > 0 and started.get("strategize", 0) > 0
    if cfg.arm in ("swarm",):
        assert s["epochs"] >= 1
    assert (tmp_path / path.stem / "summary.json").exists()
