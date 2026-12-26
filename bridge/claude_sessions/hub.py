"""Matches what Claude Code is waiting for with what the watch answers.

Each hook (hook.py) is a connection that stays open until there's an answer. Claude Code doesn't stop a hook when
somebody answers on the computer instead, so that is noticed from the session's own status.
"""

import json
import secrets
import select
import socket
import threading
import time
from collections import OrderedDict

from .modes import Modes
from .sessions import plain

DETAIL = 1500  # As much of a request as the watch is sent.
LONGEST = 2000
SENT = 200
SETTLES = 5  # Seconds for a session to say that it's waiting.
TAKES = 4  # Seconds for it to act on a decision.


class Refused(Exception):
    """Something the watch asked for can't be done. The words are shown on it."""


def explain(tool, given):
    """What a tool wants to do: (heading, all of the details). Nothing may be left out here without saying so."""
    if tool == "Bash":
        about = given.get("description")
        return "Run a command", str(given.get("command", "")) + (f"\n\nClaude says: {about}" if about else "")
    if tool in ("Edit", "Write", "NotebookEdit"):
        path = str(given.get("file_path") or given.get("notebook_path") or "")
        if tool == "Edit":
            return "Edit a file", f"{path}\n\nReplace:\n{given.get('old_string', '')}\n\nWith:\n{given.get('new_string', '')}"
        return ("Write a file" if tool == "Write" else "Edit a notebook"), f"{path}\n\n{given.get('content') or given.get('new_source') or ''}"
    if tool == "ExitPlanMode":
        return "Start on this plan", plain(str(given.get("plan") or "The plan is on your computer."))
    if tool == "WebFetch":
        return "Open a web page", str(given.get("url", ""))
    parts = tool.split("__")
    name = f"{parts[-1]} ({parts[1]})" if tool.startswith("mcp__") and len(parts) > 2 else tool
    return "Use " + name.replace("_", " "), "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v)}" for k, v in given.items())


class Pending:
    def __init__(self, payload):
        self.id = secrets.token_hex(6)
        self.session = str(payload.get("session_id") or "")
        self.tool = str(payload.get("tool_name") or "")
        self.given = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        self.cwd = str(payload.get("cwd") or "")
        self.helper = bool(payload.get("agent_id"))
        self.at = time.time()
        self.output = None
        self.mode = ""  # What to change the session to as well.
        self.answers = {}
        self.waited = False  # The session has been seen waiting since this was asked.

    @property
    def questions(self):
        qs = self.given.get("questions") if self.tool == "AskUserQuestion" else None
        return [q for q in qs if isinstance(q, dict) and q.get("question")] if isinstance(qs, list) else []

    def describe(self):
        out = {"id": self.id, "session": self.session, "at": self.at, "helper": self.helper}
        left = [q for q in self.questions if q["question"] not in self.answers]
        if left:
            q = left[0]
            out.update(kind="question", title=str(q["question"]), number=len(self.answers) + 1, total=len(self.questions), many=bool(q.get("multiSelect")),
                       options=[{"label": str(o.get("label", "")), "about": str(o.get("description") or "")} for o in q.get("options") or [] if isinstance(o, dict)][:8])
        else:
            title, detail = explain(self.tool, self.given)
            out.update(kind="permission", title=title, detail=detail[:DETAIL], hidden=max(0, len(detail) - DETAIL))
        return out


class Waiter:
    def __init__(self):
        self.reply = None
        self.retired = False


def gone(conn):
    """Whether the other end has hung up."""
    try:
        return bool(select.select([conn], [], [], 0)[0]) and not conn.recv(1, socket.MSG_PEEK)
    except OSError:
        return True


