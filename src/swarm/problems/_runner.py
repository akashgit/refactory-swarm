"""Run a candidate program's `main()` and write its construction as JSON.

Usage: python -I _runner.py <program.py> <out.json>
Accepts `main()` or `main(inp)`; the return value is the construction dict, or the
discovery_math form {"files": {"construction.json": "<json text>"}}.
"""

import importlib.util
import inspect
import json
import sys


def main() -> None:
    program, out = sys.argv[1], sys.argv[2]
    spec = importlib.util.spec_from_file_location("candidate", program)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, "main", None)
    if fn is None:
        raise SystemExit("program defines no main()")
    result = fn({}) if inspect.signature(fn).parameters else fn()
    if isinstance(result, dict) and isinstance(result.get("files"), dict):
        text = result["files"].get("construction.json")
        result = json.loads(text) if isinstance(text, str) else text
    if not isinstance(result, dict):
        raise SystemExit(f"main() returned {type(result).__name__}, expected a dict")
    with open(out, "w") as fh:
        json.dump(result, fh)


if __name__ == "__main__":
    main()
