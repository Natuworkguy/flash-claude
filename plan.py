"""Claude subscription provider via Anthropic's unmodified Claude Code."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from accounts import ACCOUNT_ID

MODELS = ("sonnet", "opus", "haiku")
PLANS = {"pro", "max", "ultra", "team", "enterprise"}
ENV_KEYS = {
    "PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP",
    "SystemRoot", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
    "APPDATA", "LOCALAPPDATA", "USERPROFILE", "LANG", "LC_ALL",
    "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
    "http_proxy", "https_proxy", "no_proxy", "HTTP_PROXY", "HTTPS_PROXY",
    "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
}
CALL_SCHEMA = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "calls": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"},
                               "arguments_json": {"type": "string"}},
                "required": ["name", "arguments_json"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["text", "calls"],
    "additionalProperties": False,
}
SYSTEM = (
    "Answer as the assistant in the supplied Flash conversation. Use its "
    "messages in order; system messages give Flash's instructions. "
    "Do not operate this computer. If a Flash tool is needed, propose it "
    "using calls with its exact listed name and arguments_json as a JSON "
    "object encoded as a string. Only Flash can run a proposed call and "
    "supply the result. Never claim that a proposed call ran. Use an empty "
    "calls list for a reply that needs no action, including refusals. "
    "If no tool list is supplied, reply with plain text."
)
INSTALL_DOC = "https://code.claude.com/docs/en/setup"
LOGIN_HELP = "Open Extensions → Claude → Settings → Connect Claude Plan first."


class PlanError(Exception):
    pass


def binary() -> str:
    local = Path.home() / ".local" / "bin"
    found = shutil.which("claude") or shutil.which(
        "claude", path=os.pathsep.join(map(str, (
            local, "/opt/homebrew/bin", "/usr/local/bin",
        ))),
    )
    if not found:
        raise PlanError("Click Install Claude Code in Claude settings first.")
    return found


def profile_name() -> str:
    value = os.environ.get("FLASH_SETTING_PLAN_ACCOUNT", "").strip().lower()
    if value and not ACCOUNT_ID.fullmatch(value):
        raise PlanError("Plan account must use 1–32 letters, numbers, "
                        "hyphens or underscores, starting with a letter "
                        "or number.")
    return value


def plan_root() -> Path:
    return Path.home() / ".flash" / "claude-plan-accounts"


def session_env() -> dict[str, str]:
    root = plan_root()
    # 'primary' cannot collide with any named profile inside 'named'.
    name = profile_name()
    directory = root / "named" / name if name else root / "primary"
    parts = directory.relative_to(root).parts
    for i in range(len(parts) + 1):
        part = root.joinpath(*parts[:i])
        if part.is_symlink():
            raise PlanError("The Claude Plan account folder is a symlink.")
        part.mkdir(mode=0o700, parents=True, exist_ok=True)
    # No Console keys, third-party providers, Flash credentials, or
    # Claude Code settings from the caller's environment.
    return {**{k: v for k, v in os.environ.items() if k in ENV_KEYS},
            "CLAUDE_CONFIG_DIR": str(directory)}


def status(exe: str, env: dict[str, str], cwd: str) -> bool:
    run = subprocess.run(
        [exe, "auth", "status"], capture_output=True, text=True,
        encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        cwd=cwd, env=env, timeout=20, check=False,
    )
    if run.returncode:
        return False
    try:
        data = json.loads(run.stdout)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    return bool(
        data.get("loggedIn") is True
        and data.get("authMethod") == "claude.ai"
        and data.get("apiProvider", "firstParty") == "firstParty"
        and str(data.get("subscriptionType", "")).lower() in PLANS
        and data.get("apiKeySource") in (None, "", "none")
        and isinstance(data.get("configDirectory"), str)
        and Path(data["configDirectory"]).resolve()
        == Path(env["CLAUDE_CONFIG_DIR"]).resolve()
    )


def login() -> int:
    exe, env = binary(), session_env()
    with tempfile.TemporaryDirectory(prefix="flash-claude-login-") as cwd:
        print("Sign in with your Claude subscription in your browser. "
              "Flash will verify the plan when you return.", flush=True)
        result = subprocess.run(
            [exe, "auth", "login"], cwd=cwd, env=env,
            stdin=subprocess.DEVNULL, timeout=475, check=False,
        )
        if result.returncode or not status(exe, env, cwd):
            raise PlanError("Could not verify a Claude subscription. "
                            "Choose your paid Claude account, not Console, "
                            "and try Connect Claude Plan again.")
    directory = Path(env["CLAUDE_CONFIG_DIR"])
    (directory / ".flash-plan-linked").touch(mode=0o600, exist_ok=True)
    print("Claude Plan connected. Choose a Claude Plan model to start.",
          flush=True)
    return 0


def listed_accounts() -> list:
    root = plan_root() / "named"
    choices = [{"value": "", "label": "Default plan account"}]
    if root.is_dir() and not root.is_symlink():
        saved = os.environ.get("FLASH_SETTING_PLAN_ACCOUNT", "").strip()
        for p in sorted(root.iterdir()):
            if (ACCOUNT_ID.fullmatch(p.name) and p.is_dir()
                    and not p.is_symlink()
                    and (p / ".flash-plan-linked").is_file()):
                value = saved if saved.lower() == p.name else p.name
                choices.append({"value": value, "label": p.name})
            if len(choices) >= 128:
                break
    return choices


def tool_definitions(ask: dict) -> list[dict]:
    found = []
    for tool in ask.get("tools") or []:
        fn = tool.get("function", tool) if isinstance(tool, dict) else None
        if isinstance(fn, dict) and isinstance(fn.get("name"), str):
            found.append({k: fn[k] for k in ("name", "description", "parameters")
                          if k in fn})
    return found


def answer(data: dict, names: set[str]) -> dict:
    if data.get("type") != "result" or data.get("is_error") \
            or data.get("subtype") != "success":
        raise PlanError("Claude Plan did not complete this request. "
                        "Check your Claude usage or reconnect in settings. "
                        "No API retry was made.")
    structured = data.get("structured_output")
    calls = []
    if names and isinstance(structured, dict):
        text = structured.get("text")
        proposed = structured.get("calls")
        if not isinstance(text, str) or not isinstance(proposed, list) \
                or len(proposed) > 8:
            raise PlanError("Claude Plan returned an invalid tool response.")
        for call in proposed:
            if not isinstance(call, dict) or not isinstance(call.get("name"), str) \
                    or call["name"] not in names:
                raise PlanError("Claude Plan requested an unlisted Flash tool.")
            raw = call.get("arguments_json")
            if not isinstance(raw, str) or len(raw) > 100_000:
                raise PlanError("Claude Plan returned invalid tool arguments.")
            try:
                arguments = json.loads(raw)
            except ValueError:
                arguments = None
            if not isinstance(arguments, dict):
                raise PlanError("Claude Plan returned invalid tool arguments.")
            calls.append({"function": {"name": call["name"],
                                       "arguments": arguments}})
    else:
        text = data.get("result")
        if not isinstance(text, str) or not text.strip():
            raise PlanError("Claude Plan returned no usable reply.")
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else {}

    def count(*keys: str) -> int:
        return sum(value for key in keys if
                   type(value := usage.get(key)) is int and value >= 0)

    return {"message": {"role": "assistant", "content": text,
                        **({"tool_calls": calls} if calls else {})},
            "prompt_eval_count": count("input_tokens", "cache_read_input_tokens",
                                       "cache_creation_input_tokens"),
            "eval_count": count("output_tokens"),
            "done": True, "done_reason": "stop"}


def chat(ask: dict) -> dict:
    model = str(ask.get("model", "")).removeprefix("@claude-plan/")
    if model not in MODELS:
        raise PlanError("Select Sonnet, Opus, or Haiku from Claude Plan.")
    exe, env = binary(), session_env()
    tools = tool_definitions(ask)
    messages = ask.get("messages") or []
    if any(m.get("images") for m in messages):
        raise PlanError("Claude Plan currently accepts text only. Use the "
                        "Claude API provider for images.")
    history = [{k: m[k] for k in ("role", "content", "tool_calls", "tool_name")
                if k in m} for m in messages]
    prompt = json.dumps({"messages": history, "flash_tools": tools},
                        ensure_ascii=False)
    cmd = [
        exe, "-p", "--model", model, "--output-format", "json",
        "--no-session-persistence", "--safe-mode", "--setting-sources", "",
        "--tools", "", "--disallowedTools", "mcp__*",
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--system-prompt", SYSTEM,
    ]
    if tools:
        cmd += ["--json-schema", json.dumps(CALL_SCHEMA)]
    with tempfile.TemporaryDirectory(prefix="flash-claude-plan-") as cwd:
        if not status(exe, env, cwd):
            raise PlanError(LOGIN_HELP + " No API request was made.")
        result = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True,
            encoding="utf-8", errors="replace", cwd=cwd, env=env,
            timeout=550, check=False,
        )
    if result.returncode:
        raise PlanError("Claude Plan couldn’t finish. Check your Claude "
                        "usage and sign-in, and update Claude Code if needed. "
                        "No API retry was made.")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise PlanError("Claude Code returned an unreadable reply.")
    return answer(data, {tool["name"] for tool in tools})


def install() -> int:
    try:
        binary()
    except PlanError:
        pass
    else:
        print("Claude Code is already installed. Click Connect Claude Plan.",
              flush=True)
        return 0
    if sys.platform not in ("darwin", "linux"):
        raise PlanError("Install Claude Code from " + INSTALL_DOC
                        + ", then click Connect Claude Plan.")
    curl, bash = shutil.which("curl"), shutil.which("bash")
    if not curl or not bash:
        raise PlanError("Install Claude Code from " + INSTALL_DOC + " first.")
    print("Downloading Claude Code’s official installer from Anthropic.",
          flush=True)
    env = {k: v for k, v in os.environ.items() if k in ENV_KEYS}
    with tempfile.TemporaryDirectory(prefix="flash-claude-install-") as cwd:
        script = str(Path(cwd) / "install.sh")
        fetched = subprocess.run(
            [curl, "-q", "--fail", "--silent", "--show-error", "--location",
             "--proto", "=https", "--proto-redir", "=https", "--max-time",
             "60", "--output", script, "--", "https://claude.ai/install.sh"],
            cwd=cwd, env=env, timeout=70, check=False,
        )
        if fetched.returncode:
            raise PlanError("Couldn’t download Claude Code. Try Install "
                            "Claude Code again when your connection is back.")
        ran = subprocess.run([bash, script, "stable"], cwd=cwd, env=env,
                             stdin=subprocess.DEVNULL, timeout=400, check=False)
        if ran.returncode:
            raise PlanError("Claude Code’s installer did not finish.")
    binary()
    print("Claude Code is installed. Click Connect Claude Plan.", flush=True)
    return 0


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "provider"
    try:
        if action == "login":
            return login()
        if action == "install":
            return install()
        if action == "list":
            print(json.dumps(listed_accounts()))
            return 0
        ask = json.load(sys.stdin)
        if ask.get("action") == "models":
            data = {"models": [{"name": name, "label": f"Claude Plan {name.title()}",
                                "capabilities": ["tools"]}
                               for name in MODELS]}
        elif ask.get("action") == "chat":
            data = chat(ask)
        else:
            raise PlanError("Unknown Claude Plan request.")
        print(json.dumps(data, ensure_ascii=False), flush=True)
        return 0
    except (OSError, ValueError, subprocess.TimeoutExpired, PlanError) as exc:
        message = (str(exc) if isinstance(exc, PlanError) else
                   "Claude Code could not finish. Try again in Claude settings.")
        if action == "provider":
            print(json.dumps({"error": message}), flush=True)
            return 0
        print(message, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
