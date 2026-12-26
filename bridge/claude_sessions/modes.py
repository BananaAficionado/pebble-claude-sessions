"""How much a session does before it asks, and changing that while it runs. The names are Claude Code's permission modes.

Claude Code offers no way to set another program's mode, except in the answer to a permission request. So:

  looser    waits for the next request, and goes with the yes to it
  stricter  can't wait, as a session that's left to itself may never ask. Sessions started from the watch run hook.py before
            each tool, which makes them ask while there's a file for them here. The yes to that changes the mode for good

A session kept in memory (incognito.py) is told directly. The desktop app ignores a change from a hook, so its own sessions
can only be changed there.
"""

import os
import time

from .hook import home

FREEDOM = {"manual": 0, "acceptEdits": 1, "auto": 2}  # Those the watch may choose. Skipping every check isn't one.
MODES = ["auto", "acceptEdits", "manual"]


def named(mode):
    return "manual" if mode == "default" else str(mode or "")


class Modes:
    def __init__(self):
        self._heard = {}   # {session: (when, mode)}, from its hooks
        self._looser = {}  # {session: mode} for its next yes

    @staticmethod
    def _path(sid):
        return os.path.join(home(), "asks", sid) if sid and os.path.basename(sid) == sid and not sid.startswith(".") else ""

    def _stricter(self, sid, now):
        try:
            with open(self._path(sid)) as f:
                wanted, was = f.read().split()
            return wanted if was == now else ""  # Otherwise it has changed since, here or on the computer.
        except (OSError, ValueError):
            return ""

    def heard(self, sid, mode, helper=False):
        if mode and not helper:
            self._heard[sid] = time.time(), named(mode)
            if self._looser.get(sid) == named(mode):
                del self._looser[sid]

    def now(self, sid, turn):
        """The mode it's in, as last heard from its hooks or its transcript, and "" if that isn't known."""
        return max(self._heard.get(sid, (0, "")), (turn.mode_at, turn.mode))[1]

    def shown(self, sid, turn):
        """(what it does now, what it will do after the next yes or "")."""
        now, looser = self.now(sid, turn), self._looser.get(sid, "")
        return self._stricter(sid, now) or now, looser if looser != now else ""

    def choices(self, s, guarded):
        """The modes this session can be put in from here."""
        now = named(getattr(s["live"], "mode", "")) if s["private"] else self.now(s["id"], s["turn"])
        if now not in FREEDOM or s["desktop"]:
            return []
        return [m for m in MODES if s["private"] or guarded or FREEDOM[m] >= FREEDOM[now]]

    def wanted(self, sid):
        """What to change with a yes to the request it has just made, or ""."""
        return self._stricter(sid, self._heard.get(sid, (0, ""))[1]) or self._looser.get(sid, "")

    def choose(self, sid, turn, mode):
        now = self.now(sid, turn)
        self.forget(sid)
        if FREEDOM[mode] > FREEDOM[now]:
            self._looser[sid] = mode
            return "next"
        if mode != now:
            path = self._path(sid)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path + ".new", "w") as f:
                f.write(f"{mode} {now}")
            os.replace(path + ".new", path)
        return "changed"

    def forget(self, sid):
        self._looser.pop(sid, None)
        try:
            os.remove(self._path(sid))
        except OSError:
            pass

    def tidy(self, open_now):
        """Sessions that have closed. One that's only paused comes back with the same name, so its file waits a week."""
        folder = os.path.join(home(), "asks")
        for sid in os.listdir(folder) if os.path.isdir(folder) else []:
            try:
                if sid not in open_now and time.time() - os.stat(os.path.join(folder, sid)).st_mtime > 7 * 86400:
                    os.remove(os.path.join(folder, sid))
            except OSError:
                pass
