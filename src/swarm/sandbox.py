"""Run untrusted, model-written code in a subprocess with a timeout and a CPU limit."""

from __future__ import annotations

import asyncio
import os
import resource
import sys
from dataclasses import dataclass
from pathlib import Path

PYTHON = sys.executable  # the project venv: numpy and scipy available


@dataclass
class ProcResult:
    returncode: int | None  # None on timeout
    stdout: str
    stderr: str
    timed_out: bool


def _limits(cpu_s: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))


async def run(
    argv: list[str],
    cwd: Path,
    timeout_s: float,
    env: dict[str, str] | None = None,
    stdin: str | None = None,
    max_output: int = 200_000,
) -> ProcResult:
    base_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(cwd),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }
    if env:
        base_env.update(env)
    cpu = int(timeout_s * 2) + 5
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=base_env,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        preexec_fn=lambda: _limits(cpu),
        start_new_session=True,
    )
    try:
        out, err = await asyncio.wait_for(
            proc.communicate(stdin.encode("utf-8") if stdin is not None else None), timeout_s
        )
        timed_out = False
    except asyncio.TimeoutError:
        try:
            os.killpg(proc.pid, 9)
        except ProcessLookupError:
            pass
        out, err = await proc.communicate()
        timed_out = True
    return ProcResult(
        None if timed_out else proc.returncode,
        out.decode("utf-8", "replace")[:max_output],
        err.decode("utf-8", "replace")[:max_output],
        timed_out,
    )


def tail(text: str, n: int = 1500) -> str:
    return text if len(text) <= n else "..." + text[-n:]
