from __future__ import annotations

import re
from pathlib import Path
from typing import Any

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
    "kiro": ("kiro-cli-chat", "kiro-cli", "kiro"),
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

ACCOUNT_VARS = {env_var for _, _, _, env_var in ACCOUNT_PREFIXES if env_var}

NPX_ADAPTERS: dict[str, str] = {
    "claude": "npx -y --package=@agentclientprotocol/claude-agent-acp@^0.100.0 -- claude-agent-acp",
    "codex": "npx -y --package=@agentclientprotocol/codex-acp@^2.14.1 -- codex-acp",
    "pi": "npx -y --package=pi-acp@^0.0.36 -- pi-acp",
}

ACP_ARGS: dict[str, str] = {
    "antigravity": "acp",
    "cursor": "acp",
    "gemini": "--acp",
    "opencode": "acp",
    "copilot": "--acp --stdio",
    "droid": "exec --output-format acp",
    "kiro": "acp",
}

SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|COOKIE", re.IGNORECASE)


def is_secret(name: str) -> bool:
    return bool(SECRET_NAME.search(name))


def redact(env: dict[str, str]) -> dict[str, str]:
    return {name: "***" if is_secret(name) else value for name, value in env.items()}


def discover_accounts(user_home: Path) -> dict[str, dict[str, Any]]:
    try:
        entries = sorted((entry for entry in user_home.iterdir() if entry.is_dir()), key=lambda p: p.name)
    except OSError:
        return {}
    found: dict[str, dict[str, Any]] = {}
    for entry in entries:
        for dir_prefix, alias_prefix, harness, env_var in ACCOUNT_PREFIXES:
            suffix = entry.name[len(dir_prefix):]
            if not entry.name.startswith(dir_prefix) or not suffix:
                continue
            item: dict[str, Any] = {"harness": harness, "source": "autodiscovered"}
            if env_var:
                item["env"] = {env_var: str(entry)}
            else:
                item["app_data_dir"] = str(entry)
            found[f"{alias_prefix}{suffix}"] = item
    return found
