from __future__ import annotations

import os
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from .catalog import (
    ACCOUNT_VARS,
    ACP_ARGS,
    BUILTIN_ALIASES,
    HARNESS_BINARIES,
    NPX_ADAPTERS,
    discover_accounts,
    is_secret,
)
from .config import BatonConfig, CooldownStore


@dataclass(frozen=True)
class ResolvedAgent:
    name: str
    harness: str
    model: str | None = None
    raw_command: str | None = None
    binary: str | None = None
    installed: bool = False
    env: dict[str, str] = field(default_factory=dict)
    source: str = "builtin"
    account: str | None = None


class AgentRegistry:
    def __init__(
        self,
        config: BatonConfig | None = None,
        cooldowns: CooldownStore | None = None,
        search_paths: Sequence[Path | str] | None = None,
        user_home: Path | str | None = None,
    ) -> None:
        self.config = config or BatonConfig()
        self.cooldowns = cooldowns or CooldownStore(self.config.home)
        self._search_paths = [Path(p) for p in search_paths] if search_paths is not None else None
        self.user_home = Path(user_home) if user_home is not None else Path.home()

    def _dirs(self) -> list[Path]:
        if self._search_paths is not None:
            return self._search_paths
        raw = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        raw.extend([self.user_home / ".local/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), self.user_home / "bin"])
        seen: set[Path] = set()
        unique: list[Path] = []
        for entry in raw:
            if entry not in seen:
                seen.add(entry)
                unique.append(entry)
        return unique

    def _find_binary(self, names: Sequence[str]) -> str | None:
        dirs = self._dirs()
        for name in names:
            if "/" in name:
                candidate = Path(name)
                if _is_executable(candidate):
                    return str(candidate)
                continue
            for directory in dirs:
                candidate = directory / name
                if _is_executable(candidate):
                    return str(candidate)
        return None

    def _alias_table(self) -> dict[str, dict[str, Any]]:
        table: dict[str, dict[str, Any]] = {}
        for name, (harness, model) in BUILTIN_ALIASES.items():
            table[name] = {"harness": harness, "model": model, "source": "builtin"}
        for name, item in discover_accounts(self.user_home).items():
            table[name] = item
        for name, item in self.config.aliases.items():
            entry = dict(item)
            entry["source"] = "config"
            table[name] = entry
        return table

    def _build_raw_command(
        self,
        name: str,
        harness: str,
        binary: str | None,
        env: dict[str, str],
        approve: bool,
        command_override: str | None = None,
        app_data_dir: str | None = None,
        harness_override: bool = False,
    ) -> str | None:
        prefix = _env_prefix(name, env)
        if command_override:
            return prefix + command_override
        if harness in NPX_ADAPTERS:
            return prefix + NPX_ADAPTERS[harness] if prefix else None
        if harness not in ACP_ARGS:
            return prefix + shlex.quote(binary or harness) if prefix else None
        stock = HARNESS_BINARIES[harness][0]
        if harness != "antigravity" and not prefix and not harness_override:
            if binary is None or shutil.which(stock) == binary:
                return None
        command = f"{shlex.quote(binary or stock)} {ACP_ARGS[harness]}"
        if harness == "antigravity" and approve:
            command += " --dangerously-skip-permissions"
        if app_data_dir:
            command += f" --app-data-dir {shlex.quote(app_data_dir)}"
        return prefix + command

    def _resolve_harness(
        self,
        name: str,
        harness: str,
        model: str | None,
        env: dict[str, str],
        approve: bool,
        source: str,
        command_override: str | None = None,
        app_data_dir: str | None = None,
    ) -> ResolvedAgent:
        h_cfg = self.config.harnesses.get(harness, {})
        merged_env = {**dict(h_cfg.get("env", {})), **env}
        override_cmd = command_override or h_cfg.get("command")
        cfg_binary = h_cfg.get("binary")
        candidates = (cfg_binary,) if cfg_binary else HARNESS_BINARIES.get(harness, (harness,))
        binary = self._find_binary(candidates)
        resolved_model = model or h_cfg.get("model")
        raw_command = self._build_raw_command(
            name=name,
            harness=harness,
            binary=binary,
            env=merged_env,
            approve=approve,
            command_override=override_cmd,
            app_data_dir=app_data_dir,
            harness_override=bool(h_cfg),
        )
        return ResolvedAgent(
            name=name, harness=harness, model=resolved_model, raw_command=raw_command,
            binary=binary, installed=binary is not None, env=merged_env, source=source,
            account=app_data_dir or next((merged_env[var] for var in sorted(ACCOUNT_VARS) if var in merged_env), None),
        )

    def resolve(self, target: str, model: str | None = None, approve: bool = True) -> ResolvedAgent:
        name, inline_model = _parse_target(target)
        aliases = self._alias_table()
        if name in aliases:
            entry = aliases[name]
            harness = entry["harness"]
            chosen_model = model or inline_model or entry.get("model")
            return self._resolve_harness(
                name=name,
                harness=harness,
                model=chosen_model,
                env=dict(entry.get("env", {})),
                approve=approve,
                source=entry.get("source", "builtin"),
                command_override=entry.get("command"),
                app_data_dir=entry.get("app_data_dir"),
            )
        if name in HARNESS_BINARIES or name in self.config.harnesses:
            source = "config" if name in self.config.harnesses and name not in HARNESS_BINARIES else "builtin"
            return self._resolve_harness(
                name=name,
                harness=name,
                model=model or inline_model,
                env={},
                approve=approve,
                source=source,
            )
        binary = self._find_binary((name,))
        return ResolvedAgent(
            name=name, harness=name, model=model or inline_model, raw_command=None,
            binary=binary, installed=binary is not None, env={}, source="passthrough",
        )

    def list_harnesses(self) -> list[ResolvedAgent]:
        names = list(HARNESS_BINARIES.keys())
        for name in self.config.harnesses:
            if name not in HARNESS_BINARIES:
                names.append(name)
        return [self.resolve(name) for name in names]

    def list_aliases(self) -> list[ResolvedAgent]:
        return [self.resolve(name) for name in self._alias_table()]

    def is_alias(self, name: str) -> bool:
        return name in self._alias_table()

    def is_cooled(self, target: str) -> bool:
        agent = self.resolve(target)
        active = self.cooldowns.active()
        if target in active or agent.name in active:
            return True
        return agent.account is None and agent.harness in active

    def pool_targets(self, pool_or_targets: str | Sequence[str]) -> list[str]:
        if not isinstance(pool_or_targets, str):
            raw = list(pool_or_targets)
        elif pool_or_targets in self.config.pools:
            raw = list(self.config.pools[pool_or_targets])
        elif pool_or_targets in ("auto", "default"):
            raw = [h.name for h in self.list_harnesses() if h.installed]
        else:
            raw = pool_or_targets.split(",")
        return [str(target).strip() for target in raw if str(target).strip()]

    def resolve_pool(
        self,
        pool_or_targets: str | Sequence[str],
        include_cooled: bool = False,
    ) -> list[ResolvedAgent]:
        targets = self.pool_targets(pool_or_targets)
        return [self.resolve(target) for target in targets if include_cooled or not self.is_cooled(target)]


def _env_prefix(name: str, env: dict[str, str]) -> str:
    if not env:
        return ""
    visible = {key: value for key, value in env.items() if not is_secret(key)}
    if len(visible) < len(env):
        visible["BATON_ALIAS"] = name
    return "env " + " ".join(f"{key}={shlex.quote(value)}" for key, value in visible.items()) + " "


def _is_executable(candidate: Path) -> bool:
    try:
        return candidate.is_file() and os.access(candidate, os.X_OK)
    except OSError:
        return False


def _parse_target(target: str) -> tuple[str, str | None]:
    if "@" in target:
        name, model = target.split("@", 1)
        return name, model or None
    if ":" in target:
        name, model = target.split(":", 1)
        return name, model or None
    return target, None
