"""Chats and incognito sessions, with the real Claude Code and a stand-in model, as in test_claude.py.

  bridge/.venv/bin/python tests/test_chats.py /path/to/claude
"""

import contextlib
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

import test_claude as t
from test_claude import until

asked = []  # Every request the model gets.


class Model(t.Model):
    def do_POST(self):
        read = self.rfile.read

        def keep(size):
            data = read(size)
            asked.append(json.loads(data))
            return data
        self.rfile.read, before = keep, self.rfile.read
        try:
            super().do_POST()
        finally:
            self.rfile.read = before


def left(folder, word):
    """Files with this word in them."""
    return subprocess.run(["grep", "-rlF", word, folder], capture_output=True, text=True).stdout.split()


@contextlib.contextmanager
def bridge_with(model_class, port):
    """A bridge and Claude Code of its own, in a folder of its own. Gives (folder, phone, bridge)."""
    program = sys.argv[1]
    folder = os.path.realpath(tempfile.mkdtemp(prefix="cs-", dir="/tmp"))
    for name in ("config", "work", "bridge"):
        os.makedirs(f"{folder}/{name}")
    model = ThreadingHTTPServer(("127.0.0.1", 0), model_class)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    os.environ.update(CLAUDE_CONFIG_DIR=f"{folder}/config", CLAUDE_SESSIONS_HOME=f"{folder}/bridge", CLAUDE_APP_USAGE=f"{folder}/none.json")
    from claude_sessions import setup
    key = "cd" * 32
    for path, body in (("bridge/config.json", {"key": key, "port": port, "addresses": ["127.0.0.1"]}), ("config/settings.json", {"hooks": setup.hooks()}),
                       ("config/.claude.json", {"projects": {f"{folder}/work": {"hasTrustDialogAccepted": True}}, "hasCompletedOnboarding": True,
                                                "customApiKeyResponses": {"approved": ["made-up"], "rejected": []}})):
        with open(f"{folder}/{path}", "w") as f:
            json.dump(body, f)
    for path in ("config/CLAUDE.md", "work/CLAUDE.md"):
        with open(f"{folder}/{path}", "w") as f:
            f.write("OWN-INSTRUCTIONS")
    bridge = subprocess.Popen([sys.executable, "-m", "claude_sessions", "run"], cwd=os.path.join(t.ROOT, "bridge"),
                              env={**os.environ, "HOME": folder, "CLAUDE_SESSIONS_CLAUDE": program, "CLAUDE_SESSIONS_TEST": "1", "ANTHROPIC_API_KEY": "made-up",
                                   "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{model.server_port}", "DISABLE_AUTOUPDATER": "1"})
    try:
        phone = t.Phone(f"http://127.0.0.1:{port}", key)
        until("the bridge answers", phone.up)
        yield folder, phone, bridge
    except BaseException:
        print("Kept for a look:", folder)
        raise
    finally:
        bridge.kill()
        subprocess.run([program, "daemon", "stop", "--any"], capture_output=True, env={"HOME": folder, "PATH": "/usr/bin:/bin", "TMPDIR": folder, "CLAUDE_CONFIG_DIR": f"{folder}/config"})
    time.sleep(0.5)
    shutil.rmtree(folder, ignore_errors=True)


