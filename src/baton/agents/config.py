from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_COOLDOWN_SECONDS = 3600
WRITES = threading.RLock()


def default_home() -> Path:
    return Path(os.environ.get("BATON_HOME") or Path.home() / ".baton")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(handle, "w") as out:
        out.write(json.dumps(data, indent=2) + "\n")
    os.replace(temporary, path)


class BatonConfig:
    def __init__(self, home: Path | None = None) -> None:
        self._home = home

    @property
    def home(self) -> Path:
        return self._home or default_home()

    @property
    def path(self) -> Path:
        return self.home / "config.json"

    def load(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
            "harnesses": {},
            "aliases": {},
            "pools": {},
        }
        if not self.path.exists():
            return base
        raw = json.loads(self.path.read_text())
        if isinstance(raw, dict):
            if "cooldown_seconds" in raw:
                base["cooldown_seconds"] = int(raw["cooldown_seconds"])
            for key in ("harnesses", "aliases", "pools"):
                val = raw.get(key)
                if isinstance(val, dict):
                    base[key] = dict(val)
        return base

    def save(self, data: dict[str, Any]) -> None:
        write_json(self.path, data)

    @property
    def cooldown_seconds(self) -> int:
        return int(self.load().get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))

    @property
    def harnesses(self) -> dict[str, dict[str, Any]]:
        return self.load()["harnesses"]

    @property
    def aliases(self) -> dict[str, dict[str, Any]]:
        return self.load()["aliases"]

    @property
    def pools(self) -> dict[str, list[str]]:
        return self.load()["pools"]

    def set_alias(
        self,
        name: str,
        harness: str,
        model: str | None = None,
        env: dict[str, str] | None = None,
        command: str | None = None,
    ) -> dict[str, Any]:
        data = self.load()
        entry: dict[str, Any] = {"harness": harness}
        if model:
            entry["model"] = model
        if env:
            entry["env"] = dict(env)
        if command:
            entry["command"] = command
        data["aliases"][name] = entry
        self.save(data)
        return entry

    def remove_alias(self, name: str) -> bool:
        data = self.load()
        if name not in data["aliases"]:
            return False
        del data["aliases"][name]
        self.save(data)
        return True

    def set_pool(self, name: str, targets: list[str]) -> list[str]:
        data = self.load()
        items = list(targets)
        data["pools"][name] = items
        self.save(data)
        return items

    def remove_pool(self, name: str) -> bool:
        data = self.load()
        if name not in data["pools"]:
            return False
        del data["pools"][name]
        self.save(data)
        return True

    def set_harness(
        self,
        name: str,
        binary: str | None = None,
        command: str | None = None,
        env: dict[str, str] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        data = self.load()
        entry = dict(data["harnesses"].get(name, {}))
        if binary is not None:
            entry["binary"] = binary
        if command is not None:
            entry["command"] = command
        if env is not None:
            entry["env"] = dict(env)
        if model is not None:
            entry["model"] = model
        data["harnesses"][name] = entry
        self.save(data)
        return entry


class CooldownStore:
    def __init__(self, home: Path | None = None) -> None:
        self._home = home

    @property
    def home(self) -> Path:
        return self._home or default_home()

    @property
    def path(self) -> Path:
        return self.home / "cooldowns.json"

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text())
        return raw if isinstance(raw, dict) else {}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        write_json(self.path, data)

    def mark(
        self,
        target: str,
        seconds: float | int = DEFAULT_COOLDOWN_SECONDS,
        reason: str | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.time() if now is None else now
        entry: dict[str, Any] = {"until": ts + seconds, "marked_at": ts}
        if reason is not None:
            entry["reason"] = reason
        with WRITES:
            data = self._load()
            data[target] = entry
            self._save(data)
        return entry

    def is_active(self, target: str, now: float | None = None) -> bool:
        ts = time.time() if now is None else now
        entry = self._load().get(target)
        return bool(entry and float(entry.get("until", 0)) > ts)

    def clear(self, target: str | None = None) -> None:
        if target is None:
            self._save({})
            return
        with WRITES:
            data = self._load()
            if target in data:
                del data[target]
                self._save(data)

    def active(self, now: float | None = None) -> dict[str, dict[str, Any]]:
        ts = time.time() if now is None else now
        return {
            target: entry
            for target, entry in self._load().items()
            if float(entry.get("until", 0)) > ts
        }
