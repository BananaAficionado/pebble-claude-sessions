"""Reads what Claude Code keeps on this computer about its sessions. Never writes any of it.

~/.claude/sessions has a file for each running session, and each has a transcript under ~/.claude/projects. Neither
format is documented, so everything here copes with parts being missing.
"""

import glob
import json
import os
import re
import threading
import time
from datetime import datetime

from .hook import home

TAILS = (3_000_000, 40_000_000)  # Transcripts grow to many megabytes. The latest turn is at the end, and is rarely long.
FROM_WATCH = "The user replied from their Pebble watch: "  # hook.py writes this.
PRESSES = {"commit": "Commit it", "create_pr": "Create the PR", "verify": "Verify it", "fix_ci": "Fix CI",
           "address_comments": "Address the comments", "resolve_conflicts": "Resolve the conflicts"}


def claude_home():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def when(stamp):
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0


def plain(text):
    """Markdown as the watch can show it."""
    text = re.sub(r"```[^\n]*\n?", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*\|?[\s:|-]{5,}\|?\s*$", "", text, flags=re.M)  # The line under a table's heading.
    text = re.sub(r"^\s*\|(.*)\|\s*$", lambda m: " · ".join(c.strip() for c in m[1].split("|")), text, flags=re.M)
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = re.sub(r"^(\s*)[*-]\s+", r"\1• ", text, flags=re.M)
    text = re.sub(r"\*\*|__|`", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def shorten(text, most):
    """The start of it, ending at a sentence if there's one to end at."""
    text = " ".join(plain(text).split())
    if len(text) <= most:
        return text
    cut = text[:most]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > most // 3 else cut.rsplit(" ", 1)[0] + "…"


def doing(name, given):
    """A tool being used, in a few words."""
    base = os.path.basename(str(given.get("file_path") or given.get("notebook_path") or ""))
    if name in ("Edit", "Write", "NotebookEdit"):
        return ("Writing " if name == "Write" else "Editing ") + (base or "a file")
    if name == "Read":
        return "Reading " + (base or "a file")
    if name == "Bash":
        return str(given.get("description") or "Running " + str(given.get("command", "a command")))
    if name in ("Grep", "Glob"):
        return "Searching for " + str(given.get("pattern", "something"))
    if name in ("WebSearch", "WebFetch"):
        return "Looking up " + str(given.get("query") or given.get("url") or "something")
    if name in ("Agent", "Task"):
        return "Subagent: " + str(given.get("description", "working"))
    return "Using " + name.split("__")[-1].replace("_", " ")


class Turn:
    """What has happened since somebody last typed something."""

    def __init__(self, prompt=""):
        self.prompt = prompt
        self.mode, self.mode_at = "", 0  # See modes.py.
        self.steps = []      # [what, state]
        self.activity = ""
        self.message = ""
        self.recap = ""
        self.ask = ""
        self.offers = []
        self.at = 0
        self.began = 0
        self.wrote = {}      # Tokens written: {request: count}
        self.used = {}       # Tools: {ID: [name, input, when it finished]}
        self.refused = []    # Those that Claude Code's own safety check stopped, whoever allowed them


def follow_plan(steps, given):
    """The Code tab's task list, which is sent whole once and then as changes."""
    if isinstance(given.get("items"), list):
        return [[str(i.get("content", "")), i.get("status", "pending")] for i in given["items"] if isinstance(i, dict)]
    steps = [list(s) for s in steps]
    for n in given.get("done") or []:
        if isinstance(n, (int, float)) and 1 <= n <= len(steps):
            steps[int(n) - 1][1] = "completed"
    begin = given.get("start")
    if given.get("advance"):
        for s in steps:
            if s[1] == "in_progress":
                s[1] = "completed"
        begin = begin or next((i + 1 for i, s in enumerate(steps) if s[1] == "pending"), None)
    if isinstance(begin, (int, float)) and 1 <= begin <= len(steps):
        steps[int(begin) - 1][1] = "in_progress"
    return steps


def typed(entry):
    """What somebody typed, or None if this entry is something else, such as a tool's result."""
    if entry.get("isSidechain") or entry.get("isCompactSummary"):
        return None
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return None
        content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    if not isinstance(content, str):
        return None
    if content.startswith("<") and FROM_WATCH in content:
        return content.split(FROM_WATCH, 1)[1].split("</system-reminder>")[0].strip()
    if entry.get("isMeta"):
        return None
    given = re.search(r"<command-args>(.*?)</command-args>", content, re.S)
    name = re.search(r"<command-name>(.*?)</command-name>", content, re.S)
    if name:
        return (name[1] + " " + (given[1] if given else "")).strip()
    content = re.sub(r"<(system-reminder|local-command-\w+|ide_\w+)[^>]*>.*?</\1>", "", content, flags=re.S).strip()
    return None if not content or content.startswith("<") else content


class Transcript:
    """Follows one as it's written."""

    def __init__(self):
        self.turn, self.title, self.tokens = Turn(), "", 0

    def read(self, line):
        try:
            e = json.loads(line)
        except ValueError:
            return
        if not isinstance(e, dict):
            return
        kind, turn = e.get("type"), self.turn
        if kind == "custom-title":
            self.title = e.get("customTitle") or self.title
        elif kind == "ai-title":
            self.title = self.title or e.get("aiTitle") or ""
        elif kind == "last-prompt" and not turn.prompt:
            turn.prompt = str(e.get("lastPrompt") or "")
        elif kind == "user":
            words, before = typed(e), turn
            if words is not None:
                turn = self.turn = Turn(words)
                turn.began = when(e.get("timestamp"))
                turn.mode, turn.mode_at = before.mode, before.mode_at
            if e.get("permissionMode") and not e.get("isSidechain"):
                turn.mode, turn.mode_at = "manual" if e["permissionMode"] == "default" else str(e["permissionMode"]), when(e.get("timestamp"))
            if not e.get("isSidechain"):
                turn.at = when(e.get("timestamp")) or turn.at
                content = (e.get("message") or {}).get("content")
                for c in content if isinstance(content, list) else []:
                    if isinstance(c, dict) and c.get("tool_use_id") in turn.used:
                        turn.used[c["tool_use_id"]][2] = turn.at
                for m in e.get("tool_result_meta") or []:
                    if m.get("id") in turn.used and (m.get("permission_decision") or {}).get("reason_type") == "safetyCheck":
                        turn.refused.append(turn.used[m["id"]][:2])
        elif kind == "assistant" and not e.get("isSidechain"):
            self._said(e)
        elif kind == "result":  # Only from an incognito session, at the end of a turn.
            turn.at = when(e.get("timestamp")) or turn.at
            turn.wrote = {"all": (e.get("usage") or {}).get("output_tokens") or 0}
            if e.get("is_error") and not turn.message:
                turn.message = str(e.get("result") or "Something went wrong.")

    def _said(self, e):
        turn, message = self.turn, e.get("message") or {}
        turn.at = when(e.get("timestamp")) or turn.at
        used = message.get("usage") or {}
        self.tokens = sum(used.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")) or self.tokens
        # One answer is written as several entries, each with the count so far.
        turn.wrote[e.get("requestId") or message.get("id")] = used.get("output_tokens") or 0
        for c in message.get("content") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "text" and c.get("text", "").strip():
                turn.message = c["text"]
            elif c.get("type") == "tool_use":
                name, given = c.get("name", ""), c.get("input") if isinstance(c.get("input"), dict) else {}
                turn.used[c.get("id")] = [name, given, 0]
                if name.endswith("__update_plan"):
                    turn.steps = follow_plan(turn.steps, given)
                elif name == "TodoWrite":
                    turn.steps = follow_plan([], {"items": given.get("todos")})
                elif name.endswith("__wrap_up"):
                    turn.recap, turn.ask = str(given.get("recap") or ""), str(given.get("ask") or "")
                    offers = [str(a.get("label") or PRESSES.get(a.get("action"), "")) for a in given.get("actions") or [] if isinstance(a, dict)]
                    turn.offers = [o for o in offers if o]
                    turn.steps = [[s, "completed"] for s, _ in turn.steps]
                else:
                    turn.activity = doing(name, given)
                    # Said before more work, so what follows it is news again.
                    turn.recap, turn.ask, turn.offers = "", "", []


def read_transcript(lines):
    """Returns (turn, title, tokens in the context)."""
    t = Transcript()
    for line in lines:
        t.read(line)
    return t.turn, t.title, t.tokens


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (PermissionError,):
        return True
    except (OSError, TypeError, ValueError):
        return False


class Sessions:
    def __init__(self):
        self._lock = threading.Lock()
        self._paths = {}
        self._read = {}
        self.live = {}  # Incognito ones, which have no transcript: {session: Live}

    def _path(self, sid):
        path = self._paths.get(sid)
        if not path or not os.path.exists(path):
            found = glob.glob(os.path.join(claude_home(), "projects", "*", glob.escape(sid) + ".jsonl"))
            path = self._paths[sid] = max(found, key=os.path.getmtime) if found else None
        return path

    def path(self, sid):
        """Its transcript, or None."""
        with self._lock:
            return self._path(sid)

    def transcript(self, sid):
        with self._lock:
            live = self.live.get(sid)
            if live:
                return live.read()
            path = self._path(sid)
            if not path:
                return Turn(), "", 0
            try:
                size = os.stat(path).st_size
                known = self._read.get(sid)
                if not known or known[0] != path or size < known[1]:
                    known = self._from_the_end(path, size)
                elif size > known[1]:
                    known = (path, self._more(path, known[1], known[2]), known[2])
            except OSError:
                return Turn(), "", 0
            self._read[sid] = known
            t = known[2]
            return t.turn, t.title, t.tokens

    def _from_the_end(self, path, size):
        for most in TAILS:
            t = Transcript()
            at = self._more(path, max(0, size - most), t, size > most)
            if t.turn.began or size <= most:
                break
        return path, at, t

    @staticmethod
    def _more(path, at, transcript, partway=False):
        """Reads the lines that are finished, and returns where they end."""
        with open(path, "rb") as f:
            f.seek(at)
            if partway:
                at += len(f.readline())
            for line in f:
                if not line.endswith(b"\n"):
                    break  # Still being written.
                at += len(line)
                transcript.read(line.decode("utf-8", "replace"))
        return at

    @staticmethod
    def _files():
        own = os.path.realpath(os.path.join(home(), "summaries"))  # Where summaries.py works.
        for path in glob.glob(os.path.join(claude_home(), "sessions", "*.json")):
            try:
                with open(path) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("sessionId") and alive(d.get("pid")) and os.path.realpath(d.get("cwd") or "/") != own:
                yield d

    def _status(self, d):
        """Claude Code is a moment late to say that it's busy. For an incognito session, what was sent to it is known here."""
        said, live = d.get("status") or "", self.live.get(d["sessionId"])
        return said if not live or said == "waiting" else "busy" if live.busy else "idle"

    def status(self, sid):
        """"busy", "idle", or "waiting" for an answer on the computer. "" if it isn't known."""
        return next((self._status(d) for d in self._files() if d["sessionId"] == sid), "")

    def since(self, sid):
        """When its status last changed."""
        return next((d.get("statusUpdatedAt") or 0 for d in self._files() if d["sessionId"] == sid), 0)

    def finished(self, sid, tool, given, since):
        """Whether that tool has been used, or refused, since then."""
        used = list(self.transcript(sid)[0].used.values())
        return any(name == tool and what == given and at > since for name, what, at in used)

    def refused(self, sid, tool, given):
        """Whether a safety check stopped it though it was allowed. In other sessions that check asks on the computer instead."""
        end = time.time() + 0.6
        while sid in self.live and time.time() < end:
            if [tool, given] in self.transcript(sid)[0].refused:
                return True
            time.sleep(0.05)
        return False

    def running(self):
        """The sessions running on this computer now, newest first."""
        out = []
        for d in self._files():
            turn, title, tokens = self.transcript(d["sessionId"])
            live = self.live.get(d["sessionId"])
            out.append({"id": d["sessionId"], "status": self._status(d), "cwd": d.get("cwd") or "", "turn": turn, "tokens": tokens,
                        "title": title or d.get("name") or os.path.basename(d.get("cwd") or "") or "Session",
                        "remote": bool(d.get("bridgeSessionId")), "private": bool(live), "chat": getattr(live, "chat", False),
                        "live": live, "desktop": str(d.get("entrypoint") or "").startswith("claude-desktop"), "job": str(d.get("jobId") or ""),
                        "began": turn.began or (d.get("statusUpdatedAt") or 0) / 1000,
                        "at": turn.at or (d.get("statusUpdatedAt") or d.get("startedAt") or 0) / 1000})
        # The same session can be left in two files for a moment after a restart.
        unique = {}
        for s in sorted(out, key=lambda s: s["at"]):
            unique[s["id"]] = s
        return sorted(unique.values(), key=lambda s: -s["at"])
