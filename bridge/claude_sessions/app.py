"""The bridge as the Mac app runs it: the same bridge, set up from a window.

The app asks for things with a line of JSON on this program's input, and gets a line back:
    {"id": 1, "do": "state"}  ->  {"id": 1, "ok": {...}}  or  {"id": 1, "error": "in words to show"}
Nobody else can, as it isn't a port. When the app goes away the input ends, and so does this.
"""

import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import setup
from . import summaries as summing
from .__main__ import Bridge
from .programs import claude_program, clean_environment, signed_in
from .setup import Trouble

HERE_NOW = 40        # The phone asks again at least this often while the watch app is open.
FORGET = (4, 300)    # Seconds to believe that Claude Code is signed out, and that it's signed in.
RELEASES = "https://api.github.com/repos/BananaAficionado/pebble-claude-sessions/releases/latest"
TAILSCALE = "/Applications/Tailscale.app"
SAMPLE = ("Fix the login page", "The login page works again. The cookie had expired. I ran 12 tests and all passed, but I haven't tried it on a phone. Shall I commit it?")


class SignIn:
    """Whether Claude Code can be used from here. Asking takes a moment, so it's done to one side."""

    def __init__(self):
        self.found, self.known, self.on = False, False, False
        self.waiting = None  # `claude auth login`, while the browser is open.
        self._at, self._busy = 0, False

    def look(self):
        if not self._busy and time.monotonic() - self._at > FORGET[self.on]:
            self._busy = True
            threading.Thread(target=self._look, daemon=True).start()
        return {"found": self.found, "known": self.known, "on": self.on, "waiting": bool(self.waiting and self.waiting.poll() is None)}

    def _look(self):
        try:
            self.found = bool(claude_program())
            self.on = self.found and signed_in()
            self.known = True
        finally:
            self._at, self._busy = time.monotonic(), False

    def start(self):
        program = claude_program()
        if not program:
            raise Trouble("Claude Code isn't on this Mac yet.")
        self.stop()
        self.waiting = subprocess.Popen([program, "auth", "login"], env=clean_environment(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def done(child):
            child.wait()
            self._at = 0
        threading.Thread(target=done, args=(self.waiting,), daemon=True).start()

    def stop(self):
        if self.waiting and self.waiting.poll() is None:
            self.waiting.terminate()


class App:
    def __init__(self):
        self.bridge = Bridge()
        self.sign_in = SignIn()
        self.on = False
        self._lock = threading.Lock()

    def begin(self):
        """Carries on if it was on, unless the version set up from a terminal is the one in charge."""
        if setup.config().get("app") and not setup.has_agent():
            self._open()

    def _open(self):
        if self.on:
            return
        for _ in range(20):  # The one before may take a moment to stop.
            if not setup.already_running():
                break
            time.sleep(0.25)
        else:
            raise Trouble("Another copy of Claude Sessions is running. Quit it, then try again.")
        setup.write_script()  # In case the app has moved.
        self.bridge.open()
        self.on = True

    def state(self, r):
        c = setup.config()
        heard = self.bridge.channel.heard
        if heard and not c.get("paired"):
            c = setup.save(paired=True)
        summaries = c.get("summaries") or {}
        return {"on": self.on, "connected": self.on and setup.connected(), "terminal": setup.has_agent(), "claude": self.sign_in.look(),
                "tailscale": "on" if setup.tailscale_address() else "off" if os.path.isdir(TAILSCALE) else "missing",
                "paired": bool(c.get("paired")), "phone": heard and int(time.time() - heard), "near": bool(heard) and time.time() - heard < HERE_NOW,
                "sessions": self.bridge.service.glance() if self.on else [],
                "summaries": {"by": summaries.get("by", "plan"), "url": summaries.get("url", ""), "model": summaries.get("model", ""),
                              "problem": self.bridge.service.summaries.about()["problem"]}}

    def turn_on(self, r):
        """Connects Claude Code, and takes over from a terminal install. The phone stays paired, as the code is the same."""
        with self._lock:
            setup.write_script()
            setup.change_settings(True)
            setup.remove_agent()
            setup.save(app=True)  # Before opening, so if the old one is slow to stop, the app still carries on next time.
            self._open()

    def turn_off(self, r):
        with self._lock:
            setup.change_settings(False)
            setup.remove_agent()
            setup.save(app=False)
        return {"again": True}  # Starting afresh is how the doors are shut.

    def pair(self, r):
        setup.copy_code(setup.config())

    def new_code(self, r):
        c = setup.save(key=secrets.token_hex(32), paired=False)
        self.bridge.channel.use(c["key"])
        setup.copy_code(c)

    def signin(self, r):
        self.sign_in.start()

    def summaries(self, r):
        """Chooses who writes them, once it's been seen to work. Nothing changes if it doesn't."""
        kind = r.get("by")
        if kind not in (*summing.KINDS, "off"):
            raise Trouble("Choose who writes the summaries.")
        chosen = {"by": kind}
        try:
            if kind in ("ollama", "other"):
                chosen.update(url=summing.check_url(str(r.get("url") or "")), model=str(r.get("model") or "").strip())
                if not chosen["model"]:
                    raise Trouble("Type the model's name.")
            if r.get("key") and kind in ("api", "other"):
                setup.save_key(kind, str(r["key"]).strip())
            made = summing.write(chosen, setup.home(), summing.WRITE % summing.FINISHED, summing.finished_text(SAMPLE[0], [], SAMPLE[1], "")) if kind != "off" else None
        except summing.Failed as e:
            raise Trouble(str(e) + ".") from None
        setup.save(summaries=chosen)
        return {"sample": made and made["line"]}

    def updates(self, r):
        """Looks for a newer version, only when asked to."""
        try:
            address = os.environ.get("CLAUDE_SESSIONS_RELEASES", RELEASES) if os.environ.get("CLAUDE_SESSIONS_HOME") else RELEASES
            with summing.reach(urllib.request.Request(address, headers={"User-Agent": "claude-sessions"}), timeout=15) as answer:
                newest = str(json.load(answer)["tag_name"]).lstrip("v")
            number = lambda text: [int(n) for n in re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text).groups()]
            return {"newer": newest if number(newest) > number(str(r.get("version"))) else ""}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise Trouble("Couldn't check. Try again later.") from None

    DOES = {"state": state, "updates": updates, "on": turn_on, "off": turn_off, "pair": pair, "new_code": new_code, "sign_in": signin, "summaries": summaries}


def main():
    app = App()
    out, lock = os.fdopen(os.dup(1), "w"), threading.Lock()
    os.dup2(2, 1)  # Anything printed goes to the log, not in between the answers.

    def tell(what):
        with lock:
            out.write(json.dumps(what) + "\n")
            out.flush()

    def answer(r):
        said = {"id": r.get("id")}
        try:
            said["ok"] = App.DOES[r["do"]](app, r) or {}
        except Trouble as e:
            said["error"] = str(e)
        except Exception as e:
            print("The app asked for something that went wrong:", r.get("do"), type(e).__name__, e, file=sys.stderr, flush=True)
            said["error"] = "Something went wrong. Try again."
        tell(said)
        if said.get("ok", {}).get("again"):
            os._exit(0)

    def watch():
        while True:
            time.sleep(15)
            if app.on:
                app.bridge.look()

    problem = ""
    try:
        app.begin()
    except (Trouble, OSError) as e:
        problem = str(e)
    tell({"ready": True, "error": problem})
    threading.Thread(target=watch, daemon=True).start()
    for line in sys.stdin:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        threading.Thread(target=answer, args=(r,), daemon=True).start()
    app.sign_in.stop()
    os._exit(0)
