"""Run untrusted, model-written code in a subprocess with a timeout and a CPU limit."""

from __future__ import annotations

import asyncio
import functools
import os
import platform
import resource
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

PYTHON = sys.executable  # the project venv: numpy and scipy available
REPO = Path(__file__).resolve().parents[2]
WORK = "/tmp/.work"  # where an isolated process sees its working directory

# Linux namespaces for model-written code: no network, its own process table (so no other
# process's /proc/<pid>/cwd), private /tmp and /dev/shm, the home directory and the repo
# replaced by empty directories except the Python install (mounted read-only), and address-space
# randomisation off so id() and set order repeat. Needs unprivileged user namespaces.
# SWARM_ISOLATE: "auto" (default: on where available), "1" (required), "0" (off).
_UNSHARE = ["unshare", "--user", "--map-root-user", "--mount", "--net", "--pid", "--fork",
            "--mount-proc"]


@functools.cache
def isolation_available() -> bool:
    if sys.platform != "linux" or not shutil.which("unshare"):
        return False
    try:
        r = subprocess.run([*_UNSHARE, "/bin/sh", "-c", "mount -t tmpfs tmpfs /tmp"],
                           capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def isolation_enabled() -> bool:
    mode = os.environ.get("SWARM_ISOLATE", "auto")
    if mode == "0":
        return False
    if isolation_available():
        return True
    if mode == "1":
        raise RuntimeError("SWARM_ISOLATE=1 but Linux user namespaces (unshare) are unavailable")
    return False


def _under(path: Path, roots: list[Path]) -> bool:
    return any(path == r or r in path.parents for r in roots)


def isolate(argv: list[str], cwd: Path) -> list[str]:
    """argv wrapped to run isolated (see above) with `cwd` mounted at WORK, or argv unchanged when
    isolation is off. The wrapped command's working directory does not matter."""
    if not isolation_enabled():
        return argv
    home = Path.home().resolve()
    hide = [home] + ([REPO] if not _under(REPO, [home]) else [])
    hide += [Path(p).resolve() for p in os.environ.get("SWARM_HIDE", "").split(":") if p]
    hide = [h for h in hide if h.is_dir() and not _under(h, [Path("/tmp")])]
    keep = sorted({Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(),
                   Path(sys.executable).resolve().parent, REPO / "src"})
    keep = [k for k in keep if k.is_dir() and _under(k, hide)]
    q = shlex.quote
    lines = ["set -e", f"cd {q(str(cwd))}",
             # A fresh /tmp hides other candidates' directories; "." still reaches cwd.
             "mount -t tmpfs -o mode=1777 tmpfs /tmp", f"mkdir {WORK} /tmp/.keep",
             f"mount -c --bind . {WORK}"]
    for i, k in enumerate(keep):
        lines += [f"mkdir /tmp/.keep/{i}", f"mount --bind {q(str(k))} /tmp/.keep/{i}"]
    lines += [f"mount -t tmpfs tmpfs {q(str(h))}" for h in hide]
    for i, k in enumerate(keep):
        lines += [f"mkdir -p {q(str(k))}", f"mount --bind /tmp/.keep/{i} {q(str(k))}",
                  f"mount -o remount,bind,ro {q(str(k))}", f"umount /tmp/.keep/{i}"]
    lines += [f"mount -t tmpfs tmpfs {d}" for d in ("/dev/shm", "/var/tmp") if Path(d).is_dir()]
    lines += ["rm -rf /tmp/.keep", f"cd {WORK}"]
    run = '"$@"'
    if shutil.which("setarch"):
        run = f"setarch {q(platform.machine())} -R {run}"
    # Not exec: the shell stays as the namespace's process 1, so the program gets normal signal
    # handling, and every process it leaves behind dies when the shell exits.
    lines.append(f"{run}; exit $?")
    return [*_UNSHARE, "/bin/sh", "-c", "\n".join(lines), "sh", *argv]


def returncode(rc: int | None, isolated: bool) -> int | None:
    """An isolated program runs under a shell, which reports death by signal N as exit 128 + N;
    give it back as -N, as for a program run directly."""
    if isolated and rc is not None and 128 < rc <= 128 + 64:
        return 128 - rc
    return rc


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
    isolated: bool = False,
) -> ProcResult:
    """Run argv in cwd. isolated=True (for model-written code) applies `isolate` where available;
    the program then sees cwd as WORK and HOME is set to it."""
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
    isolated = isolated and isolation_enabled()
    if isolated:
        argv = isolate(argv, cwd)
        base_env["HOME"] = WORK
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
    try:  # anything the program left running in its session
        os.killpg(proc.pid, 9)
    except (ProcessLookupError, PermissionError):
        pass
    return ProcResult(
        None if timed_out else returncode(proc.returncode, isolated),
        out.decode("utf-8", "replace")[:max_output],
        err.decode("utf-8", "replace")[:max_output],
        timed_out,
    )


def tail(text: str, n: int = 1500) -> str:
    return text if len(text) <= n else "..." + text[-n:]
