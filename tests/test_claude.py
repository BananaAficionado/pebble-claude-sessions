"""Runs the real Claude Code against a stand-in model, with the bridge connected, and answers it as the phone would.

  bridge/.venv/bin/python tests/test_claude.py /path/to/claude

It uses its own settings folder and a made-up key, so it needs no account and costs nothing.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
from phone import Phone  # noqa: E402

QUESTION = {"questions": [{"question": "Which colour?", "header": "Colour", "multiSelect": False,
                           "options": [{"label": "Red", "description": "Warm"}, {"label": "Blue", "description": "Cool"}]}]}
heard = []  # The last thing said to the model, each time.


def last_words(request):
    out = []
    for m in request["messages"][-2:]:
        for c in [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]:
            if c.get("type") == "text":
                out.append(c["text"])
            elif c.get("type") == "tool_result":
                out.append("RESULT " + json.dumps(c.get("content")))
    return "\n".join(out)


class Model(BaseHTTPRequestHandler):
    """Does as it's told: "RUN x" runs a command, "ASK" asks a question, anything else gets an answer."""

    def log_message(self, *a):
        pass

    def sum_up(self, request):
        return {"line": "Haiku's line", "summary": "Haiku's summary."}

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "count_tokens" in self.path:
            return self.reply_json({"input_tokens": 10})
        self.asked_for = request["model"]
        words = last_words(request)
        tools = {t.get("name") for t in request.get("tools") or []}
        block = {"type": "text", "text": "All done. **It worked.** " + "Here is some more about it. " * 3}
        if request["model"] == "claude-haiku-5-5":  # A summary. With a schema, Claude Code asks for it as a tool or as text.
            made = self.sum_up(request)
            asked = next((t["name"] for t in request.get("tools") or [] if "tructured" in t.get("name", "")), None)
            done = any(isinstance(m["content"], list) and any(c.get("type") == "tool_result" for c in m["content"]) for m in request["messages"])
            return self.stream({"type": "tool_use", "id": "toolu_h", "name": asked, "input": made} if asked and not done else {"type": "text", "text": json.dumps(made)})
        if "Bash" in tools:
            heard.append(words)
            ask = words.rsplit("RUN ", 1)[-1].split("\n")[0] if "RUN " in words and "RESULT" not in words else None
            if ask:
                block = {"type": "tool_use", "id": f"toolu_{len(heard)}", "name": "Bash", "input": {"command": ask, "description": "Make a file"}}
            elif "ASK" in words and "RESULT" not in words:
                block = {"type": "tool_use", "id": f"toolu_{len(heard)}", "name": "AskUserQuestion", "input": QUESTION}
        self.stream(block)

    def reply_json(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def stream(self, block):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        tool = block["type"] == "tool_use"
        events = [
            {"type": "message_start", "message": {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant", "model": self.asked_for, "content": [],
                                                  "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {**block, "input": {}} if tool else {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": json.dumps(block["input"])} if tool
             else {"type": "text_delta", "text": block["text"]}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 20}},
            {"type": "message_stop"}]
        for e in events:
            self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())
        self.wfile.flush()


