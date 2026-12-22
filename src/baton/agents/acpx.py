from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

FALLBACK_ACPX_PATHS = (
    Path.home() / ".local" / "bin" / "acpx",
    Path("/opt/homebrew/bin/acpx"),
    Path("/usr/local/bin/acpx"),
)


class AcpxMissing(RuntimeError):
    pass


class Acpx:
    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or os.environ.get("BATON_ACPX") or "acpx"

    def _resolve_binary(self) -> str:
        found = shutil.which(self.binary)
        if found is not None:
            return found
        if self.binary == "acpx":
            for candidate in FALLBACK_ACPX_PATHS:
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    return str(candidate)
        raise AcpxMissing(f"{self.binary} is not on PATH")

    def require(self) -> None:
        self._resolve_binary()

    def call(
        self,
        args: list[str],
        cwd: str,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        binary = self._resolve_binary()
        run_env = {**os.environ, **env} if env else None
        return subprocess.run(
            [binary, *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=run_env,
            check=False,
        )

    def stream(
        self,
        args: list[str],
        cwd: str,
        events: Path,
        errors: Path,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> int:
        binary = self._resolve_binary()
        run_env = {**os.environ, **env} if env else None
        with events.open("w") as out, errors.open("w") as err:
            process = subprocess.run(
                [binary, *args],
                cwd=cwd,
                stdout=out,
                stderr=err,
                text=True,
                timeout=timeout,
                env=run_env,
                check=False,
            )
        return process.returncode

    def prompt_args(
        self,
        agent: str,
        session: str,
        file: Path | str,
        approve: bool = True,
        raw_command: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> list[str]:
        args = ["--format", "json", "--json-strict", "--approve-all" if approve else "--approve-reads"]
        if model:
            args.extend(["--model", model])
        if timeout:
            args.extend(["--timeout", str(int(timeout))])
        if raw_command:
            args.extend(["--agent", raw_command])
        else:
            args.append(agent)
        args.extend(["prompt", "-s", session, "--file", str(file)])
        return args

    def ensure(
        self,
        agent: str,
        cwd: str,
        session: str,
        raw_command: str | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        prefix = ["--agent", raw_command] if raw_command else [agent]
        return self.call([*prefix, "sessions", "ensure", "--name", session], cwd=cwd, timeout=180, env=env)

    def close(
        self,
        agent: str,
        cwd: str,
        session: str,
        raw_command: str | None = None,
        env: dict[str, str] | None = None,
    ) -> int:
        prefix = ["--agent", raw_command] if raw_command else [agent]
        return self.call([*prefix, "sessions", "close", session], cwd=cwd, timeout=120, env=env).returncode

    def export(
        self,
        agent: str,
        cwd: str,
        session: str,
        output: Path,
        raw_command: str | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        prefix = ["--agent", raw_command] if raw_command else [agent]
        return self.call(
            [*prefix, "sessions", "export", session, "--output", str(output)],
            cwd=cwd,
            timeout=300,
            env=env,
        )
