"""Keep optional Claude sign-ins separate, using ant's own auth storage."""

from __future__ import annotations

import os
import re
from pathlib import Path

ACCOUNT_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


def selected_account() -> str:
    """An empty setting keeps the original Flash and system CLI login."""

    name = os.environ.get("FLASH_SETTING_ACCOUNT", "").strip().lower()
    if name and not ACCOUNT_ID.fullmatch(name):
        raise ValueError(
            "Claude Account must be 1–32 letters, digits, hyphens or "
            "underscores, starting with a letter or digit."
        )
    return name


def auth_dir(name: str) -> Path:
    return Path.home() / ".flash" / "claude-accounts" / name


def auth_settings(name: str) -> dict[str, str]:
    return {
        "ANTHROPIC_CONFIG_DIR": str(auth_dir(name)),
        "ANTHROPIC_PROFILE": "default",
    }


def prepare_sdk(name: str) -> None:
    """Called only by the one-request provider process."""

    for key in tuple(os.environ):
        if key.startswith("ANTHROPIC_"):
            os.environ.pop(key)
    os.environ.update(auth_settings(name))


def login_env(name: str) -> dict[str, str]:
    """Don't forward settings or the default account's auth to ant."""

    return {
        **{
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("ANTHROPIC_", "FLASH_SETTING_"))
            and key not in {"FLASH_SETTINGS", "FLASH_WEB_TOKEN"}
        },
        **auth_settings(name),
    }


def signed_in(name: str) -> bool:
    """ant's documented on-disk credential path; never read the tokens."""

    return (auth_dir(name) / "credentials" / "default.json").is_file()