class Hub:
    def __init__(self, sessions=None):
        self.sessions = sessions
        self.changed = threading.Condition()
        self.pending = OrderedDict()
        self.waiters = {}
        self.queued = {}
        self.windows = {}
        self.finals = {}
        self.modes = Modes()
        self._sent = OrderedDict()
        self._decided = OrderedDict()

    # From Claude Code.

    def news(self):
        """Something the watch may be waiting for has changed."""
        with self.changed:
            self.changed.notify_all()

    def forget(self, sid):
        """A session that isn't to be kept has ended."""
        with self.changed:
            for kept in (self.finals, self.queued, self.windows):
                kept.pop(sid, None)
            self.changed.notify_all()

    def handle(self, conn):
        """One hook, from its event to its answer."""
        heard = b""
        conn.settimeout(10)
        while not heard.endswith(b"\n"):
            more = conn.recv(65536)
            if not more or len(heard) > 20_000_000:
                return
            heard += more
        payload = json.loads(heard)
        sid = str(payload.get("session_id") or "")
        size = (payload.get("context_window") or {}).get("context_window_size")
        if size:
            self.windows[sid] = size
        self.modes.heard(sid, payload.get("permission_mode"), bool(payload.get("agent_id")))
        if payload.get("hook_event_name") == "PermissionRequest":
            self._permission(conn, payload)
        elif payload.get("hook_event_name") == "Stop":
            self._stop(conn, sid, payload)
        else:
            self._answer(conn, {})

    @staticmethod
    def _answer(conn, answer):
        """True once the hook says it has it."""
        try:
            conn.settimeout(5)
            conn.sendall(json.dumps(answer).encode() + b"\n")
            return conn.recv(8).startswith(b"ok")
        except OSError:
            return False

    def _settled(self, p):
        """Whether it was answered on the computer."""
        if not self.sessions:
            return False
        status = self.sessions.status(p.session)
        if status == "waiting":
            p.waited = True
            # It may be waiting for something else, if several things were asked at once.
            return self.sessions.finished(p.session, p.tool, p.given, p.at)
        return bool(status) and (p.waited or time.time() - p.at > SETTLES)

    def _permission(self, conn, payload):
        p = Pending(payload)
        with self.changed:
            self.pending[p.id] = p
            self.changed.notify_all()
        try:
            while p.output is None and not gone(conn) and not self._settled(p):
                with self.changed:
                    if p.output is None:
                        self.changed.wait(0.5)
            with self.changed:
                self.pending.pop(p.id, None)
            # With nothing to say, the hook ends and changes nothing.
            took = self._answer(conn, {"output": {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": p.output}}} if p.output else {})
            if took and p.mode:
                # A guess until its next event, which says for sure.
                self.modes.heard(p.session, p.mode)
        finally:
            with self.changed:
                self.pending.pop(p.id, None)
                self.changed.notify_all()

    def _stop(self, conn, sid, payload):
        w = Waiter()
        with self.changed:
            old = self.waiters.get(sid)
            if old:
                old.retired = True
            self.waiters[sid] = w
            # The transcript can be a moment behind this.
            self.finals[sid] = (time.time(), str(payload.get("last_assistant_message") or ""))
            if self.queued.get(sid):
                w.reply = "\n".join(self.queued.pop(sid))
            self.changed.notify_all()
        while w.reply is None and not w.retired and not gone(conn):
            with self.changed:
                if w.reply is None and not w.retired:
                    self.changed.wait(1)
        took = self._answer(conn, {"reply": w.reply} if w.reply else {}) if not gone(conn) else False
        with self.changed:
            if self.waiters.get(sid) is w:
                del self.waiters[sid]
            if w.reply and not took:
                # The session went away just then. Kept for when it next finishes a turn.
                self.queued.setdefault(sid, []).insert(0, w.reply)
            self.changed.notify_all()

    # From the watch.

    def once(self, nonce, act):
        """Bluetooth or the network may deliver a request twice, and it must only count once."""
        with self.changed:
            if nonce in self._sent:
                return self._sent[nonce]
            out = act()
            self._sent[nonce] = out
            while len(self._sent) > SENT:
                self._sent.popitem(last=False)
            self.changed.notify_all()
            return out

    def reply(self, sid, text, busy, nonce):
        text = str(text).strip()[:LONGEST]
        if not text:
            raise Refused("There was nothing to send.")

        def act():
            w = self.waiters.get(sid)
            if w and w.reply is None and not w.retired:
                w.reply = text
                return "sent"
            if busy:
                self.queued.setdefault(sid, []).append(text)
                return "queued"
            raise Refused("This session can't be woken yet. Send it one message on your computer first.")
        return self.once(nonce, act)

    def _find(self, rid):
        p = self.pending.get(rid)
        if not p or p.output is not None or self._settled(p):
            raise Refused("Already answered, or no longer needed.")
        return p

    def decide(self, rid, allow, nonce, mode=""):
        """With `mode`, a yes also changes how much the session asks from then on."""
        def act():
            p = self._find(rid)
            if p.questions and allow:
                raise Refused("That one needs an answer, not a yes.")
            if allow is True:
                # Exactly what was asked for and shown, this once. Nothing is added to the permission rules.
                p.output = {"behavior": "allow", "updatedInput": p.given}
                p.mode = "" if p.helper or p.tool == "ExitPlanMode" else mode or self.modes.wanted(p.session)
                if p.mode:
                    p.output["updatedPermissions"] = [{"type": "setMode", "mode": p.mode, "destination": "session"}]
            elif allow is False:
                p.output = {"behavior": "deny", "message": "The user said no, from their Pebble watch."}
            else:
                raise Refused("That wasn't a yes or a no.")
            self._decided[nonce] = p, self.sessions and self.sessions.since(p.session)
            while len(self._decided) > SENT:
                self._decided.popitem(last=False)
            return "done"
        out = self.once(nonce, act)
        if nonce in self._decided and not self._taken(*self._decided[nonce]):
            raise Refused("Claude Code wants this one answered on your computer.")
        if allow is True and self.sessions and nonce in self._decided:
            p = self._decided[nonce][0]
            if self.sessions.refused(p.session, p.tool, p.given):
                raise Refused("Claude Code's safety check refused it. It can't be allowed from the watch.")
        return out

    def _taken(self, p, since):
        """Whether Claude Code went by the decision. Its own safety checks, of odd file names for one, can keep it waiting
        for someone at the computer whatever a hook says."""
        end = time.time() + TAKES
        while self.sessions and self.sessions.status(p.session) == "waiting" and self.sessions.since(p.session) == since:
            with self.changed:
                if any(o.session == p.session and o is not p for o in self.pending.values()):
                    return True  # It's waiting for the next one.
            if self.sessions.finished(p.session, p.tool, p.given, p.at):
                return True
            if time.time() > end:
                return False
            time.sleep(0.1)
        return True

    def answer(self, rid, number, text, nonce):
        def act():
            p = self._find(rid)
            left = [q for q in p.questions if q["question"] not in p.answers]
            if not left or number != len(p.answers) + 1:
                raise Refused("That question has already been answered.")
            if not str(text).strip():
                raise Refused("There was nothing to send.")
            p.answers[left[0]["question"]] = str(text).strip()[:LONGEST]
            if len(left) == 1:
                p.output = {"behavior": "allow", "updatedInput": {**p.given, "answers": p.answers}}
                return "done"
            return "more"
        return self.once(nonce, act)

    def can_wake(self, sid):
        w = self.waiters.get(sid)
        return bool(w and w.reply is None and not w.retired)
