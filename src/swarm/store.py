"""Run state on disk: an append-only event log and content-addressed artifacts.

The asyncio loop is the only writer, so appends need no lock.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


class RunStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.objects = root / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)
        self._events = (root / "events.jsonl").open("a", encoding="utf-8")
        self.t0 = time.time()

    def put(self, content: str) -> str:
        sha = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        path = self.objects / sha
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        return sha

    def get(self, sha: str) -> str:
        return (self.objects / sha).read_text(encoding="utf-8")

    def event(self, ev: str, /, **data: Any) -> None:
        record = {"t": round(time.time() - self.t0, 3), "ev": ev, **data}
        self._events.write(json.dumps(record, default=str) + "\n")
        self._events.flush()

    def write_json(self, name: str, obj: Any) -> None:
        (self.root / name).write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")

    def close(self) -> None:
        self._events.close()
