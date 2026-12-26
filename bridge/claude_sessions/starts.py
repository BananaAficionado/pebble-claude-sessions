"""Starts new sessions on this computer, as `claude --bg` does, so they carry on without a window.

They use Claude Code's own sign-in, settings and permission rules. Only folders you've already trusted in Claude Code are
offered, and nothing here can trust one or skip Claude Code's checks. How much one asks is chosen for each: see modes.py.

A chat is Claude without the code: it can search the web, and can't touch files, run commands or read your settings. No app
may add to the Claude app's own chats, so it's a background session too, with Remote Control to put it on the phone.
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
from .hook import home
from .modes import MODES
from .programs import clean_environment, claude_program
from .sessions import claude_home
from .setup import guard, hooks

MODELS = ["fable", "opus", "sonnet", "haiku"]  # Claude Code's own names for the newest of each.
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
DAYS = 30
FOLDERS = 8
KEPT = 100  # As many as it remembers the kind of.
CHAT = ("You are Claude, chatting with someone who is using a smartwatch. They usually speak their messages, so expect words that were misheard. "
        "The screen is tiny: answer in a few short, plain sentences, and go into detail only when asked. Don't use tables, headings or code blocks. "
        "You can search the web when it helps. You can't see their files, computer or other chats.")
CHAT_ARGS = ["--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--system-prompt", CHAT, "--tools", "WebSearch", "--allowedTools", "WebSearch"]
SIDE = ("This is a side chat, opened on the user's Pebble watch while the session above goes on without you. Answer what they ask about it, and don't carry on with its work. "
        "You can look at files and search the web, and can't change anything. Nothing said here reaches that session. "
        "The screen is tiny: answer in a few short, plain sentences, without tables, headings or code blocks.")
# A resumed conversation would otherwise keep the instructions it began with.
SIDE_ARGS = ["--strict-mcp-config", "--disable-slash-commands", "--system-prompt-snapshot", "off", "--append-system-prompt", SIDE, "--tools", "Read,Grep,Glob,WebSearch", "--allowedTools", "WebSearch",
             "--permission-mode", "manual", "--permission-prompt-tool", "stdio"]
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


def named(text):
    """A session's name, from what it's told first."""
    name = " ".join(text.split())
    return (name if len(name) <= 40 else name[:40].rsplit(" ", 1)[0] + "…").lstrip("-") or "From the watch"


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
    def __init__(self, incognito=None):
        self.incognito = incognito
        self._chats = os.path.join(home(), "chats.json")
        self._lock = threading.Lock()
        self._files = {}  # path: (changed, what it used)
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
            return {"kinds": ["code", "chat"], "modes": MODES, "private": bool(self.incognito), "models": MODELS, "efforts": EFFORTS, "folders": self._folders(history),
                    "usual": {"model": most(models) or "opus", "effort": efforts},
                    "computer": {"model": family(settings.get("model")), "effort": settings.get("effortLevel") if settings.get("effortLevel") in EFFORTS else ""}}

    def is_chat(self, job):
        return bool(job) and job in read_json(self._chats).get("jobs", [])

    def is_guarded(self, job):
        """Whether it can be made to ask more: see modes.py."""
        return bool(job) and job in read_json(self._chats).get("guarded", [])

    def _remember(self, job, kind):
        os.makedirs(home(), mode=0o700, exist_ok=True)
        kept = read_json(self._chats)
        with open(self._chats + ".new", "w") as f:
            json.dump({**kept, kind: [*kept.get(kind, []), job][-KEPT:]}, f)
        os.replace(self._chats + ".new", self._chats)

    def start(self, model, effort, folder, text, nonce, mode="auto", chat=False, private=False):
        """`mode` is one of MODES, or "own" to leave it to Claude Code's settings."""
        text = str(text).strip()
        if model not in MODELS or mode not in (*MODES, "own") or effort not in EFFORTS or not text or len(text) > 2000 or private and not self.incognito:
            raise Refused("That session couldn't be started.")
        with self._lock:
            if nonce in self._done:
                return self._done[nonce]
            trusted = [f["path"] for f in self._folders(self._history())]
            if chat and private:
                folder = os.path.join(home(), "chats")
                os.makedirs(folder, mode=0o700, exist_ok=True)
            elif chat:
                if not trusted:
                    raise Refused("Open Claude Code in a folder on your computer once first.")
                folder = trusted[0]  # It has to be somewhere, though a chat can't see what's in it.
            elif folder not in trusted:
                raise Refused("Claude Code doesn't trust that folder. Open it there once first.")
            program = claude_program()
            if not program:
                raise Refused("Claude Code isn't on your computer.")
            name = named(text)
            args = ["--model", model, "--effort", effort]
            chosen = [] if mode == "own" else ["--permission-mode", mode]
            if private:
                self.incognito.start(program, [*args, *(CHAT_ARGS if chat else [*chosen, "--permission-prompt-tool", "stdio"])], folder, name, text, chat)
            else:
                # Its settings are left out of a chat, but not the hooks, which bring it replies.
                extra = [*CHAT_ARGS, "--settings", json.dumps({"hooks": hooks()}), "--remote-control"] if chat else [*chosen, "--settings", json.dumps({"hooks": guard()})]
                said = self._run([program, "--bg", *args, "--name", name, *extra, "--", text], folder)
                job = re.search(r"backgrounded\W+(\w+)", said)
                if job:
                    self._remember(job[1], "jobs" if chat else "guarded")
            return self._finish(nonce, "started")

    def _finish(self, nonce, out):
        self._done[nonce] = out
        while len(self._done) > 200:
            self._done.popitem(last=False)
        return out

    def side(self, s, path, text, nonce):
        """Asks a copy of a session, which goes when it's ended. The session itself never hears of it. Returns the copy's ID."""
        text = str(text).strip()
        if not text or len(text) > 2000 or not self.incognito or s["private"]:
            raise Refused("A side chat can't be opened here.")
        with self._lock:
            if nonce in self._done:
                return self._done[nonce]
            program = claude_program()
            if not program:
                raise Refused("Claude Code isn't on your computer.")
            model, effort, _ = last_used(path) if path else ("", "", "")
            if not model:
                raise Refused("Claude hasn't said anything in it yet.")
            args = ["--resume", path, "--fork-session", "--model", model, *(["--effort", effort] if effort else [])]
            args += CHAT_ARGS if self.is_chat(s["job"]) else SIDE_ARGS
            return self._finish(nonce, self.incognito.start(program, args, s["cwd"], named(text), text, False, s["title"]))

    @staticmethod
    def _run(command, folder):
        # A file, not a pipe: the service this starts would hold a pipe open long after it's done.
        with tempfile.TemporaryFile("w+") as said:
            try:
                code = subprocess.run(command, cwd=folder, env=clean_environment(), stdin=subprocess.DEVNULL, stdout=said, stderr=said, timeout=45).returncode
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
        return words
