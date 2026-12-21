"""List saved Claude profiles for Flash's account picker, never tokens."""
from __future__ import annotations

import json
import os
from pathlib import Path

from accounts import ACCOUNT_ID


def choices() -> list[dict[str, str]]:
    root = Path.home() / ".flash" / "claude-accounts"
    found = [{"value": "", "label": "Default account"}]
    if not root.is_dir():
        return found
    saved = os.environ.get("FLASH_SETTING_ACCOUNT", "").strip()
    for profile in sorted(root.iterdir(), key=lambda item: item.name):
        if (not ACCOUNT_ID.fullmatch(profile.name) or profile.is_symlink()
                or not profile.is_dir()):
            continue
        credentials = profile / "credentials" / "default.json"
        if (credentials.is_file() and not credentials.is_symlink()
                and not credentials.parent.is_symlink()):
            value = saved if saved.lower() == profile.name else profile.name
            found.append({"value": value, "label": profile.name})
        if len(found) >= 128:
            break
    return found


if __name__ == "__main__":
    print(json.dumps(choices()))
