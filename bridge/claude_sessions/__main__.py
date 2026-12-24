"""Claude Sessions' bridge. See the README.

  run              start it, and keep it in this window
  pair             copy the pairing code, to paste on the phone. Add --new to replace the code
  hooks            show the lines that connect Claude Code, without changing anything
  install          connect Claude Code, and start the bridge whenever you log in
  uninstall        undo both
  status           what the watch would see
  sign-in          sign Claude Code in, for new sessions and for summaries on your plan
  summaries        who writes the summaries, and try it. To choose:
      summaries plan                 Haiku, on your Claude plan (this is the default)
      summaries api                  Haiku, through the Claude API
      summaries ollama URL MODEL     a model of your own
      summaries other URL MODEL      another provider with an OpenAI-style address, ending in /v1
      summaries off                  Claude's own recap, or how its message starts
"""

import json
import os
import plistlib
import secrets
import shutil
import socket
import subprocess
import sys
import time

from .hook import home
from .hub import Hub
from .secure import Channel
from .server import serve_hooks, serve_phone
from .programs import claude_program, clean_environment, signed_in
from .service import Service
from .sessions import Sessions, claude_home
from .starts import Starts
from . import summaries as summing
from .usage import Usage

PORT = 8795
LABEL = "local.claude-sessions"
HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
HOURS_12 = 12 * 3600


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


def run():
    c = config()
    sessions = Sessions()
    hub = Hub(sessions)
    service = Service(hub, sessions, Usage(), summing.Summaries(Choice(), home(), hub.news), Starts())
    channel = Channel(c["key"])
    sock = os.path.join(home(), "hook.sock")
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(sock)
        sys.exit("It's already running.")
    except OSError:
        pass
    serve_hooks(hub, sock)
    listening = set()
    while True:
        # Looked for again, as Tailscale may come up later.
        new = [a for a in addresses(c) if a not in listening]
        serve_phone(service, channel, new, c.get("port", PORT))
        listening.update(new)
        time.sleep(15)


def save(c):
    path = os.path.join(home(), "config.json")
    with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(c, f)
    os.replace(path + ".new", path)


def pair():
    """The code is a password, so it's never printed: what a command prints can end up in a chat or a log."""
    c = config()
    address = tailscale_address()
    if not address:
        sys.exit("Turn Tailscale on first: the phone reaches this computer through it.")
    if "--new" in sys.argv:
        c = {**c, "key": secrets.token_hex(32)}
        save(c)
        if "CLAUDE_SESSIONS_HOME" not in os.environ:
            subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        print("Made a new code. The old one no longer works.")
    code = f"{address}:{c.get('port', PORT)}#{c['key']}"
    if subprocess.run(["pbcopy"], input=code.encode()).returncode:
        sys.exit("It couldn't be copied. Try again in a terminal window on this Mac.")
    print("The pairing code is copied. Paste it in Claude Sessions' settings, in the Pebble app on the iPhone.\n"
          "With Handoff on, what you copy here can be pasted there. Treat it as a password.")


def hook_command():
    # The system's own Python, so it works whatever happens to this folder's.
    return {"type": "command", "command": "/usr/bin/python3", "args": [os.path.join(HERE, "hook.py")]}


def hooks():
    return {"PermissionRequest": [{"hooks": [{**hook_command(), "timeout": HOURS_12}]}],
            "Stop": [{"hooks": [{**hook_command(), "asyncRewake": True, "timeout": HOURS_12}]}]}


def ours(group):
    return any(os.path.join(HERE, "hook.py") in (h.get("args") or []) for h in group.get("hooks", []))


def change_settings(add):
    path = os.path.join(claude_home(), "settings.json")
    try:
        with open(path) as f:
            settings = json.load(f)
        shutil.copy2(path, path + ".before-claude-sessions")
    except FileNotFoundError:
        settings = {}
    kept = settings.get("hooks") or {}
    for event in hooks():
        left = [g for g in kept.get(event, []) if not ours(g)] + (hooks()[event] if add else [])
        if left:
            kept[event] = left
        else:
            kept.pop(event, None)
    settings["hooks"] = kept
    if not kept:
        del settings["hooks"]
    temporary = path + ".new"
    with open(temporary, "w") as f:
        json.dump(settings, f, indent=2)
        f.write("\n")
    os.replace(temporary, path)


