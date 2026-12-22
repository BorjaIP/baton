from __future__ import annotations

import os
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from .config import BatonConfig, CooldownStore

HARNESS_BINARIES: dict[str, tuple[str, ...]] = {
    "antigravity": ("agy", "antigravity"),
    "claude": ("claude",),
    "codex": ("codex",),
    "cursor": ("cursor-agent", "agent"),
    "gemini": ("gemini",),
    "pi": ("pi",),
    "opencode": ("opencode",),
    "copilot": ("copilot",),
    "droid": ("droid",),
    "kiro": ("kiro",),
}

BUILTIN_ALIASES: dict[str, tuple[str, str | None]] = {
    "agy": ("antigravity", None),
    "hydrogen-medium": ("antigravity", "gemini-4-hydrogen-medium"),
    "agy-hydrogen": ("antigravity", "gemini-4-hydrogen-medium"),
    "hydrogen-high": ("antigravity", "gemini-4-hydrogen-high"),
    "neon-medium": ("antigravity", "gemini-4-neon-medium"),
    "agy-neon": ("antigravity", "gemini-4-neon-medium"),
    "carbon-medium": ("antigravity", "gemini-4-carbon-medium"),
    "agy-carbon": ("antigravity", "gemini-4-carbon-medium"),
    "cursor-agent": ("cursor", None),
}

ACCOUNT_PREFIXES: tuple[tuple[str, str, str, str | None], ...] = (
    (".claude-", "claude-", "claude", "CLAUDE_CONFIG_DIR"),
    (".codex-", "codex-", "codex", "CODEX_HOME"),
    (".gemini-", "gemini-", "gemini", "GEMINI_CLI_HOME"),
    (".cursor-", "cursor-", "cursor", "CURSOR_CONFIG_DIR"),
    (".antigravity-", "agy-", "antigravity", None),
)

CLAUDE_ACP_CMD = "npx -y --package=@agentclientprotocol/claude-agent-acp@^0.100.0 -- claude-agent-acp"
CODEX_ACP_CMD = "npx -y --package=@agentclientprotocol/codex-acp@^2.14.1 -- codex-acp"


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

    def _discover_accounts(self) -> dict[str, dict[str, Any]]:
        discovered: dict[str, dict[str, Any]] = {}
        if not self.user_home.is_dir():
            return discovered
        try:
            entries = sorted(self.user_home.iterdir(), key=lambda p: p.name)
        except OSError:
            return discovered
        for entry in entries:
            if not entry.is_dir():
                continue
            for dir_prefix, alias_prefix, harness, env_var in ACCOUNT_PREFIXES:
                if entry.name.startswith(dir_prefix) and len(entry.name) > len(dir_prefix):
                    suffix = entry.name[len(dir_prefix):]
                    alias_name = f"{alias_prefix}{suffix}"
                    item: dict[str, Any] = {"harness": harness, "source": "autodiscovered"}
                    if env_var:
                        item["env"] = {env_var: str(entry)}
                    else:
                        item["app_data_dir"] = str(entry)
                    discovered[alias_name] = item
                    break
        return discovered

    def _alias_table(self) -> dict[str, dict[str, Any]]:
        table: dict[str, dict[str, Any]] = {}
        for name, (harness, model) in BUILTIN_ALIASES.items():
            table[name] = {"harness": harness, "model": model, "source": "builtin"}
        for name, item in self._discover_accounts().items():
            table[name] = item
        for name, item in self.config.aliases.items():
            entry = dict(item)
            entry["source"] = "config"
            table[name] = entry
        return table

    def _build_raw_command(
        self,
        harness: str,
        binary: str | None,
        env: dict[str, str],
        approve: bool,
        command_override: str | None = None,
        app_data_dir: str | None = None,
        harness_override: bool = False,
    ) -> str | None:
        prefix = "env " + " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items()) if env else ""
        if command_override:
            return f"{prefix} {command_override}" if prefix else command_override
        if harness == "antigravity":
            bin_cmd = shlex.quote(binary or "agy")
            cmd = f"{bin_cmd} acp --dangerously-skip-permissions" if approve else f"{bin_cmd} acp"
            if app_data_dir:
                cmd = f"{cmd} --app-data-dir {shlex.quote(app_data_dir)}"
            return f"{prefix} {cmd}" if prefix else cmd
        if harness == "claude":
            return f"{prefix} {CLAUDE_ACP_CMD}" if prefix else None
        if harness == "codex":
            return f"{prefix} {CODEX_ACP_CMD}" if prefix else None
        if harness in ("cursor", "gemini"):
            stock_bin = "cursor-agent" if harness == "cursor" else "gemini"
            flag = "acp" if harness == "cursor" else "--acp"
            on_path = shutil.which(stock_bin)
            if not env and not harness_override and on_path and binary == on_path:
                return None
            cmd = f"{shlex.quote(binary or stock_bin)} {flag}"
            return f"{prefix} {cmd}" if prefix else cmd
        if env:
            return f"{prefix} {shlex.quote(binary or harness)}"
        return None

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

    def resolve_pool(
        self,
        pool_or_targets: str | Sequence[str],
        include_cooled: bool = False,
    ) -> list[ResolvedAgent]:
        if isinstance(pool_or_targets, str):
            if pool_or_targets in ("auto", "default"):
                raw_targets = [h.name for h in self.list_harnesses() if h.installed]
            elif pool_or_targets in self.config.pools:
                raw_targets = list(self.config.pools[pool_or_targets])
            else:
                raw_targets = [t.strip() for t in pool_or_targets.split(",") if t.strip()]
        else:
            raw_targets = [t.strip() for t in pool_or_targets if t.strip()]
        resolved: list[ResolvedAgent] = []
        for target in raw_targets:
            agent = self.resolve(target)
            if not include_cooled and (
                self.cooldowns.is_active(target)
                or self.cooldowns.is_active(agent.name)
                or self.cooldowns.is_active(agent.harness)
            ):
                continue
            resolved.append(agent)
        return resolved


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
