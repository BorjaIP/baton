from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


class AcpxMissing(RuntimeError):
    pass


class Acpx:
    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or os.environ.get("BATON_ACPX") or "acpx"

    def require(self) -> None:
        if shutil.which(self.binary) is None:
            raise AcpxMissing(f"{self.binary} is not on PATH")

    def call(self, args: list[str], cwd: str, timeout: float | None = None) -> subprocess.CompletedProcess:
        self.require()
        return subprocess.run(
            [self.binary, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )

    def stream(self, args: list[str], cwd: str, events: Path, errors: Path, timeout: float | None = None) -> int:
        self.require()
        with events.open("w") as out, errors.open("w") as err:
            process = subprocess.run(
                [self.binary, *args], cwd=cwd, stdout=out, stderr=err, text=True, timeout=timeout, check=False
            )
        return process.returncode

    def ensure(self, agent: str, cwd: str, session: str) -> subprocess.CompletedProcess:
        return self.call([agent, "sessions", "ensure", "--name", session], cwd=cwd, timeout=180)

    def close(self, agent: str, cwd: str, session: str) -> int:
        return self.call([agent, "sessions", "close", session], cwd=cwd, timeout=120).returncode

    def export(self, agent: str, cwd: str, session: str, output: Path) -> subprocess.CompletedProcess:
        return self.call([agent, "sessions", "export", session, "--output", str(output)], cwd=cwd, timeout=300)
