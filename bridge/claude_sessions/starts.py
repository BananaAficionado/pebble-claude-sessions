"""Starts new sessions on this computer, as `claude --bg` does, so they carry on without a window.

They use Claude Code's own sign-in, settings and permission rules. Only folders you've already trusted in Claude Code are
offered, and nothing here can trust one or loosen what a session may do.
"""

import collections
import glob
import json
import os
import re
import subprocess
import tempfile
import threading
import time

from .hub import Refused
from .programs import clean_environment, claude_program
from .sessions import claude_home

MODELS = ["opus", "sonnet", "haiku", "fable"]  # Claude Code's own names for the newest of each.
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
DAYS = 30
FOLDERS = 8
END = 300_000  # Bytes from the end of a transcript to find what it last used.


def family(model):
    return next((m for m in MODELS if re.search(rf"\b{m}\b", str(model or ""))), "")


def last_used(path):
    """(model, effort, folder) from the end of a transcript."""
    with open(path, "rb") as f:
        f.seek(max(0, os.fstat(f.fileno()).st_size - END))
        lines = f.read().splitlines()
    for line in reversed(lines):
        if b'"assistant"' not in line:
            continue
        try:
            e = json.loads(line)
            if e.get("type") == "assistant" and not e.get("isSidechain") and family(e["message"].get("model")):
                return family(e["message"]["model"]), e.get("effort") if e.get("effort") in EFFORTS else "", e.get("cwd") or ""
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return "", "", ""


def most(counts):
    return max(counts, key=counts.get) if counts else ""


def user_config():
    """Claude Code's own file of which folders are trusted."""
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    return os.path.join(folder, ".claude.json") if folder else os.path.expanduser("~/.claude.json")


def read_json(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class Starts:
    def __init__(self):
        self._lock = threading.Lock()
        self._files = {}  # path: (changed, what it used)
        self._path = None
        self._done = collections.OrderedDict()  # A request may be delivered twice, and must start one session.

    def _history(self):
        """What the last month's sessions used, newest first."""
        found = []
        for path in glob.glob(os.path.join(claude_home(), "projects", "*", "*.jsonl")):
            try:
                changed = os.stat(path).st_mtime
                if time.time() - changed > DAYS * 86400:
                    continue
                if self._files.get(path, (0,))[0] != changed:
                    self._files[path] = (changed, last_used(path))
            except OSError:
                continue
            found.append(self._files[path])
        return [used for _, used in sorted(found, reverse=True)]

    def _folders(self, history):
        trusted = [k for k, v in (read_json(user_config()).get("projects") or {}).items() if isinstance(v, dict) and v.get("hasTrustDialogAccepted")]
        # The desktop app makes a folder for each session without one. Those aren't places to go back to.
        trusted = [t for t in trusted if os.path.isdir(t) and "/scratch-workspaces/" not in t and "/.claude/worktrees/" not in t]
        recent = {}
        for i, (_, _, cwd) in enumerate(history):
            recent.setdefault(cwd, i)
        trusted.sort(key=lambda t: (recent.get(t, len(recent) + 1000), t))
        return [{"path": t, "name": os.path.basename(t.rstrip("/")) if t.rstrip("/") != os.path.expanduser("~") else "Home"} for t in trusted[:FOLDERS]]

    def options(self):
        with self._lock:
            history = self._history()
            models = collections.Counter(m for m, _, _ in history if m)
            efforts = {name: most(collections.Counter(e for m, e, _ in history if m == name and e)) or "medium" for name in MODELS}
            settings = read_json(os.path.join(claude_home(), "settings.json"))
            return {"models": MODELS, "efforts": EFFORTS, "folders": self._folders(history),
                    "usual": {"model": most(models) or "opus", "effort": efforts},
                    "computer": {"model": family(settings.get("model")), "effort": settings.get("effortLevel") if settings.get("effortLevel") in EFFORTS else ""}}

    def _search_path(self):
        """The PATH your terminal has, so a session finds the same programs."""
        if self._path is None:
            try:
                r = subprocess.run([os.environ.get("SHELL") or "/bin/zsh", "-lc", 'printf "%s" "$PATH"'], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
                self._path = r.stdout.strip().splitlines()[-1]
            except (OSError, subprocess.TimeoutExpired, IndexError):
                self._path = os.environ.get("PATH", "/usr/bin:/bin")
        return self._path

    def start(self, model, effort, folder, text, nonce, own_mode=False):
        """It asks before doing things, on the watch too, unless `own_mode` leaves that to Claude Code's settings."""
        text = str(text).strip()
        if model not in MODELS or effort not in EFFORTS or not text or len(text) > 2000:
            raise Refused("That session couldn't be started.")
        with self._lock:
            if nonce in self._done:
                return self._done[nonce]
            if folder not in [f["path"] for f in self._folders(self._history())]:
                raise Refused("Claude Code doesn't trust that folder. Open it there once first.")
            program = claude_program()
            if not program:
                raise Refused("Claude Code isn't on your computer.")
            name = " ".join(text.split())
            name = name if len(name) <= 40 else name[:40].rsplit(" ", 1)[0] + "…"
            # A file, not a pipe: the service this starts would hold a pipe open long after it's done.
            with tempfile.TemporaryFile("w+") as said:
                try:
                    code = subprocess.run([program, "--bg", "--model", model, "--effort", effort, "--name", name.lstrip("-") or "From the watch",
                                           *([] if own_mode else ["--permission-mode", "manual"]), "--", text],
                                          cwd=folder, env={**clean_environment(), "PATH": self._search_path()}, stdin=subprocess.DEVNULL, stdout=said, stderr=said, timeout=45).returncode
                except (OSError, subprocess.TimeoutExpired):
                    raise Refused("Claude Code took too long. Check on your computer whether it started.") from None
                said.seek(0)
                words = said.read()
            if code:
                if "not trusted" in words:
                    raise Refused("Claude Code doesn't trust that folder. Open it there once first.")
                if re.search(r"log ?in|sign", words, re.I):
                    raise Refused("Claude Code isn't signed in on your computer.")
                raise Refused("Claude Code couldn't start it.")
            self._done[nonce] = "started"
            while len(self._done) > 200:
                self._done.popitem(last=False)
            return "started"