class Claude:
    """Claude Code as the desktop app runs it: messages in and out as lines of JSON, and permission asked of the app."""

    def __init__(self, program, folder, model, bridge_home):
        from claude_sessions import __main__ as commands
        os.makedirs(f"{folder}/config")
        os.makedirs(f"{folder}/work")
        with open(f"{folder}/config/settings.json", "w") as f:
            json.dump({"hooks": commands.hooks()}, f)
        env = {"HOME": folder, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": folder, "CLAUDE_CONFIG_DIR": f"{folder}/config", "ANTHROPIC_BASE_URL": model,
               "ANTHROPIC_API_KEY": "made-up", "CLAUDE_SESSIONS_HOME": bridge_home, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}
        self.lines, self.asked = [], []
        self.process = subprocess.Popen(
            [program, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--permission-prompt-tool", "stdio",
             "--permission-mode", "default", "--debug-file", f"{folder}/debug.log"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(f"{folder}/stderr.log", "w"), env=env, cwd=f"{folder}/work", text=True, bufsize=1)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            self.lines.append(e)
            if e.get("type") == "control_request":
                self.asked.append(e)

    def write(self, body):
        self.process.stdin.write(json.dumps(body) + "\n")

    def say(self, words):
        self.write({"type": "user", "message": {"role": "user", "content": words}, "parent_tool_use_id": None, "session_id": ""})

    def results(self):
        return [e for e in self.lines if e.get("type") == "result"]


def until(what, check, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            print("ok  ", what, flush=True)
            return found
        time.sleep(0.1)
    raise AssertionError("Never happened: " + what)


def main():
    folder = os.path.realpath(tempfile.mkdtemp(prefix="cs-", dir="/tmp"))
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    os.environ.update(CLAUDE_CONFIG_DIR=f"{folder}/config", CLAUDE_SESSIONS_HOME=f"{folder}/bridge", CLAUDE_APP_USAGE=f"{folder}/none.json")
    os.makedirs(f"{folder}/bridge")
    key = "ab" * 32
    with open(f"{folder}/bridge/config.json", "w") as f:
        json.dump({"key": key, "port": 18795, "addresses": ["127.0.0.1"]}, f)
    address = f"http://127.0.0.1:{model.server_port}"
    bridge = subprocess.Popen([sys.executable, "-m", "claude_sessions", "run"], cwd=os.path.join(ROOT, "bridge"),
                              env={**os.environ, "CLAUDE_SESSIONS_CLAUDE": sys.argv[1], "CLAUDE_SESSIONS_TEST": "1", "ANTHROPIC_BASE_URL": address, "ANTHROPIC_API_KEY": "made-up"})
    claude = None
    try:
        phone = Phone("http://127.0.0.1:18795", key)
        until("the bridge answers", phone.up)
        claude = Claude(sys.argv[1], folder, f"http://127.0.0.1:{model.server_port}", f"{folder}/bridge")
        asks = lambda: phone.ask({"op": "state"})["asks"]  # noqa: E731
        made = lambda name: os.path.exists(f"{folder}/work/{name}")  # noqa: E731

        claude.say("RUN touch allowed.txt")
        ask = until("a permission request reaches the phone", asks)[0]
        assert ask["detail"].startswith("touch allowed.txt"), ask
        sid = ask["session"]
        until("the computer is asked as well", lambda: claude.asked)
        assert not made("allowed.txt"), "it ran before anybody said yes"
        assert phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "1"})["status"] == "done"
        until("allowing it runs the command", lambda: made("allowed.txt"))
        until("the turn ends", lambda: len(claude.results()) == 1)
        until("nothing is left waiting", lambda: not asks())

        until("the session can be replied to", lambda: any(s["id"] == sid and s["canReply"] for s in phone.ask({"op": "state"})["sessions"]))
        view = until("Haiku sums it up, through Claude Code", lambda: (v := phone.ask({"op": "session", "id": sid}))["by"] == "Haiku" and v)
        assert view["summary"] == "Haiku's summary." and view["line"] == "Haiku's line", view
        assert view["message"].startswith("All done. It worked.") and view["wrote"] >= 40 and not view["running"], view
        assert len(phone.ask({"op": "state"})["sessions"]) == 1, "the summary's own session must not be listed"
        assert phone.ask({"op": "reply", "id": sid, "text": "RUN touch denied.txt", "nonce": "2"})["status"] == "sent"
        assert phone.ask({"op": "reply", "id": sid, "text": "RUN touch denied.txt", "nonce": "2"})["status"] == "sent", "a repeat must not count twice"
        ask = until("a reply from the phone wakes the idle session", asks)[0]
        assert ask["detail"].startswith("touch denied.txt"), ask
        assert any("replied from their Pebble watch: RUN touch denied.txt" in h for h in heard)
        until("it's shown as what was said", lambda: phone.ask({"op": "session", "id": sid})["prompt"] == "RUN touch denied.txt")
        phone.ask({"op": "decide", "id": ask["id"], "allow": False, "nonce": "3"})
        until("Claude is told no", lambda: any("said no, from their Pebble watch" in h for h in heard))
        until("the turn ends", lambda: len(claude.results()) == 2)
        assert not made("denied.txt")

        claude.say("ASK")
        ask = until("a question reaches the phone", asks)[0]
        assert ask["kind"] == "question" and [o["label"] for o in ask["options"]] == ["Red", "Blue"], ask
        phone.ask({"op": "answer", "id": ask["id"], "number": 1, "text": "Blue", "nonce": "4"})
        until("Claude gets the answer", lambda: any("RESULT" in h and "Blue" in h for h in heard))
        until("the turn ends", lambda: len(claude.results()) == 3)

        before = len(claude.asked)
        claude.say("RUN touch local.txt; sleep 8")
        ask = until("another request reaches the phone", asks)[0]
        request = until("and the computer", lambda: len(claude.asked) > before and claude.asked[-1])
        claude.write({"type": "control_response", "response": {"subtype": "success", "request_id": request["request_id"],
                                                                "response": {"behavior": "allow", "updatedInput": request["request"]["input"]}}})
        until("answering on the computer works too", lambda: made("local.txt"))
        until("and takes it off the watch at once", lambda: not asks(), 3)
        assert phone.ask({"op": "reply", "id": sid, "text": "Thanks", "nonce": "6"})["status"] in ("sent", "queued")
        until("a reply sent while it works arrives too", lambda: any("Pebble watch: Thanks" in h for h in heard))
        late = phone.ask({"op": "decide", "id": ask["id"], "allow": False, "nonce": "5"}, fine=False)
        assert "Already answered" in late["error"], late

        with open(f"{folder}/config/.claude.json") as f:
            settings = json.load(f)
        settings.setdefault("projects", {})[f"{folder}/work"] = {"hasTrustDialogAccepted": True}
        settings.update(hasCompletedOnboarding=True, customApiKeyResponses={"approved": ["made-up"], "rejected": []})
        with open(f"{folder}/config/.claude.json", "w") as f:
            json.dump(settings, f)
        options = phone.ask({"op": "options"})
        assert [f["name"] for f in options["folders"]] == ["work"], options
        start = {"op": "start", "model": "sonnet", "effort": "low", "folder": options["folders"][0]["path"], "text": "RUN touch new.txt", "nonce": "7"}
        assert phone.ask(start)["status"] == phone.ask(start)["status"] == "started"
        ask = until("a session started from the watch asks for permission there", asks)[0]
        assert ask["session"] != sid and not made("new.txt"), ask
        phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "8"})
        until("and carries on once it's allowed", lambda: glob.glob(f"{folder}/work/**/new.txt", recursive=True))
        assert len(phone.ask({"op": "state"})["sessions"]) == 2
        until("it can be replied to as well", lambda: all(s["canReply"] for s in phone.ask({"op": "state"})["sessions"]))
        phone.ask({"op": "reply", "id": ask["session"], "text": "One more thing", "nonce": "9"})
        until("and hears the reply", lambda: any("Pebble watch: One more thing" in h for h in heard))
        phone.ask({**start, "text": "RUN touch dot. new2.txt", "nonce": "10"})
        ask = until("Claude Code has checks of its own", asks)[0]
        late = phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "11"}, fine=False)
        assert "on your computer" in late["error"] and not made("new2.txt"), late
        print("ok   and the watch is told when they need the computer")
        used = phone.ask({"op": "options"})["usual"]
        assert used["effort"]["sonnet"] == "low", used
        print("Everything works with", subprocess.run([sys.argv[1], "--version"], capture_output=True, text=True).stdout.strip())
    except BaseException:
        print("Kept for a look:", folder)
        raise
    finally:
        if claude:
            claude.process.kill()
        bridge.kill()
        subprocess.run([sys.argv[1], "daemon", "stop", "--any"], capture_output=True, env={"HOME": folder, "PATH": "/usr/bin:/bin", "TMPDIR": folder, "CLAUDE_CONFIG_DIR": f"{folder}/config"})
    left = glob.glob(f"{folder}/bridge/*")
    assert left
    shutil.rmtree(folder)


if __name__ == "__main__":
    main()
