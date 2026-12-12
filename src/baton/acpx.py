from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path


def binary() -> str:
    return os.environ.get("BATON_ACPX") or "acpx"


def available() -> bool:
    return shutil.which(binary()) is not None


def call(args: list[str], cwd: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [binary(), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def stream(args: list[str], cwd: str, events: Path, errors: Path, timeout: float | None = None) -> int:
    with events.open("w") as out, errors.open("w") as err:
        proc = subprocess.run(
            [binary(), *args],
            cwd=cwd,
            stdout=out,
            stderr=err,
            text=True,
            timeout=timeout,
            check=False,
        )
    return proc.returncode


def ensure_session(agent: str, cwd: str, session: str) -> int:
    return call([agent, "sessions", "ensure", "--name", session], cwd=cwd, timeout=180).returncode


def close_session(agent: str, cwd: str, session: str) -> int:
    return call([agent, "sessions", "close", session], cwd=cwd, timeout=120).returncode


def export_session(agent: str, cwd: str, session: str, output: Path) -> subprocess.CompletedProcess:
    return call([agent, "sessions", "export", session, "--output", str(output)], cwd=cwd, timeout=300)
