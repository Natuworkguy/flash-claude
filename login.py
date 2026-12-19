"""Log in: install the ant program if it is not there, then sign in.

Run by the Log in button in this extension's settings (or
/extension press claude login in Flash's terminal). What it prints
shows under the button as it goes. Signing in with ant keeps the
sign-in where the models' requests find it, so no API key is needed.
"""

from __future__ import annotations

import io
import json
import os
import platform
import shutil
import subprocess  # nosec B404 -- the installers and ant itself
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from accounts import auth_dir, login_env, selected_account

RELEASES = ("https://api.github.com/repos/anthropics/anthropic-cli/"
            "releases/latest")
DOWNLOAD = ("https://github.com/anthropics/anthropic-cli/releases/download/"
            "v{version}/ant_{version}_{system}_{arch}.{kind}")
# Used when the latest cannot be asked for (too many asks an hour).
KNOWN_VERSION = "2.19.0"
TAP = "anthropics/tap/ant"
GO_PACKAGE = "github.com/anthropics/anthropic-cli/v2/cmd/ant@latest"
# Where ant goes when downloaded: the user's own, so no password is asked.
OWN_BIN = Path.home() / ".local" / "bin"


def say(text: str) -> None:
    print(text, flush=True)


def places() -> list[Path]:
    """Where installers put programs, off PATH when Flash runs as an app
    opened from the Finder."""

    home = Path.home()
    return [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), OWN_BIN,
            home / "go" / "bin", home / ".npm-global" / "bin"]


def tool(name: str) -> str | None:
    return shutil.which(name) or shutil.which(
        name, path=os.pathsep.join(str(p) for p in places()))


def run(argv: list[str], env: dict[str, str] | None = None) -> int:
    say("$ " + " ".join(argv))
    try:
        return subprocess.run(argv, check=False,  # nosec B603
                              stdin=subprocess.DEVNULL, env=env).returncode
    except OSError as exc:
        say(f"Could not run {argv[0]}: {exc}")
        return 1


def latest() -> str:
    try:
        with urllib.request.urlopen(  # nosec B310 -- a fixed https address
                RELEASES, timeout=30) as reply:
            return str(json.load(reply)["tag_name"]).lstrip("v")
    except (OSError, ValueError, KeyError):
        return KNOWN_VERSION


def download() -> str | None:
    """The latest release for this computer, into ~/.local/bin."""

    system = {"Darwin": "macos", "Linux": "linux",
              "Windows": "windows"}.get(platform.system())
    arch = {"x86_64": "amd64", "amd64": "amd64", "arm64": "arm64",
            "aarch64": "arm64"}.get(platform.machine().lower())
    if not system or not arch:
        return None
    kind = "tar.gz" if system == "linux" else "zip"
    name = "ant.exe" if system == "windows" else "ant"
    version = latest()
    url = DOWNLOAD.format(version=version, system=system, arch=arch,
                          kind=kind)
    say(f"Downloading ant {version}.")
    try:
        with urllib.request.urlopen(  # nosec B310 -- a fixed https address
                url, timeout=300) as reply:
            data = reply.read()
        if kind == "zip":
            with zipfile.ZipFile(io.BytesIO(data)) as pack:
                program = pack.read(name)
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as pack:
                source = pack.extractfile(pack.getmember(name))
                if source is None:
                    return None
                program = source.read()
    except (OSError, ValueError, KeyError, tarfile.TarError,
            zipfile.BadZipFile) as exc:
        say(f"Could not download it: {exc}")
        return None
    OWN_BIN.mkdir(parents=True, exist_ok=True)
    target = OWN_BIN / name
    target.write_bytes(program)
    target.chmod(0o755)
    return str(target)


def install() -> str | None:
    """Install ant: Homebrew on a Mac, else the release, else Go."""

    brew = tool("brew")
    if brew and platform.system() == "Darwin" \
            and run([brew, "install", TAP]) == 0 and tool("ant"):
        return tool("ant")
    if download() and tool("ant"):
        return tool("ant")
    go = tool("go")
    if go and run([go, "install", GO_PACKAGE]) == 0 and tool("ant"):
        return tool("ant")
    return None


def main() -> int:
    try:
        account = selected_account()
        if account:
            auth_dir(account).mkdir(mode=0o700, parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        say(str(exc))
        return 1
    ant = tool("ant")
    if ant:
        say(f"ant is installed at {ant}.")
    else:
        say("ant is not installed, so installing it first.")
        ant = install()
        if not ant:
            say("Could not install ant here. Install Homebrew (brew.sh) or "
                "Go, then press Log in again.")
            return 1
        say(f"Installed ant at {ant}.")
    say("Signing in. Your browser opens to sign in and pick a workspace; "
        "this waits until you finish there.")
    if account:
        say(f"Signing in to the Flash account {account!r}.")
    code = run([ant, "auth", "login"], login_env(account) if account else None)
    if code:
        say("Not signed in yet. Press Log in to try again.")
        return code
    if account:
        say(f"Signed in to {account!r}. Leave Account on this name to "
            "use it for your Claude requests.")
    else:
        run([ant, "auth", "status"])
        say("Signed in. The models show in Flash's model picker; an API key "
            "in the settings above still goes first if one is set.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
