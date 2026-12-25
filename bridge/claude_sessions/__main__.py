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
import subprocess
import sys
import time

from . import setup
from . import summaries as summing
from .hook import home
from .hub import Hub
from .incognito import Incognito
from .programs import claude_program, clean_environment, signed_in
from .secure import Channel
from .server import serve_hooks, serve_phone
from .service import Service
from .sessions import Sessions
from .setup import Trouble
from .starts import Starts
from .usage import Usage


class Bridge:
    """Everything that runs: what reads the sessions, and the doors to it."""

    def __init__(self):
        self.config = setup.config()
        sessions = Sessions()
        self.hub = Hub(sessions)
        self.service = Service(self.hub, sessions, Usage(), summing.Summaries(setup.Choice(), home(), self.hub.news), Starts(Incognito(sessions, self.hub)))
        self.channel = Channel(self.config["key"])
        self._listening = set()

    def open(self):
        serve_hooks(self.hub, os.path.join(home(), "hook.sock"))
        self.look()

    def look(self):
        """Opens to addresses that weren't there before, as Tailscale may come up later."""
        new = [a for a in setup.addresses(self.config) if a not in self._listening]
        serve_phone(self.service, self.channel, new, self.config.get("port", setup.PORT))
        self._listening.update(new)


def run():
    if setup.already_running():
        sys.exit("It's already running.")
    bridge = Bridge()
    bridge.open()
    while True:
        time.sleep(15)
        bridge.look()


def pair():
    c = setup.config()
    if "--new" in sys.argv:
        c = setup.save(key=setup.secrets.token_hex(32), paired=False)
        setup.restart_agent()
        print("Made a new code. The old one no longer works.")
    setup.copy_code(c)
    print("The pairing code is copied. Paste it in Claude Sessions' settings, in the Pebble app on the iPhone.\n"
          "With Handoff on, what you copy here can be pasted there. Treat it as a password.")


def install():
    setup.config()
    setup.change_settings(True)
    setup.add_agent()
    print("The bridge is running, and starts when you log in. Claude Code's hooks are in its settings.json;\n"
          "the file as it was is beside it, ending in .before-claude-sessions.\n\nNext: pair the phone, with the pair command.")


def uninstall():
    setup.change_settings(False)
    setup.remove_agent()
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


def ask_key(name):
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
            ask_key(kind)
        setup.save(summaries=chosen)
    c = setup.config().get("summaries") or {}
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


def app():
    from .app import main
    main()


COMMANDS = {"run": run, "app": app, "pair": pair, "hooks": lambda: print(json.dumps({"hooks": setup.hooks()}, indent=2)), "install": install, "uninstall": uninstall,
            "status": status, "sign-in": sign_in, "summaries": choose_summaries}


def main():
    command = COMMANDS.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if not command:
        sys.exit(__doc__)
    try:
        command()
    except Trouble as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
