"""How much of the plan has been used.

Claude Code has no documented way for another program to ask for the plan's limits, so this has two halves:
  - tokens, counted here from the transcripts on this computer. Always current.
  - percentages, from the last time the Claude app wrote them down. Shown with their age, as they can be hours old.
"""

import glob
import json
import os
import threading
import time

from .sessions import claude_home, when

HOUR = 3600
WINDOWS = {"five": 5 * HOUR, "week": 7 * 24 * HOUR}


def app_history():
    return os.environ.get("CLAUDE_APP_USAGE") or os.path.expanduser("~/Library/Application Support/Claude/plan-usage-history.json")


class Usage:
    def __init__(self):
        self._lock = threading.Lock()
        self._files = {}  # path: [how far it has been read, {request: (when, tokens in, tokens out)}]

    def _tokens(self, now):
        seen = {}
        for path in glob.glob(os.path.join(claude_home(), "projects", "**", "*.jsonl"), recursive=True):
            try:
                stat = os.stat(path)
                if now - stat.st_mtime > WINDOWS["week"]:
                    self._files.pop(path, None)
                    continue
                at, found = self._files.setdefault(path, [0, {}])
                if stat.st_size < at:
                    at, found = 0, {}
                if stat.st_size > at:
                    with open(path, "rb") as f:
                        f.seek(at)
                        for line in f:
                            if not line.endswith(b"\n"):
                                break  # Still being written.
                            at += len(line)
                            if b'"usage"' not in line or b'"assistant"' not in line:
                                continue
                            try:
                                e = json.loads(line)
                                m = e["message"]
                                u = m["usage"]
                                ts = when(e["timestamp"])
                            except (ValueError, KeyError, TypeError):
                                continue
                            if e.get("type") == "assistant" and now - ts < WINDOWS["week"]:
                                # One answer is written as several entries, each with the same count.
                                given = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                                found[e.get("requestId") or m.get("id")] = (ts, given, u.get("output_tokens") or 0)
                    self._files[path] = [at, found]
                seen.update(found)
            except OSError:
                continue
        return {name: [sum(v[i] for v in seen.values() if now - v[0] < length) for i in (1, 2)] for name, length in WINDOWS.items()}

    def _plan(self, now):
        try:
            with open(app_history()) as f:
                last = max(json.load(f)["samples"], key=lambda s: s["t"])
            at, u = last["t"] / 1000, last["u"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        # After five hours that window has started again, so its old number says nothing.
        return {"at": at, "five": u.get("fh") if now - at < WINDOWS["five"] else None,
                "week": u.get("sd") if now - at < WINDOWS["week"] else None}

    def now(self):
        with self._lock:
            now = time.time()
            return {"tokens": self._tokens(now), "plan": self._plan(now)}
