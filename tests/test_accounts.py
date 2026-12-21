"""Exercise the real extension entry points, with fake ant and SDK."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE_ANT = """
import os
import sys
from pathlib import Path

assert sys.argv[1:] == ["auth", "login"]
assert "ANTHROPIC_API_KEY" not in os.environ
assert "ANTHROPIC_AUTH_TOKEN" not in os.environ
assert "FLASH_SETTING_API_KEY" not in os.environ
assert "FLASH_WEB_TOKEN" not in os.environ
assert os.environ["ANTHROPIC_PROFILE"] == "default"
root = Path(os.environ["ANTHROPIC_CONFIG_DIR"])
credentials = root / "credentials" / "default.json"
credentials.parent.mkdir(parents=True)
credentials.write_text(root.name)
"""
FAKE_SDK = """
import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

class APIError(Exception):
    pass

class BadRequestError(APIError):
    pass

class AuthenticationError(APIError):
    pass

class Block:
    type = "text"

    def model_dump(self, **options):
        return {"type": "text", "text": "fixture reply"}

class Anthropic:
    count = 0

    def __init__(self, **options):
        Anthropic.count += 1
        name = os.environ.get("FLASH_SETTING_ACCOUNT", "").strip().lower()
        if name:
            assert "api_key" not in options
            assert "ANTHROPIC_API_KEY" not in os.environ
            assert "ANTHROPIC_AUTH_TOKEN" not in os.environ
            assert "ANTHROPIC_CUSTOM_HEADERS" not in os.environ
            assert os.environ["ANTHROPIC_PROFILE"] == "default"
            root = Path(os.environ["ANTHROPIC_CONFIG_DIR"])
            assert root.name == name
            assert (root / "credentials" / "default.json").read_text() == name
        else:
            assert os.environ["ANTHROPIC_API_KEY"] == "fixture-inherited"
            assert options["api_key"] == "fixture-default"
        self.name = name or "legacy"
        self.models = SimpleNamespace(list=lambda: [
            SimpleNamespace(id="claude-" + self.name),
        ])
        self.messages = SimpleNamespace(stream=self.stream)

    @contextmanager
    def stream(self, **params):
        if self.name == "denied":
            assert Anthropic.count == 1
            raise AuthenticationError()
        yield SimpleNamespace(get_final_message=lambda: SimpleNamespace(
            content=[Block()], stop_reason="end_turn", usage=None,
        ))
"""


@unittest.skipIf(os.name == "nt", "The fake ant is a POSIX executable.")
class AccountEntryPoints(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.runtime = self.home / "extension"
        sdk = self.runtime / ".deps" / "anthropic"
        sdk.mkdir(parents=True)
        (sdk / "__init__.py").write_text(FAKE_SDK, encoding="utf-8")
        ant = self.home / "ant"
        ant.write_text(f"#!{sys.executable}\n{FAKE_ANT}", encoding="utf-8")
        ant.chmod(0o700)
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": str(self.home) + os.pathsep + os.environ.get("PATH", ""),
            "FLASH_EXTENSION_DIR": str(self.runtime),
            "FLASH_SETTING_API_KEY": "fixture-default",
            "FLASH_SETTING_SHOW_BALANCE": "1",
            "FLASH_SETTING_ADMIN_KEY": "fixture-admin",
            "FLASH_WEB_TOKEN": "fixture-flash-web",
            "ANTHROPIC_API_KEY": "fixture-inherited",
            "ANTHROPIC_AUTH_TOKEN": "fixture-inherited-token",
            "ANTHROPIC_CUSTOM_HEADERS": "authorization: fixture-inherited",
            "ANTHROPIC_CONFIG_DIR": str(self.home / "not-for-flash"),
            "ANTHROPIC_PROFILE": "other-tool",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def run_entry(self, script, name="", payload=None):
        return subprocess.run(
            [sys.executable, str(ROOT / script)],
            input=json.dumps(payload) if payload is not None else "",
            env={**self.env, "FLASH_SETTING_ACCOUNT": name},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def test_two_logins_and_legacy_switch(self):
        for name in ("Work", "Personal"):
            output = self.run_entry("login.py", name)
            self.assertIn(f"Signed in to {name.lower()!r}", output)
            self.assertNotIn("fixture-default", output)
        for name, model in (("work", "work"), ("personal", "personal"),
                            ("", "legacy"), ("WORK", "work")):
            result = json.loads(self.run_entry(
                "provider.py", name, {"action": "models"}))
            self.assertEqual(result["models"][0]["name"], model)
        self.assertFalse((self.home / "not-for-flash").exists())
        self.assertEqual(self.run_entry("balance.py", "work"), "")

    def test_same_reply_is_cached_separately(self):
        for name in ("work", "personal", ""):
            if name:
                self.run_entry("login.py", name)
            response = json.loads(self.run_entry(
                "provider.py", name, {
                    "action": "chat", "model": "sonnet-4-5",
                    "messages": [{"role": "user", "content": "hello"}],
                }))
            self.assertEqual(response["message"]["content"], "fixture reply")
        cache = self.runtime / ".replies"
        files = [list((cache / name).glob("*.json"))
                 for name in ("work", "personal", "")]
        self.assertEqual([len(matches) for matches in files], [1, 1, 1])
        self.assertEqual(len({matches[0].name for matches in files}), 1)

    def test_unknown_invalid_and_rejected_accounts_never_fall_back(self):
        payload = {
            "action": "chat", "model": "sonnet-4-5",
            "messages": [{"role": "user", "content": "hello"}],
        }
        missing = json.loads(self.run_entry("provider.py", "missing", payload))
        self.assertEqual(missing["status"], 401)
        self.assertIn("missing", missing["error"])
        invalid = json.loads(self.run_entry("provider.py", "../escape", payload))
        self.assertIn("starting with a letter or digit", invalid["error"])
        self.run_entry("login.py", "denied")
        denied = json.loads(self.run_entry("provider.py", "denied", payload))
        self.assertEqual(denied["status"], 401)
        self.assertIn("denied", denied["error"])


if __name__ == "__main__":
    unittest.main()


class AccountPicker(unittest.TestCase):
    def test_lists_safe_saved_names_without_token_contents(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            base = home / ".flash" / "claude-accounts"
            for name in ("personal", "work", "unfinished", "bad name"):
                folder = base / name / "credentials"
                folder.mkdir(parents=True)
                if name != "unfinished":
                    (folder / "default.json").write_text("PRIVATE_TOKEN")
            env = {**os.environ, "HOME": root, "FLASH_SETTING_ACCOUNT": "Work"}
            got = subprocess.check_output([sys.executable, str(ROOT / "list_accounts.py")], env=env, text=True)
            self.assertEqual(json.loads(got), [
                {"value": "", "label": "Default account"},
                {"value": "personal", "label": "personal"},
                {"value": "Work", "label": "work"},
            ])
            self.assertNotIn("PRIVATE_TOKEN", got)
