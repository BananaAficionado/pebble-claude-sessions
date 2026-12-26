"""What the watch can ask for."""

import hashlib
import json
import time

from .hub import Refused
from .sessions import plain, shorten

CHATTING = ["Tell me more", "Explain it simply", "Give me an example", "Are you sure?"]
GENERAL = ["Continue", "Yes, go ahead", "No, stop there", "Give me a short status update"]
BUSY = ("busy", "waiting")
FULL = 3000  # Letters of Claude's message the watch can scroll through.


class Service:
    def __init__(self, hub, sessions, usage, summaries=None, starts=None):
        self.hub, self.sessions, self.usage, self.summaries, self.starts = hub, sessions, usage, summaries, starts

    def _message(self, s):
        """Claude's last words in this turn."""
        at, final = self.hub.finals.get(s["id"], (0, ""))
        return final if final and at > s["at"] - 2 else s["turn"].message

    def _summary(self, s, state):
        """What a small model made of the turn, and whether that's still being written."""
        t = s["turn"]
        if not self.summaries or s["private"]:  # Incognito goes to no other model.
            return None, False
        if state in ("asks", "done"):
            self.summaries.forget(s["id"])
            return self.summaries.finished(s["id"], t.prompt, t.steps, plain(self._message(s)), plain(t.recap))
        if state == "working":
            return self.summaries.working(s["id"], t.prompt, t.steps, plain(t.message), t.activity)
        return None, False

    def _state(self, s, asks):
        if asks:
            return "needs"
        if s["status"] == "busy":
            return "working"
        if s["status"] and s["status"] != "idle":
            return "waiting"  # Something is open on the computer that the watch can't answer.
        return "asks" if s["turn"].ask else "done"

    def _row(self, s, asks):
        t, state = s["turn"], self._state(s, asks)
        step = next((i for i, x in enumerate(t.steps) if x[1] == "in_progress"), None)
        now = (t.steps[step][0] if step is not None else "") or t.activity
        if state == "needs":
            line = asks[0]["title"]
        elif state == "working":
            line = now or "Thinking"
        elif state == "waiting":
            line = "Waiting for you on the computer"
        else:
            made = self._summary(s, state)[0]
            line = t.ask or (made and made["line"]) or t.recap or self._message(s) or "Nothing yet"
        end = s["at"] if state in ("asks", "done") else time.time()
        return {"id": s["id"], "title": s["title"], "state": state, "line": shorten(line, 90), "at": s["at"], "remote": s["remote"],
                "seconds": max(0, int(end - s["began"])) if s["began"] else 0, "running": state not in ("asks", "done"),
                "canReply": s["private"] or self.hub.can_wake(s["id"]) or s["status"] in BUSY,
                "private": s["private"], "side": s["live"].side if s["private"] else "", "chat": s["chat"] or bool(self.starts) and self.starts.is_chat(s["job"]),
                "step": [step + 1 if step is not None else sum(x[1] == "completed" for x in t.steps), len(t.steps)]}

    def _modes(self, s):
        """What it can be changed to from the watch. A chat has nothing to ask about."""
        if s["private"] and (s["chat"] or s["live"].side) or self.starts and self.starts.is_chat(s["job"]):
            return []
        return self.hub.modes.choices(s, bool(self.starts) and self.starts.is_guarded(s["job"]))

    def _mode(self, s):
        return (s["live"].mode, "") if s["private"] else self.hub.modes.shown(s["id"], s["turn"])

    def _look(self):
        running = self.sessions.running()
        with self.hub.changed:
            asks = [p.describe() for p in self.hub.pending.values() if p.output is None]
            names = {p.session: p.cwd for p in self.hub.pending.values()}
        self.hub.modes.tidy({s["id"] for s in running})
        easier = {s["id"] for s in running if "auto" in self._modes(s) and self._mode(s)[0] != "auto"}
        rows = [self._row(s, [a for a in asks if a["session"] == s["id"]]) for s in running]
        titles = {r["id"]: r["title"] for r in rows}
        for a in asks:
            a["easier"] = a["kind"] == "permission" and not a["helper"] and a["session"] in easier
            a["name"] = titles.get(a["session"]) or names.get(a["session"], "").rstrip("/").rsplit("/", 1)[-1] or "A session"
        rows.sort(key=lambda r: (r["state"] != "needs", -r["at"]))
        return {"sessions": rows, "asks": asks}

    def glance(self):
        """What each session is doing, without having anything summarised for it."""
        with self.hub.changed:
            asked = {p.session for p in self.hub.pending.values() if p.output is None}
        rows = [{"title": "Side chat" if s["private"] and s["live"].side else "Incognito" if s["private"] else s["title"], "state": self._state(s, s["id"] in asked), "at": s["at"]} for s in self.sessions.running()]
        return sorted(rows, key=lambda r: (r["state"] != "needs", -r["at"]))

    def state(self, seen="", wait=0):
        """Everything on the first screen. With `wait`, holds on until it differs from what was `seen`."""
        until = time.monotonic() + min(max(float(wait), 0), 25)
        while True:
            now = self._look()
            # Times are left out, or every moment would be news.
            told = [[r[k] for k in ("id", "title", "state", "line", "canReply", "step")] for r in now["sessions"]]
            now["mark"] = hashlib.sha256(json.dumps([told, now["asks"]]).encode()).hexdigest()[:16]
            left = until - time.monotonic()
            if now["mark"] != seen or left <= 0:
                return now
            with self.hub.changed:
                self.hub.changed.wait(min(1, left))

    def session(self, sid):
        s = self._find(sid)
        t = s["turn"]
        with self.hub.changed:
            asks = [p.describe() for p in self.hub.pending.values() if p.session == sid and p.output is None]
            waiting = len(self.hub.queued.get(sid, []))
        row = self._row(s, asks)
        message = plain(self._message(s))
        working = row["state"] == "working"
        made, coming = self._summary(s, row["state"])
        # Without a model: Claude's own recap if it wrote one, otherwise the start of what it said.
        if made:
            summary, by = made["summary"], self.summaries.name()
        elif t.recap:
            summary, by = plain(t.recap), "Claude"
        else:
            summary, by = "" if working else shorten(message, 240), "start"
        offers = [] if working else t.offers
        general = CHATTING if row["chat"] or row["side"] else GENERAL
        mode, then = self._mode(s)
        window = self.hub.windows.get(sid)
        row.update(prompt=shorten(t.prompt, 160), activity=shorten(t.activity, 120) if working else "", steps=t.steps, wrote=sum(t.wrote.values()), by=by, coming=coming,
                   summary=summary, ask=t.ask, message=message[:FULL] if message != summary else "", cut=max(0, len(message) - FULL), offers=offers,
                   general=[g for g in general if g not in offers], queued=waiting, tokens=s["tokens"], window=window or 0, asks=[a["id"] for a in asks],
                   mode="" if row["chat"] or row["side"] else mode, then=then, modes=self._modes(s), desktop=s["desktop"], canSide=bool(self.starts and self.starts.incognito) and not s["private"])
        return row

    def _find(self, sid):
        s = next((s for s in self.sessions.running() if s["id"] == sid), None)
        if not s:
            raise Refused("That session has closed.")
        return s

    def _change(self, s, mode, nonce):
        """"changed", or "next" if it waits for the next yes."""
        if mode not in self._modes(s):
            raise Refused("Change that one on your computer.")
        if s["private"]:
            return s["live"].choose(mode)
        return self.hub.once(nonce, lambda: self.hub.modes.choose(s["id"], s["turn"], mode))

    def handle(self, r):
        op = r.get("op")
        if op == "state":
            return self.state(str(r.get("seen") or ""), r.get("wait") or 0)
        if op == "session":
            return self.session(str(r.get("id")))
        if op == "usage":
            return {**self.usage.now(), "summaries": self.summaries.about() if self.summaries else None}
        if op == "options" and self.starts:
            return self.starts.options()
        nonce = str(r.get("nonce") or "")
        if op in ("reply", "decide", "answer", "start", "side", "mode", "end") and not nonce:
            raise Refused("That request had no number.")
        if op == "reply":
            sid = str(r.get("id"))
            s = self._find(sid)
            if s["private"]:
                return {"status": self.starts.incognito.reply(sid, r.get("text") or "", nonce)}
            return {"status": self.hub.reply(sid, r.get("text") or "", s["status"] in BUSY, nonce)}
        if op == "decide":
            rid, mode = str(r.get("id")), str(r.get("mode") or "")
            with self.hub.changed:
                asked = self.hub.pending.get(rid)
            if mode and asked and mode not in self._modes(self._find(asked.session)):
                raise Refused("Change that one on your computer.")
            return {"status": self.hub.decide(rid, r.get("allow"), nonce, mode)}
        if op == "mode":
            return {"status": self._change(self._find(str(r.get("id"))), str(r.get("mode")), nonce)}
        if op == "answer":
            return {"status": self.hub.answer(str(r.get("id")), r.get("number"), r.get("text") or "", nonce)}
        if op == "start" and self.starts:
            # Watch apps before 0.3.0 only say whether to leave it to Claude Code, and otherwise promise that it asks.
            mode = str(r.get("mode") or ("own" if r.get("ownMode") is True else "manual"))
            return {"status": self.starts.start(r.get("model"), r.get("effort"), r.get("folder"), r.get("text") or "", nonce, mode, r.get("chat") is True, r.get("private") is True)}
        if op == "side" and self.starts:
            s = self._find(str(r.get("id")))
            return {"status": "started", "id": self.starts.side(s, self.sessions.path(s["id"]), r.get("text") or "", nonce)}
        if op == "end" and self.starts and self.starts.incognito:
            return {"status": self.starts.incognito.end(str(r.get("id")))}
        raise Refused("The bridge doesn't know how to do that. Is it up to date?")