def install():
    config()
    log = os.path.join(home(), "bridge.log")
    os.makedirs(os.path.dirname(AGENT), exist_ok=True)
    with open(AGENT, "wb") as f:
        plistlib.dump({"Label": LABEL, "ProgramArguments": [sys.executable, "-m", "claude_sessions", "run"], "WorkingDirectory": os.path.dirname(HERE),
                       "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log, "ProcessType": "Background"}, f)
    target = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{target}/{LABEL}"], capture_output=True)
    time.sleep(1)
    subprocess.run(["launchctl", "bootstrap", target, AGENT], check=True)
    change_settings(True)
    print("The bridge is running, and starts when you log in. Claude Code's hooks are in its settings.json;\n"
          "the file as it was is beside it, ending in .before-claude-sessions.\n\nNext: pair the phone, with the pair command.")


def uninstall():
    change_settings(False)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    if os.path.exists(AGENT):
        os.unlink(AGENT)
    print("Claude Code is disconnected and the bridge is stopped. The key is still in", home())


def status():
    service = Service(Hub(), Sessions(), Usage())
    for r in service.state()["sessions"]:
        print(f"{r['state']:8} {r['title']}\n         {r['line']}")
    print(json.dumps(service.usage.now()))


def sign_in():
    program = claude_program()
    if not program:
        sys.exit("Claude Code isn't on this computer.")
    if signed_in():
        return print("Claude Code is already signed in.")
    print("Your browser opens for you to sign in to Claude.")
    if subprocess.run([program, "auth", "login"], env=clean_environment()).returncode:
        sys.exit("It isn't signed in yet.")


def save_key(name):
    """Asked for by macOS's own tool, and kept in your Keychain. It never passes through here."""
    print("Paste the key. It isn't shown, and goes in your Keychain. Leave it empty if there's none.")
    subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-a", "claude-sessions", "-s", "Claude Sessions: " + name, "-w"])


def choose_summaries():
    given = sys.argv[2:]
    if given:
        kind = given[0]
        if kind not in (*summing.KINDS, "off") or len(given) != (3 if kind in ("ollama", "other") else 1):
            sys.exit(__doc__)
        chosen = {"by": kind}
        if kind in ("ollama", "other"):
            try:
                chosen.update(url=summing.check_url(given[1]), model=given[2])
            except summing.Failed as e:
                sys.exit(str(e) + ".")
        if kind == "plan" and not signed_in():
            sign_in()
        if kind == "other" or kind == "api" and input("Use an API key? Otherwise it uses `ant auth login`'s sign-in. [y/N] ").lower().startswith("y"):
            save_key(kind)
        save({**config(), "summaries": chosen})
    c = config().get("summaries") or {}
    kind = c.get("by", "plan")
    if kind == "off":
        return print("Summaries are off.")
    print("Written by", summing.KINDS[kind] + (f": {c['model']} at {c['url']}" if "url" in c else "") + ". Trying it…")
    text = summing.finished_text("Fix the login page", [], "The login page works again. The cookie had expired. I ran 12 tests and all passed, but I haven't tried it on a phone. Shall I commit it?", "")
    began = time.time()
    try:
        made = summing.write(c, home(), summing.WRITE % summing.FINISHED, text)
    except summing.Failed as e:
        sys.exit(str(e) + ".")
    print(f"It works, in {time.time() - began:.1f} seconds:\n  {made['line']}\n  {made['summary']}")


COMMANDS = {"run": run, "pair": pair, "hooks": lambda: print(json.dumps({"hooks": hooks()}, indent=2)), "install": install, "uninstall": uninstall, "status": status, "sign-in": sign_in, "summaries": choose_summaries}

if __name__ == "__main__":
    command = COMMANDS.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if not command:
        sys.exit(__doc__)
    try:
        command()
    except KeyboardInterrupt:
        pass
