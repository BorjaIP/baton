from __future__ import annotations

import os
import shutil
import signal
import subprocess
from pathlib import Path

FALLBACK_ACPX_PATHS = (
    Path.home() / ".local" / "bin" / "acpx",
    Path("/opt/homebrew/bin/acpx"),
    Path("/usr/local/bin/acpx"),
)
TIMEOUT_EXIT = 3
INTERRUPTED_EXIT = 130
TIMEOUT_GRACE = 30.0
STOP_GRACE = 15.0


class AcpxMissing(RuntimeError):
    pass


class Acpx:
    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or os.environ.get("BATON_ACPX") or "acpx"
        self._live: set[subprocess.Popen] = set()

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
        try:
            return subprocess.run(
                [binary, *args],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=_environment(env),
                check=False,
            )
        except subprocess.TimeoutExpired:
            message = f"acpx {' '.join(args[-4:])} gave no answer in {timeout:g}s"
            return subprocess.CompletedProcess([binary, *args], TIMEOUT_EXIT, stdout="", stderr=message)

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
        with events.open("w") as out, errors.open("w") as err:
            process = subprocess.Popen(
                [binary, *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=_environment(env)
            )
            self._live.add(process)
            try:
                return process.wait(timeout=timeout + TIMEOUT_GRACE if timeout else None)
            except subprocess.TimeoutExpired:
                _stop(process)
                return TIMEOUT_EXIT
            except KeyboardInterrupt:
                _stop(process)
                return INTERRUPTED_EXIT
            finally:
                self._live.discard(process)

    def interrupt(self) -> None:
        for process in list(self._live):
            if process.poll() is None:
                process.send_signal(signal.SIGINT)

    def prompt_args(
        self,
        agent: str,
        session: str,
        file: Path | str,
        approve: bool | str | None = True,
        raw_command: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> list[str]:
        policy = approve if isinstance(approve, str) and approve else "--approve-all" if approve else "--approve-reads"
        args = ["--format", "json", "--json-strict", policy]
        if model:
            args.extend(["--model", model])
        if timeout:
            args.extend(["--timeout", str(max(1, int(timeout)))])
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


def _environment(extra: dict[str, str] | None) -> dict[str, str]:
    env = {**os.environ, **(extra or {})}
    known = env.get("PATH", "").split(os.pathsep)
    missing = [str(path.parent) for path in FALLBACK_ACPX_PATHS if str(path.parent) not in known]
    return {**env, "PATH": os.pathsep.join([entry for entry in known if entry] + missing)}


def _stop(process: subprocess.Popen) -> None:
    try:
        process.send_signal(signal.SIGINT)
        process.wait(timeout=STOP_GRACE)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
