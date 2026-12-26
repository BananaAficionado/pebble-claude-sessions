"""Sessions that aren't kept. Claude Code runs as this program's child and is told to save nothing, and what's said is only in
memory here, for the watch to read. Ending one, an hour without a message, or stopping the bridge forgets it.

A side chat is one of these too: a copy of another session, which is only read, to ask about it without adding to it.
"""

import collections
import json
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime

from .hub import LONGEST, Refused
from .modes import named
from .programs import clean_environment
from .sessions import Transcript

MOST = 4  # Each is a running Claude Code.
IDLE = 3600
# No transcript, no prompt history, no notes to itself, and no copies of the files it changes.
KEEP_NOTHING = {"CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_FILE_CHECKPOINTING": "1"}


class Live:
    def __init__(self, title, process, chat, side=""):
        self.title, self.process, self.chat = title, process, chat
        self.side = side  # The name of the session it's a copy of.
        self.mode = ""
        self._asked = {}  # {request: [answered, the answer]}
        self.busy, self.at = True, time.monotonic()
        self.begun = threading.Event()  # It has said something, or ended.
        self._transcript, self._new = Transcript(), collections.deque()
        self._writing = threading.Lock()

    def heard(self, entry):
        """In the form a transcript has."""
        entry = {"timestamp": datetime.now(UTC).isoformat(), **entry, "isSidechain": bool(entry.get("parent_tool_use_id"))}
        self._new.append(json.dumps(entry))

    def read(self):
        """The same as Sessions.transcript, whose lock this needs."""
        while self._new:
            self._transcript.read(self._new.popleft())
        t = self._transcript
        return t.turn, self.title, t.tokens

    def write(self, body):
        try:
            with self._writing:
                self.process.stdin.write(json.dumps(body) + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            raise Refused("That session has closed.") from None

    def choose(self, mode):
        """Changes its permission mode at once."""
        request, waiting = uuid.uuid4().hex, [threading.Event(), None]
        self._asked[request] = waiting
        self.write({"type": "control_request", "request_id": request, "request": {"subtype": "set_permission_mode", "mode": mode}})
        done = waiting[0].wait(10)
        self._asked.pop(request, None)
        if not done or waiting[1].get("subtype") != "success":
            raise Refused("Claude Code wouldn't change it.")
        self.mode = mode
        return "changed"

    def told(self, response):
        waiting = self._asked.get(response.get("request_id"))
        if waiting:
            waiting[1] = response
            waiting[0].set()

    def say(self, text):
        self.busy, self.at = True, time.monotonic()
        self.write({"type": "user", "message": {"role": "user", "content": text}, "parent_tool_use_id": None, "session_id": ""})
        self.heard({"type": "user", "message": {"content": text}})


class Incognito:
    def __init__(self, sessions, hub):
        self.sessions, self.hub = sessions, hub
        self._lock = threading.Lock()
        self._sweeping = False

    def start(self, program, args, folder, title, text, chat, side=""):
        with self._lock:
            if len(self.sessions.live) >= MOST:
                raise Refused(f"{MOST} incognito sessions or side chats are open. End one first.")
            sid = str(uuid.uuid4())
            try:
                process = subprocess.Popen([program, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--no-session-persistence",
                                            "--session-id", sid, *args], cwd=folder, env={**clean_environment(), **KEEP_NOTHING}, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except OSError:
                raise Refused("Claude Code couldn't start it.") from None
            live = self.sessions.live[sid] = Live(title, process, chat, side)
            threading.Thread(target=self._follow, args=(sid, live), daemon=True).start()
            if not self._sweeping:
                self._sweeping = True
                threading.Thread(target=self._sweep, daemon=True).start()
        live.say(text)
        if not live.begun.wait(30) or process.poll() is not None:
            self.end(sid)
            raise Refused("Claude Code couldn't start it.")
        return sid

    def _follow(self, sid, live):
        for line in live.process.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            kind = e.get("type")
            if kind in ("user", "assistant", "result"):
                live.heard(e)
            elif kind == "control_response":
                live.told(e.get("response") or {})
            elif kind == "system" and e.get("permissionMode"):
                live.mode = named(e["permissionMode"])
            if kind == "result":
                live.busy, live.at = False, time.monotonic()
            live.begun.set()
            self.hub.news()
        live.process.wait()
        live.begun.set()
        self.sessions.live.pop(sid, None)
        self.hub.forget(sid)

    def _sweep(self):
        while True:
            time.sleep(30)
            for sid, live in list(self.sessions.live.items()):
                if not live.busy and time.monotonic() - live.at > IDLE:
                    self.end(sid)

    def reply(self, sid, text, nonce):
        text = str(text).strip()[:LONGEST]
        if not text:
            raise Refused("There was nothing to send.")

        def act():
            live = self.sessions.live.get(sid)
            if not live:
                raise Refused("That session has closed.")
            busy = live.busy
            live.say(text)
            return "queued" if busy else "sent"
        return self.hub.once(nonce, act)

    def end(self, sid):
        live = self.sessions.live.get(sid)
        if not live:
            return "ended"
        live.process.terminate()
        try:
            live.process.wait(5)
        except subprocess.TimeoutExpired:
            live.process.kill()
            live.process.wait(5)
        self.sessions.live.pop(sid, None)
        self.hub.forget(sid)
        return "ended"
