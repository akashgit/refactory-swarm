"""Scripts run as `python scripts/x.py`, which puts scripts/ first on sys.path: a script named like
a standard-library module would be imported in its place (scripts/queue.py once replaced `queue`
inside scipy and broke every scipy-based score)."""

import sys
from pathlib import Path


def test_no_script_shadows_stdlib():
    scripts = Path(__file__).parent.parent / "scripts"
    clashes = [p.name for p in scripts.glob("*.py") if p.stem in sys.stdlib_module_names]
    assert not clashes, f"rename these scripts: {clashes}"
