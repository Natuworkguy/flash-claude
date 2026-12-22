"""Exercise the actual Flash provider and connect commands via a fixture CLI."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE = r'''
import json, os, sys
from pathlib import Path

assert "ANTHROPIC_API_KEY" not in os.environ
assert "CLAUDE_CODE_USE_BEDROCK" not in os.environ
assert "FLASH_SETTING_API_KEY" not in os.environ
assert "FLASH_WEB_TOKEN" not in os.environ
root = Path(os.environ["CLAUDE_CONFIG_DIR"])
args = sys.argv[1:]
if args == ["auth", "login"]:
    (root / "fixture-login").touch()
    raise SystemExit(0)
if args == ["auth", "status"]:
    kind = (root / "fixture-kind").read_text() if (root / "fixture-kind").is_file() else "claude.ai"
    print(json.dumps({"loggedIn": (root / "fixture-login").exists(),
        "authMethod": kind, "apiProvider": "firstParty",
        "configDirectory": str(root),
        "subscriptionType": None if (root / "fixture-unpaid").exists() else "pro",
        "apiKeySource": "/login managed key" if (root / "fixture-key").exists() else "none"}))
    raise SystemExit(0)
assert args[0] == "-p"
assert args[args.index("--tools") + 1] == ""
assert args[args.index("--disallowedTools") + 1] == "mcp__*"
assert "--safe-mode" in args and "--no-session-persistence" in args
assert "--strict-mcp-config" in args
assert "bypassPermissions" not in args
prompt = json.load(sys.stdin)
(root / "fixture-request").write_text(json.dumps(prompt))
out = {"type": "result", "subtype": "success", "result": "Hi",
       "is_error": False, "usage": {"input_tokens": 30, "output_tokens": 6}}
if "--json-schema" in args:
    payload = {"text": "", "calls": [
        {"name": "get_time", "arguments_json": "{}"}
    ]}
    if (root / "fixture-response").is_file():
        payload = json.loads((root / "fixture-response").read_text())
    out["structured_output"] = payload
print(json.dumps(out))
'''


@unittest.skipIf(os.name == "nt", "fixture uses a POSIX executable")
class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        bin_dir = self.home / ".local" / "bin"
        bin_dir.mkdir(parents=True)
        cli = bin_dir / "claude"
        cli.write_text(f"#!{sys.executable}\n" + FAKE, encoding="utf-8")
        cli.chmod(0o700)
        self.env = {**os.environ, "HOME": str(self.home), "PATH": "",
                    "FLASH_SETTING_PLAN_ACCOUNT": "Personal",
                    "FLASH_SETTING_ACCOUNT": "unrelated-console",
                    "ANTHROPIC_API_KEY": "not-a-real-key",
                    "FLASH_SETTING_API_KEY": "not-a-real-key",
                    "CLAUDE_CODE_USE_BEDROCK": "1",
                    "FLASH_WEB_TOKEN": "not-a-real-token"}
        self.profile = (self.home / ".flash" / "claude-plan-accounts"
                        / "named" / "personal")

    def run_provider(self, *args, ask=None, **env):
        return subprocess.run(
            [sys.executable, str(ROOT / "plan.py"), *args],
            input=json.dumps(ask) if ask is not None else "",
            text=True, capture_output=True, check=True,
            env={**self.env, **env}, timeout=10,
        ).stdout

    def chat(self, **kw):
        return json.loads(self.run_provider(ask={
            "action": "chat", "model": "sonnet",
            "messages": [{"role": "user", "content": "say hi"}], **kw,
        }))

    def test_login_and_names_are_isolated(self):
        self.assertIn("Claude Plan connected", self.run_provider("login"))
        self.assertTrue((self.profile / ".flash-plan-linked").is_file())
        self.assertIn({"value": "Personal", "label": "personal"},
                      json.loads(self.run_provider("list")))
        self.assertIn("Connect Claude Plan", json.loads(self.run_provider(
            ask={"action": "chat", "model": "sonnet"},
            FLASH_SETTING_PLAN_ACCOUNT="other",
        ))["error"])

    def test_chat_without_tools_uses_subscription(self):
        self.run_provider("login")
        reply = self.chat()
        self.assertEqual(reply["message"]["content"], "Hi")
        self.assertEqual(reply["prompt_eval_count"], 30)

    def test_only_proposes_flash_tools(self):
        self.run_provider("login")
        tools = [{"function": {"name": "get_time", "parameters": {}}}]
        reply = self.chat(tools=tools)
        self.assertEqual(reply["message"]["tool_calls"], [
            {"function": {"name": "get_time", "arguments": {}}},
        ])
        request = json.loads((self.profile / "fixture-request").read_text())
        self.assertEqual(request["flash_tools"][0]["name"], "get_time")
        for call in ({"name": "Bash", "arguments_json": "{}"},
                     {"name": "get_time", "arguments_json": "[]"}):
            (self.profile / "fixture-response").write_text(
                json.dumps({"text": "", "calls": [call]})
            )
            self.assertIn("error", self.chat(tools=tools))

    def test_console_auth_never_attempts_a_request(self):
        self.run_provider("login")
        path = self.profile / "fixture-kind"
        path.write_text("api_key")
        self.assertIn("No API request", self.chat()["error"])
        path.unlink()
        for marker in ("fixture-unpaid", "fixture-key"):
            path = self.profile / marker
            path.touch()
            self.assertIn("No API request", self.chat()["error"])
            path.unlink()
        self.assertFalse((self.profile / "fixture-request").exists())

    def test_do_not_silently_drop_user_images(self):
        self.run_provider("login")
        self.assertIn("text only", self.chat(messages=[{
            "role": "user", "content": "what is this", "images": ["image"],
        }])["error"])