def main():
    program = sys.argv[1]
    with bridge_with(Model, 18796) as (folder, phone, bridge):
        options = phone.ask({"op": "options"})
        assert (options["kinds"], options["private"], options["models"][0]) == (["code", "chat"], True, "fable"), options
        rows = lambda: phone.ask({"op": "state"})["sessions"]  # noqa: E731
        asks = lambda: phone.ask({"op": "state"})["asks"]  # noqa: E731
        view = lambda sid: phone.ask({"op": "session", "id": sid})  # noqa: E731
        start = {"op": "start", "model": "sonnet", "effort": "low", "folder": "", "chat": True}

        # A chat that's kept.
        phone.ask({**start, "text": "PLAINCHAT about birds", "nonce": "1"})
        row = until("a chat is listed, and says what it is", lambda: next((r for r in rows() if r["chat"] and r["state"] == "done"), None))
        assert not row["private"], row
        sent = until("Claude is asked", lambda: next((r for r in asked if r.get("tools") and "PLAINCHAT" in json.dumps(r["messages"])), None))
        assert "OWN-INSTRUCTIONS" not in json.dumps(sent), "it must not read the owner's instructions"
        assert not {x.get("name") for x in sent["tools"]} & {"Bash", "Read", "Write", "Edit", "WebFetch"}, sent["tools"]
        until("it can be replied to", lambda: next(r for r in rows() if r["id"] == row["id"])["canReply"])
        phone.ask({"op": "reply", "id": row["id"], "text": "SECONDTHING", "nonce": "2"})
        until("and hears the reply", lambda: any("SECONDTHING" in json.dumps(r["messages"]) for r in asked))
        assert left(f"{folder}/config/projects", "PLAINCHAT"), "a chat is kept"

        # A chat that isn't.
        for _ in range(2):  # The same request twice.
            phone.ask({**start, "private": True, "text": "HIDDENCHAT about fish", "nonce": "3"})
        row = until("an incognito chat answers", lambda: next((r for r in rows() if r["private"] and r["state"] == "done"), None))
        assert row["chat"] and row["canReply"] and row["title"] == "HIDDENCHAT about fish" and len(rows()) == 2, rows()
        haiku = len([r for r in asked if r["model"] == "claude-haiku-5-5" and "HIDDENCHAT" in json.dumps(r)])
        seen = view(row["id"])
        assert seen["message"].startswith("All done. It worked.") or seen["summary"].startswith("All done. It worked."), seen
        assert seen["by"] == "start" and not seen["coming"] and seen["wrote"] == 20 and not haiku, seen
        assert phone.ask({"op": "reply", "id": row["id"], "text": "HIDDENMORE", "nonce": "4"})["status"] == "sent"
        assert phone.ask({"op": "reply", "id": row["id"], "text": "HIDDENMORE", "nonce": "4"})["status"] == "sent"
        both = until("it remembers what was said", lambda: next((r for r in asked if "HIDDENMORE" in json.dumps(r["messages"])), None))
        assert "HIDDENCHAT" in json.dumps(both["messages"])
        until("and answers again", lambda: (v := view(row["id"]))["prompt"] == "HIDDENMORE" and v["state"] == "done")
        assert sum("HIDDENMORE" in json.dumps(r["messages"]) for r in asked) == 1, "a repeat must not count twice"

        # Claude Code that isn't kept.
        phone.ask({**start, "chat": False, "private": True, "folder": f"{folder}/work", "text": "HIDDENCODE RUN touch made.txt", "nonce": "5"})
        ask = until("incognito Claude Code asks first", asks)[0]
        assert not os.path.exists(f"{folder}/work/made.txt")
        phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "6"})
        until("and works once it's allowed", lambda: os.path.exists(f"{folder}/work/made.txt"))
        code = ask["session"]
        until("and finishes", lambda: view(code)["state"] == "done")
        phone.ask({"op": "reply", "id": code, "text": "RUN touch dot. HIDDENDOT", "nonce": "7"})
        ask = until("something Claude Code won't take a hook's word for", asks)[0]
        late = phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "8"}, fine=False)
        assert "safety check" in late["error"] and not os.path.exists(f"{folder}/work/HIDDENDOT"), late
        print("ok   is refused, and the watch says so")
        until("and finishes too", lambda: view(code)["state"] == "done")
        phone.ask({"op": "reply", "id": code, "text": "RUN touch no.txt", "nonce": "9"})
        ask = until("it asks again", asks)[0]
        phone.ask({"op": "decide", "id": ask["id"], "allow": False, "nonce": "10"})
        until("no means no", lambda: view(code)["state"] == "done")
        assert not os.path.exists(f"{folder}/work/no.txt")

        words = lambda: [p for w in ("HIDDENCHAT", "HIDDENMORE", "HIDDENCODE", "HIDDENDOT") for p in left(folder, w)]  # noqa: E731
        assert not words(), words()
        print("ok   nothing said in them is on the disk while they're open")
        for n, sid in enumerate((row["id"], code)):
            assert phone.ask({"op": "end", "id": sid, "nonce": f"e{n}"})["status"] == "ended"
        assert [r["private"] for r in rows()] == [False], rows()
        assert "closed" in phone.ask({"op": "reply", "id": code, "text": "Hello?", "nonce": "11"}, fine=False)["error"]
        assert not words() and not glob.glob(f"{folder}/config/projects/*/{code}*"), words()
        print("ok   nor once they've ended, and they can't be reopened")

        phone.ask({**start, "private": True, "text": "One more", "nonce": "12"})
        helper = lambda: subprocess.run(["pgrep", "-f", f"{program}.*--no-session-persistence"], capture_output=True, text=True).stdout.split()  # noqa: E731
        mine = [p for p in helper() if subprocess.run(["ps", "-o", "ppid=", "-p", p], capture_output=True, text=True).stdout.strip() == str(bridge.pid)]
        assert mine
        bridge.kill()
        until("they end with the bridge, even if it's killed", lambda: not set(mine) & set(helper()))
        print("Chats and incognito work with", subprocess.run([program, "--version"], capture_output=True, text=True).stdout.strip())


if __name__ == "__main__":
    main()
