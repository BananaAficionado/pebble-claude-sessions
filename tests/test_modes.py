"""How much a session asks, changing it, and side chats: with the real Claude Code and a stand-in model, as in test_claude.py.

  bridge/.venv/bin/python tests/test_modes.py /path/to/claude
"""

import glob
import json
import os
import subprocess
import sys

from test_chats import Model, asked, bridge_with, left
from test_claude import until


def main():
    program = sys.argv[1]
    with bridge_with(Model, 18797) as (folder, phone, bridge):
        work, numbers = f"{folder}/work", iter(range(1000))
        do = lambda op, fine=True, **k: phone.ask({"op": op, "nonce": str(next(numbers)), **k}, fine=fine)  # noqa: E731
        rows = lambda: phone.ask({"op": "state"})["sessions"]  # noqa: E731
        asks = lambda: phone.ask({"op": "state"})["asks"]  # noqa: E731
        view = lambda sid: phone.ask({"op": "session", "id": sid})  # noqa: E731
        made = lambda name: os.path.exists(f"{work}/{name}")  # noqa: E731
        start = {"model": "opus", "effort": "low", "folder": work}

        def begin(name, mode, **k):
            before = {r["id"] for r in rows()}
            do("start", **start, mode=mode, text=f"RUN touch {name}", **k)
            return until(f"a session starts with {mode}", lambda: next((r["id"] for r in rows() if r["id"] not in before), None))

        def tell(sid, text):
            until("it can be told more", lambda: (v := view(sid))["canReply"] and v["state"] == "done")
            do("reply", id=sid, text=text)

        # Auto doesn't ask.
        one = begin("a1", "auto")
        until("and works without asking", lambda: made("a1") and view(one)["state"] == "done")
        seen = view(one)
        assert not asks() and (seen["mode"], seen["then"], seen["modes"]) == ("auto", "", ["auto", "acceptEdits", "manual"]), seen

        # Made to ask, it does from the very next thing.
        assert do("mode", id=one, mode="manual")["status"] == "changed" and view(one)["mode"] == "manual"
        tell(one, "RUN touch a2")
        ask = until("then it asks", asks)[0]
        assert not made("a2") and ask["easier"], ask
        do("decide", id=ask["id"], allow=False)
        until("no means no", lambda: view(one)["state"] == "done")
        tell(one, "RUN touch a3")
        ask = until("it still asks", asks)[0]
        do("decide", id=ask["id"], allow=True)
        until("and does it once it's allowed", lambda: made("a3") and view(one)["state"] == "done")
        tell(one, "RUN touch a4")
        ask = until("Claude Code itself asks now", asks)[0]
        assert not glob.glob(f"{folder}/bridge/asks/*"), "the change should have been made"
        assert view(one)["mode"] == "manual"

        # Allowed, and then auto.
        do("decide", id=ask["id"], allow=True, mode="auto")
        until("a yes can come with auto", lambda: made("a4") and view(one)["state"] == "done")
        assert view(one)["mode"] == "auto"
        tell(one, "RUN touch a5")
        until("and then it stops asking", lambda: made("a5") and view(one)["state"] == "done")
        assert not asks()

        # Looser, chosen while nothing is being asked.
        two = begin("b1", "manual")
        ask = until("one that asks", asks)[0]
        assert do("mode", id=two, mode="auto")["status"] == "next" and view(two)["then"] == "auto" and view(two)["mode"] == "manual"
        do("decide", id=ask["id"], allow=True)
        until("goes to auto with the next yes", lambda: view(two)["state"] == "done" and view(two)["mode"] == "auto")

        # In memory, it changes at once.
        three = begin("c1", "manual", private=True)
        ask = until("an incognito one asks", asks)[0]
        do("decide", id=ask["id"], allow=True, mode="auto")
        until("and changes with a yes too", lambda: made("c1") and (v := view(three))["state"] == "done" and v["mode"] == "auto")
        do("reply", id=three, text="RUN touch c2")
        until("so it stops asking", lambda: made("c2") and view(three)["state"] == "done")
        assert do("mode", id=three, mode="manual")["status"] == "changed" and view(three)["mode"] == "manual"
        do("reply", id=three, text="RUN touch c3")
        ask = until("and asks again when it's told to", asks)[0]
        do("decide", id=ask["id"], allow=False)
        until("finishing", lambda: view(three)["state"] == "done")
        assert "error" in do("side", id=three, text="Hello?", fine=False)

        # A side chat with a session that's busy.
        do("mode", id=two, mode="manual")
        tell(two, "MAINTHING RUN touch b2")
        ask = until("a session is in the middle of something", asks)[0]
        path = glob.glob(f"{folder}/config/projects/*/{two}.jsonl")[0]
        with open(path) as f:
            before = f.read()
        side = do("side", id=two, text="SIDETHING what is this about?")["id"]
        until("a side chat answers", lambda: view(side)["state"] == "done")
        heard = next(r for r in asked if "SIDETHING" in json.dumps(r["messages"]) and r.get("tools"))
        assert "MAINTHING" in json.dumps(heard["messages"]) and "side chat" in json.dumps(heard["system"]), heard["system"]
        assert not {x.get("name") for x in heard["tools"]} & {"Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "Agent"}, [x.get("name") for x in heard["tools"]]
        row = next(r for r in rows() if r["id"] == side)
        assert row["side"] == view(two)["title"] and row["private"] and view(side)["modes"] == [] and "error" in do("side", id=side, text="Again", fine=False)
        do("reply", id=side, text="SIDEMORE")
        until("and goes on", lambda: any("SIDEMORE" in json.dumps(r["messages"]) and "SIDETHING" in json.dumps(r["messages"]) for r in asked) and view(side)["state"] == "done")
        with open(path) as f:
            assert f.read() == before, "the session itself must not change"
        assert not left(folder, "SIDETHING") and not left(folder, "SIDEMORE") and [a["id"] for a in asks()] == [ask["id"]]
        print("ok   nothing of it is saved, or reaches the session")
        do("decide", id=ask["id"], allow=True)
        until("which carries on", lambda: made("b2") and view(two)["state"] == "done")
        do("end", id=side)
        assert side not in {r["id"] for r in rows()}
        print("Modes and side chats work with", subprocess.run([program, "--version"], capture_output=True, text=True).stdout.strip())


if __name__ == "__main__":
    main()
