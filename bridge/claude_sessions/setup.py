"""The key and choices in config.json, and connecting to Claude Code and to macOS."""

import json
import os
import plistlib
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time

from .hook import home
from .sessions import claude_home

PORT = 8795
LABEL = "local.claude-sessions"
HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
HOURS_12 = 12 * 3600
FROZEN = getattr(sys, "frozen", False)  # Inside the Mac app, where there's no Python to run hook.py with.


class Trouble(Exception):
    """What went wrong, in words to show."""


def config():
    """The key and the port, made the first time. Only this user can read them."""
    folder = home()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, "config.json")
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        made = {"key": secrets.token_hex(32), "port": PORT}
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(made, f)
        return made


def save(**changes):
    c = {**config(), **changes}
    path = os.path.join(home(), "config.json")
    with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(c, f)
    os.replace(path + ".new", path)
    return c


class Choice:
    """Who writes the summaries, from config.json. Looked at again when it changes, so nothing needs restarting."""
    _changed, _kept = 0, {}

    def __call__(self):
        try:
            changed = os.stat(os.path.join(home(), "config.json")).st_mtime_ns
            if changed != self._changed:
                self._kept, self._changed = config().get("summaries") or {}, changed
        except (OSError, ValueError):
            pass
        return self._kept


def tailscale_address():
    """This computer's Tailscale address, or "". Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("100.100.100.100", 9))
            address = s.getsockname()[0]
        except OSError:
            return ""
    first, second = (int(x) for x in address.split(".")[:2])
    return address if first == 100 and 64 <= second < 128 else ""


def addresses(c):
    """Tailscale and this computer only. The home network is never opened unless config.json lists an address."""
    return c.get("addresses") or [a for a in (tailscale_address(), "127.0.0.1") if a]


def copy_code(c):
    """The code is a password, so it only ever goes to the clipboard: what's printed can end up in a chat or a log."""
    address = (c.get("addresses") or [tailscale_address()])[0]
    if not address:
        raise Trouble("Turn Tailscale on first: the phone reaches this computer through it.")
    code = f"{address}:{c.get('port', PORT)}#{c['key']}"
    if subprocess.run(["pbcopy"], input=code.encode()).returncode:
        raise Trouble("The code couldn't be copied. Try again.")


# Claude Code's hooks

def script():
    return os.path.join(home(), "hook.sh")


def write_script():
    """The app may be moved or thrown away, and Claude Code must carry on as if nothing had happened."""
    program = shlex.quote(sys.executable)
    with open(script(), "w") as f:
        f.write(f"#!/bin/sh\n# Claude Sessions for Pebble. Does nothing if the app is gone.\n[ -x {program} ] || exit 0\nexec {program} hook\n")
    os.chmod(script(), 0o700)


def hook_command():
    if FROZEN:
        return {"type": "command", "command": "/bin/sh", "args": [script()]}
    # The system's own Python, so it works whatever happens to this folder's.
    return {"type": "command", "command": "/usr/bin/python3", "args": [os.path.join(HERE, "hook.py")]}


def hooks():
    return {"PermissionRequest": [{"hooks": [{**hook_command(), "timeout": HOURS_12}]}],
            "Stop": [{"hooks": [{**hook_command(), "asyncRewake": True, "timeout": HOURS_12}]}]}


def guard():
    """For a session started from the watch: what it runs before each tool. Nearly always there's nothing to do, so the shell
    finds that out, which takes a few thousandths of a second."""
    program = hook_command()
    words = [program["command"], *program["args"]]
    check = f'[ -n "$(ls {shlex.quote(os.path.join(home(), "asks"))} 2>/dev/null)" ] && [ -e {shlex.quote(words[-1])} ] || exit 0; exec {shlex.join(words)}'
    return {"PreToolUse": [{"hooks": [{"type": "command", "command": "/bin/sh", "args": ["-c", check], "timeout": 20}]}]}


def ours(group):
    """Either kind, wherever it was installed from, so there are never two."""
    return any(str(a).endswith(("/claude_sessions/hook.py", "/claude-sessions/hook.sh")) or a == script() for h in group.get("hooks", []) for a in h.get("args") or [])


def read_settings():
    path = os.path.join(claude_home(), "settings.json")
    try:
        with open(path) as f:
            settings = json.load(f)
    except FileNotFoundError:
        return path, None
    except ValueError:
        settings = None
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks") or {}, dict):
        raise Trouble("Claude Code's settings.json has a mistake in it, so it was left alone. Fix it, then try again.")
    return path, settings


def connected():
    """Whether Claude Code would run exactly this copy's hooks."""
    try:
        kept = (read_settings()[1] or {}).get("hooks") or {}
    except (Trouble, OSError):
        return False
    return all([g for g in kept.get(event, []) if ours(g)] == wanted for event, wanted in hooks().items())


def change_settings(add):
    path, settings = read_settings()
    if settings is None:
        if not add:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        settings = {}
    kept = settings.get("hooks") or {}
    if os.path.exists(path) and not any(ours(g) for groups in kept.values() for g in groups):
        shutil.copy2(path, path + ".before-claude-sessions")  # As it was without this, so never replaced by one with it.
    for event in hooks():
        left = [g for g in kept.get(event, []) if not ours(g)] + (hooks()[event] if add else [])
        if left:
            kept[event] = left
        else:
            kept.pop(event, None)
    settings["hooks"] = kept
    if not kept:
        del settings["hooks"]
    # Settings kept elsewhere and linked to stay that way.
    path = os.path.realpath(path)
    with open(path + ".new", "w") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")
    shutil.copymode(path, path + ".new") if os.path.exists(path) else None
    os.replace(path + ".new", path)


# Starting at login from a terminal install. The app starts itself instead.

def is_real():
    """False in tests, which have a folder of their own and must leave this Mac's service alone."""
    return "CLAUDE_SESSIONS_HOME" not in os.environ


def has_agent():
    return is_real() and os.path.exists(AGENT)


def add_agent():
    log = os.path.join(home(), "bridge.log")
    os.makedirs(os.path.dirname(AGENT), exist_ok=True)
    with open(AGENT, "wb") as f:
        plistlib.dump({"Label": LABEL, "ProgramArguments": [sys.executable, "-m", "claude_sessions", "run"], "WorkingDirectory": os.path.dirname(HERE),
                       "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log, "ProcessType": "Background"}, f)
    target = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{target}/{LABEL}"], capture_output=True)
    time.sleep(1)
    subprocess.run(["launchctl", "bootstrap", target, AGENT], check=True)


def restart_agent():
    if has_agent():
        subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)


def remove_agent():
    if has_agent():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        os.unlink(AGENT)


def already_running():
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(os.path.join(home(), "hook.sock"))
        return True
    except OSError:
        return False


def save_key(name, key):
    """Into your Keychain. Told to macOS's own tool through a pipe, as other programs can see what's on a command line."""
    if not re.fullmatch(r"[!#-\[\]-~]{8,400}", key):
        raise Trouble("That doesn't look like a key.")
    said = f'add-generic-password -U -a claude-sessions -s "Claude Sessions: {name}" -w "{key}"\n'
    if subprocess.run(["/usr/bin/security", "-i"], input=said.encode(), capture_output=True).returncode:
        raise Trouble("The key couldn't be saved in your Keychain.")
