"""The bridge without Claude Code: what it reads, what it refuses, and who may talk to it.

  bridge/.venv/bin/python -m unittest discover -s tests
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bridge"), os.path.join(ROOT, "tests")]
from claude_sessions import hub as hubs  # noqa: E402
from claude_sessions import sessions, setup, starts, summaries, usage  # noqa: E402
from claude_sessions.secure import Channel  # noqa: E402
from claude_sessions.server import phone_server, serve_hooks  # noqa: E402
from claude_sessions.service import Service  # noqa: E402
from phone import Phone  # noqa: E402

KEY = "cd" * 32


def said(kind, content, at="2026-12-24T12:00:00Z", **more):
    return json.dumps({"type": kind, "timestamp": at, "message": {"role": kind, "content": content}, **more})


def tool(name, given, id="t1"):
    return said("assistant", [{"type": "tool_use", "id": id, "name": name, "input": given}])


class Transcripts(unittest.TestCase):
    def test_the_plan_is_followed(self):
        plan = "mcp__ccd_turn__update_plan"
        items = [{"content": c, "status": s} for c, s in (("Look", "in_progress"), ("Build", "pending"), ("Test", "pending"))]
        turn = sessions.read_transcript([said("user", "Go"), tool(plan, {"items": items}), tool(plan, {"advance": True})])[0]
        self.assertEqual([s for _, s in turn.steps], ["completed", "in_progress", "pending"])
        turn = sessions.read_transcript([said("user", "Go"), tool(plan, {"items": items}), tool(plan, {"done": [1, 2], "start": 3})])[0]
        self.assertEqual([s for _, s in turn.steps], ["completed", "completed", "in_progress"])

    def test_the_recap_and_offers_belong_to_their_turn(self):
        end = tool("mcp__ccd_turn__wrap_up", {"recap": "It's built.", "ask": "Commit it?", "actions": [{"action": "commit"}, {"label": "Not now"}]})
        lines = [said("user", "Build it"), end, said("assistant", [{"type": "text", "text": "Done."}])]
        turn = sessions.read_transcript(lines)[0]
        self.assertEqual((turn.recap, turn.ask, turn.offers, turn.message), ("It's built.", "Commit it?", ["Commit it", "Not now"], "Done."))
        turn = sessions.read_transcript(lines + [said("user", "Now test it")])[0]
        self.assertEqual((turn.prompt, turn.recap, turn.ask, turn.offers, turn.message), ("Now test it", "", "", [], ""))

    def test_only_what_was_typed_is_a_prompt(self):
        turn = sessions.read_transcript([said("user", "Mine"), said("user", "<task-notification>x</task-notification>"), said("user", "hidden", isMeta=True),
                                         said("user", "helper", isSidechain=True), said("user", [{"type": "tool_result", "tool_use_id": "t", "content": sessions.FROM_WATCH + "no"}])])[0]
        self.assertEqual(turn.prompt, "Mine")
        turn = sessions.read_transcript([said("user", "<system-reminder>\n" + sessions.FROM_WATCH + "Go on\n</system-reminder>", isMeta=True)])[0]
        self.assertEqual(turn.prompt, "Go on")

    def test_broken_lines_are_passed_over(self):
        sessions.read_transcript(["", "{", "[]", "null", '{"type":"assistant"}', '{"type":"user","message":null}', '{"type":"assistant","message":{"content":["x",{"type":"tool_use","input":5}]}}'])

    def test_markdown(self):
        self.assertEqual(sessions.plain("## Hi\n**a** `b` [c](http://x)\n| x | y |\n|---|---|\n- z"), "Hi\na b c\nx · y\n• z")


class Requests(unittest.TestCase):
    def test_long_ones_say_what_is_hidden(self):
        p = hubs.Pending({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "x" * 4000}}).describe()
        self.assertEqual((len(p["detail"]), p["hidden"]), (hubs.DETAIL, 4000 - hubs.DETAIL))

    def test_every_argument_of_an_unknown_tool_is_shown(self):
        title, detail = hubs.explain("mcp__mail__send_message", {"to": "sam", "options": {"all": True}})
        self.assertEqual((title, detail), ("Use send message (mail)", 'to: sam\noptions: {"all": true}'))


class Fake:
    """Stands in for the sessions on this computer."""
    now = "idle"
    moves = True  # Whether it goes by what's decided.
    desktop = False

    def running(self):
        return [{"id": "s1", "status": self.now, "cwd": "/x", "turn": sessions.Turn("Hi"), "tokens": 5, "title": "One", "remote": False, "private": False, "chat": False, "live": None, "desktop": self.desktop, "job": "", "at": 1, "began": 0}]

    def status(self, sid):
        return self.now

    def finished(self, *a):
        return False

    def refused(self, *a):
        return False

    def since(self, sid):
        return time.time() if self.moves else 1


class Bridge(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir="/tmp")
        self.sessions = Fake()
        self.hub = hubs.Hub(self.sessions)
        self.path = self.folder.name + "/hook.sock"
        self.hooks = serve_hooks(self.hub, self.path)
        self.server = phone_server(Service(self.hub, self.sessions, usage.Usage()), Channel(KEY), "127.0.0.1", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.phone = Phone(f"http://127.0.0.1:{self.server.server_port}", KEY)

    def tearDown(self):
        for s in (self.server, self.hooks):
            s.shutdown()
            s.server_close()
        self.folder.cleanup()

    def hook(self, **payload):
        s = socket.socket(socket.AF_UNIX)
        s.connect(self.path)
        s.settimeout(10)
        s.sendall(json.dumps({"session_id": "s1", **payload}).encode() + b"\n")
        self.addCleanup(s.close)
        return s

    def answer(self, s):
        heard = json.loads(s.recv(65536))
        s.sendall(b"ok\n")
        return heard

    def asks(self, count=1):
        end = time.time() + 5
        while time.time() < end:
            found = self.phone.ask({"op": "state"})["asks"]
            if len(found) == count:
                return found
            time.sleep(0.05)
        self.fail("wrong number of requests")

    def test_changing_how_much_it_asks(self):
        with unittest.mock.patch.dict(os.environ, CLAUDE_SESSIONS_HOME=self.folder.name):
            view = lambda: self.phone.ask({"op": "session", "id": "s1"})  # noqa: E731
            change = lambda mode, n, **k: self.phone.ask({"op": "mode", "id": "s1", "mode": mode, "nonce": n}, **k)  # noqa: E731
            self.assertEqual((view()["mode"], view()["modes"]), ("", []))  # Not known yet.
            self.assertIn("error", change("auto", "1", fine=False))
            s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={"command": "ls"}, permission_mode="default")
            ask = self.asks()[0]
            self.assertTrue(ask["easier"])
            self.assertEqual((view()["mode"], view()["modes"]), ("manual", ["auto", "acceptEdits", "manual"]))
            self.assertIn("error", change("bypassPermissions", "2", fine=False))
            self.assertIn("error", self.phone.ask({"op": "decide", "id": ask["id"], "allow": True, "mode": "bypassPermissions", "nonce": "3"}, fine=False))
            # Looser goes with the next yes, and never before it.
            self.assertEqual(change("acceptEdits", "4")["status"], "next")
            self.assertEqual((view()["mode"], view()["then"]), ("manual", "acceptEdits"))
            self.phone.ask({"op": "decide", "id": ask["id"], "allow": True, "mode": "auto", "nonce": "5"})
            decision = self.answer(s)["output"]["hookSpecificOutput"]["decision"]
            self.assertEqual(decision["updatedPermissions"], [{"type": "setMode", "mode": "auto", "destination": "session"}])
            self.asks(0)
            self.assertEqual((view()["mode"], view()["modes"]), ("auto", ["auto"]))  # This one can't be made stricter from here.
            # A no changes nothing.
            s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={}, permission_mode="default")
            ask = self.asks()[0]
            self.phone.ask({"op": "decide", "id": ask["id"], "allow": False, "mode": "auto", "nonce": "6"})
            self.assertNotIn("updatedPermissions", self.answer(s)["output"]["hookSpecificOutput"]["decision"])
            # Neither a subagent nor the desktop app's own session can be changed.
            self.asks(0)
            s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={}, permission_mode="default", agent_id="a")
            self.assertFalse(self.asks()[0]["easier"])
            s.close()
            self.asks(0)
            self.sessions.desktop = True
            self.assertEqual((view()["mode"], view()["modes"]), ("manual", []))

    def test_asking_more_does_not_wait(self):
        with unittest.mock.patch.dict(os.environ, CLAUDE_SESSIONS_HOME=self.folder.name):
            modes, turn = self.hub.modes, sessions.Turn()
            turn.mode, turn.mode_at = "auto", 1
            before = {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Bash", "permission_mode": "auto"}
            self.assertEqual(modes.choose("s1", turn, "manual"), "changed")
            self.assertEqual(modes.shown("s1", turn), ("manual", ""))
            guard = setup.guard()["PreToolUse"][0]["hooks"][0]

            def tool(**changes):
                r = subprocess.run([guard["command"], *guard["args"]], input=json.dumps({**before, **changes}), capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                return "ask" in r.stdout
            self.assertEqual([tool(), tool(tool_name="Read"), tool(tool_name="NewTool"), tool(session_id="s2"), tool(session_id="../config")], [True, False, True, False, False])
            self.assertFalse(tool(permission_mode="default"))  # It has changed, so there's nothing left to do.
            self.assertFalse(tool())
            modes.choose("s1", turn, "manual")
            self.assertEqual(modes.choose("s1", turn, "auto"), "changed")  # Thought better of.
            self.assertFalse(tool())
            self.assertEqual(modes._path("../x"), "")

    def test_the_socket_is_private(self):
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_only_the_paired_phone_is_answered(self):
        for wire in (Phone("", "ef" * 32).seal({"op": "state"})[0], self.phone.seal({"op": "state"}, t=time.time() - 600)[0], "zz", "00"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.phone.post(wire)
            self.assertEqual(e.exception.code, 403)
        wire = self.phone.seal({"op": "state"})[0]
        self.phone.post(wire)
        with self.assertRaises(urllib.error.HTTPError):  # The same one again, as somebody who recorded it might send.
            self.phone.post(wire)

    def test_only_a_real_yes_allows(self):
        self.sessions.now = "waiting"
        s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={"command": "ls"})
        rid = self.asks()[0]["id"]
        for allow in (None, "true", 1, "yes"):
            self.assertIn("error", self.phone.ask({"op": "decide", "id": rid, "allow": allow, "nonce": f"n{allow}"}, fine=False))
        self.assertIn("error", self.phone.ask({"op": "decide", "id": rid, "allow": True}, fine=False))
        self.assertIn("error", self.phone.ask({"op": "decide", "id": "other", "allow": True, "nonce": "o"}, fine=False))
        self.phone.ask({"op": "decide", "id": rid, "allow": True, "nonce": "y"})
        decision = self.answer(s)["output"]["hookSpecificOutput"]["decision"]
        self.assertEqual(decision, {"behavior": "allow", "updatedInput": {"command": "ls"}})

    def test_says_so_when_claude_code_wants_the_computer(self):
        self.sessions.now, self.sessions.moves = "waiting", False
        s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={"command": "ls"})
        decide = {"op": "decide", "id": self.asks()[0]["id"], "allow": True, "nonce": "y"}
        for _ in range(2):  # However often it's delivered.
            self.assertIn("on your computer", self.phone.ask(decide, fine=False)["error"])
        self.assertTrue(json.loads(s.recv(65536))["output"])

    def test_several_questions_go_one_at_a_time(self):
        self.sessions.now = "waiting"
        given = {"questions": [{"question": q, "options": [{"label": "A"}]} for q in ("One?", "Two?")]}
        s = self.hook(hook_event_name="PermissionRequest", tool_name="AskUserQuestion", tool_input=given)
        ask = self.asks()[0]
        self.assertEqual((ask["title"], ask["number"], ask["total"]), ("One?", 1, 2))
        self.assertIn("error", self.phone.ask({"op": "decide", "id": ask["id"], "allow": True, "nonce": "0"}, fine=False))
        self.assertEqual(self.phone.ask({"op": "answer", "id": ask["id"], "number": 1, "text": "A", "nonce": "1"})["status"], "more")
        self.assertIn("error", self.phone.ask({"op": "answer", "id": ask["id"], "number": 1, "text": "A", "nonce": "2"}, fine=False))
        self.assertEqual(self.asks()[0]["title"], "Two?")
        self.phone.ask({"op": "answer", "id": ask["id"], "number": 2, "text": "Mine", "nonce": "3"})
        self.assertEqual(self.answer(s)["output"]["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {"One?": "A", "Two?": "Mine"})

    def test_a_request_goes_when_its_session_does(self):
        self.sessions.now = "waiting"
        s = self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={})
        self.asks()
        s.close()
        self.asks(0)

    def test_an_idle_session_nobody_is_listening_for_is_refused(self):
        self.assertIn("can't be woken", self.phone.ask({"op": "reply", "id": "s1", "text": "Hi", "nonce": "1"}, fine=False)["error"])
        self.assertFalse(self.phone.ask({"op": "state"})["sessions"][0]["canReply"])

    def test_a_reply_waits_for_a_busy_session(self):
        self.sessions.now = "busy"
        self.assertEqual(self.phone.ask({"op": "reply", "id": "s1", "text": "Hi", "nonce": "1"})["status"], "queued")
        self.assertEqual(self.answer(self.hook(hook_event_name="Stop", last_assistant_message="x")), {"reply": "Hi"})

    def test_a_newer_turn_replaces_the_one_waiting(self):
        first, second = self.hook(hook_event_name="Stop"), None
        time.sleep(0.2)
        second = self.hook(hook_event_name="Stop")
        self.assertEqual(self.answer(first), {})
        self.phone.ask({"op": "reply", "id": "s1", "text": "Hi", "nonce": "1"})
        self.assertEqual(self.answer(second), {"reply": "Hi"})

    def test_waiting_for_news_ends_when_there_is_some(self):
        mark = self.phone.ask({"op": "state"})["mark"]
        threading.Timer(0.5, setattr, (self.sessions, "now", "busy")).start()
        began = time.time()
        self.assertEqual(self.phone.ask({"op": "state", "seen": mark, "wait": 20})["sessions"][0]["state"], "working")
        self.assertLess(time.time() - began, 5)


class Following(unittest.TestCase):
    """A transcript that grows while it's read."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = unittest.mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=folder.name, CLAUDE_SESSIONS_HOME=folder.name + "/bridge")
        patch.start()
        self.addCleanup(patch.stop)
        self.folder = folder.name
        os.makedirs(folder.name + "/projects/p")
        self.path = folder.name + "/projects/p/s1.jsonl"

    def write(self, *lines, mode="a"):
        with open(self.path, mode) as f:
            f.write("".join(line + "\n" for line in lines))

    def test_time_and_tokens_belong_to_the_turn(self):
        def wrote(n, request):
            return json.dumps({"type": "assistant", "timestamp": "2026-12-24T12:01:00Z", "requestId": request, "message": {"content": [], "usage": {"input_tokens": 9, "output_tokens": n}}})
        s = sessions.Sessions()
        self.write(said("user", "Old"), wrote(500, "a"), said("user", "New", "2026-12-24T12:00:30Z"), wrote(3, "b"))
        self.assertEqual(s.transcript("s1")[0].wrote, {"b": 3})
        with open(self.path, "a") as f:
            f.write(wrote(40, "b")[:50])  # Half a line.
        self.assertEqual(s.transcript("s1")[0].wrote, {"b": 3})
        with open(self.path, "a") as f:
            f.write(wrote(40, "b")[50:] + "\n")
        self.write(wrote(2, "c"))
        turn = s.transcript("s1")[0]
        self.assertEqual((turn.wrote, turn.prompt, turn.at - turn.began), ({"b": 40, "c": 2}, "New", 30))
        self.write(said("user", "Again"), mode="w")
        self.assertEqual(s.transcript("s1")[0].prompt, "Again")

    def test_a_long_turn_is_found(self):
        self.write(said("user", "The start"), *[said("assistant", [{"type": "text", "text": "x" * 100_000}]) for _ in range(40)])
        self.assertEqual(sessions.Sessions().transcript("s1")[0].prompt, "The start")

    def test_the_summary_writer_is_not_listed(self):
        os.makedirs(self.folder + "/sessions")
        for name, cwd in (("a", "/work"), ("b", self.folder + "/bridge/summaries")):
            with open(f"{self.folder}/sessions/{name}.json", "w") as f:
                json.dump({"sessionId": name, "pid": os.getpid(), "cwd": cwd}, f)
        self.assertEqual([s["id"] for s in sessions.Sessions().running()], ["a"])

    def test_new_sessions_start_only_in_trusted_folders_and_once(self):
        good, bad = self.folder + "/good", self.folder + "/bad"
        os.makedirs(good), os.makedirs(bad)
        with open(self.folder + "/.claude.json", "w") as f:
            json.dump({"projects": {good: {"hasTrustDialogAccepted": True}, bad: {}, "/gone": {"hasTrustDialogAccepted": True}}}, f)
        for model, effort in (("claude-sonnet-5-6", "high"), ("claude-opus-5-6", "low")):
            self.write(json.dumps({"type": "assistant", "effort": effort, "cwd": good, "message": {"model": model}}))
        program = self.folder + "/claude"
        with open(program, "w") as f:
            f.write(f'#!/bin/sh\nprintf "%s\\0" "$PWD" "$@" >> {self.folder}/ran\n')
        os.chmod(program, 0o755)
        s = starts.Starts()
        o = s.options()
        self.assertEqual(([f["name"] for f in o["folders"]], o["usual"]["model"], o["usual"]["effort"]["opus"]), (["good"], "opus", "low"))
        with unittest.mock.patch.dict(os.environ, CLAUDE_SESSIONS_CLAUDE=program):
            for given in (("opus", "high", bad, "Hi"), ("opus; rm", "high", good, "Hi"), ("opus", "ultra", good, "Hi"), ("opus", "high", good, " ")):
                with self.assertRaises(hubs.Refused):
                    s.start(*given, "x")
            for mode in ("bypassPermissions", "dontAsk", ""):
                with self.assertRaises(hubs.Refused):
                    s.start("opus", "high", good, "Hi", "x", mode)
            s.start("opus", "high", good, "--dangerously-skip-permissions $(whoami)", "n")
            s.start("opus", "high", good, "--dangerously-skip-permissions $(whoami)", "n")
            with open(self.folder + "/ran") as f:
                ran = f.read().split("\0")
            s.start("opus", "high", good, "Hi", "o", "own")
        self.assertEqual(ran[1:10], ["--bg", "--model", "opus", "--effort", "high", "--name", "dangerously-skip-permissions $(whoami)", "--permission-mode", "auto"])
        self.assertEqual((ran[10], list(json.loads(ran[11])["hooks"]), ran[12:]), ("--settings", ["PreToolUse"], ["--", "--dangerously-skip-permissions $(whoami)", ""]))
        with open(self.folder + "/ran") as f:
            self.assertNotIn("--permission-mode", f.read().split("\0")[len(ran) - 1:])

    def test_a_chat_gets_no_tools_but_the_web(self):
        good, program = self.folder + "/good", self.folder + "/claude"
        os.makedirs(good)
        with open(program, "w") as f:
            f.write(f'#!/bin/sh\nprintf "%s|" "$PWD" "$@" > {self.folder}/ran\necho "backgrounded · ab12 · Hi"\n')
        os.chmod(program, 0o755)
        s = starts.Starts()
        self.assertEqual(s.options()["models"], ["fable", "opus", "sonnet", "haiku"])
        with unittest.mock.patch.dict(os.environ, CLAUDE_SESSIONS_CLAUDE=program):
            with self.assertRaisesRegex(hubs.Refused, "Open Claude Code in a folder"):
                s.start("sonnet", "low", "", "Hi", "a", chat=True)
            with open(self.folder + "/.claude.json", "w") as f:
                json.dump({"projects": {good: {"hasTrustDialogAccepted": True}}}, f)
            s.start("sonnet", "low", "", "Hi", "b", "own", chat=True)
            with self.assertRaises(hubs.Refused):  # Never kept by mistake, if it can't be done.
                s.start("sonnet", "low", "", "Hi", "c", chat=True, private=True)
        with open(self.folder + "/ran") as f:
            ran = f.read().split("|")
        self.assertEqual([ran[ran.index(k) + 1] for k in ("--setting-sources", "--tools", "--allowedTools")], ["", "WebSearch", "WebSearch"])
        self.assertIn("--remote-control", ran)
        self.assertNotIn("--dangerously-skip-permissions", ran)
        self.assertEqual((s.is_chat("ab12"), s.is_chat("other"), s.is_chat("")), (True, False, False))


class Writer(BaseHTTPRequestHandler):
    """Stands in for each kind of model."""
    asked, fail, answer = [], 0, {"line": "Login works.", "summary": "It works again. Not tried on a phone."}

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append((self.path, dict(self.headers), body))
        text = json.dumps(self.answer)
        out = {"/v1/messages": {"id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": "end_turn", "stop_sequence": None,
                                "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": text}], "usage": {"input_tokens": 1, "output_tokens": 1}},
               "/api/chat": {"message": {"content": text}},
               "/v1/chat/completions": {"choices": [{"message": {"content": "Here you are:\n```json\n" + text + "\n```"}}]}}[self.path.split("?")[0]]
        data = json.dumps(out).encode()
        self.send_response(self.fail or 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Summing(unittest.TestCase):
    MESSAGE = "The login page works again, because the cookie had expired. I haven't tried it on a phone."

    def setUp(self):
        Writer.asked, Writer.fail = [], 0
        server = HTTPServer(("127.0.0.1", 0), Writer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        for patch in (unittest.mock.patch.dict(os.environ, ANTHROPIC_BASE_URL=self.url, ANTHROPIC_API_KEY="made-up"), unittest.mock.patch.object(summaries, "keychain", lambda name: "")):
            patch.start()
            self.addCleanup(patch.stop)

    def finish(self, s, message=MESSAGE):
        end = time.time() + 10
        while time.time() < end:
            made, coming = s.finished("s1", "Fix it", [["Look", "completed"]], message, "")
            if not coming:
                return made
            time.sleep(0.02)
        self.fail("no summary came")

    def test_each_kind_of_model(self):
        for c in ({"by": "api"}, {"by": "ollama", "url": self.url, "model": "qwen3:1.7b"}, {"by": "other", "url": self.url + "/v1", "model": "x/small"}):
            made = self.finish(summaries.Summaries(lambda: c, ""))
            self.assertEqual(made, {"line": "Login works", "summary": "It works again. Not tried on a phone."}, c)
        path, _, body = Writer.asked[0]
        self.assertEqual((body["model"], body["output_config"]["effort"], "temperature" in body), ("claude-haiku-5-5", "low", False))
        self.assertIn(self.MESSAGE, body["messages"][0]["content"])

    def test_each_message_is_asked_about_once(self):
        told = threading.Event()
        s = summaries.Summaries(lambda: {"by": "api"}, "", told.set)
        for _ in range(3):
            self.finish(s)
        self.assertTrue(told.wait(2))
        self.assertEqual(len(Writer.asked), 1)
        self.finish(s, self.MESSAGE + " And more.")
        self.assertEqual(len(Writer.asked), 2)

    def test_a_model_that_fails_is_left_alone_for_a_while(self):
        Writer.fail = 400
        s = summaries.Summaries(lambda: {"by": "api"}, "")
        self.assertIsNone(self.finish(s))
        self.assertIsNone(self.finish(s))
        self.assertEqual(len(Writer.asked), 1)
        self.assertIn("400", s.about()["problem"])

    def test_off_sends_nothing(self):
        self.assertIsNone(self.finish(summaries.Summaries(lambda: {"by": "off"}, "")))
        self.assertEqual(Writer.asked, [])

    def test_what_looks_like_a_secret_stays_here(self):
        for secret in ("sk-ant-api03-abcdefghijklmnop", "ghp_abcdefghijklmnopqrst", "PASSWORD=hunter2", 'api_key: "abc def"', "ab" * 32, "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"):
            hidden = summaries.hide(f"I used {secret} there")
            self.assertIn("[hidden]", hidden)
            for part in ("abcdefgh", "hunter2", "abc def", "abab", "MIIabc"):
                self.assertNotIn(part, hidden)
        self.assertEqual(summaries.hide("postgres://me:pw123@db/x"), "postgres://me:[hidden]@db/x")
        self.assertEqual(summaries.hide(self.MESSAGE), self.MESSAGE)

    def test_only_private_addresses_may_go_unencrypted(self):
        for fine in ("http://127.0.0.1:11434/", "http://100.121.0.1:1", "https://example.com/v1"):
            summaries.check_url(fine)
        for bad in ("http://example.com/v1", "ftp://x", "example.com", "https://a@b.com", "http://8.8.8.8"):
            with self.assertRaises(summaries.Failed):
                summaries.check_url(bad)


class Settings(unittest.TestCase):
    def test_other_hooks_and_settings_are_left_alone(self):
        from claude_sessions import setup as commands
        with tempfile.TemporaryDirectory() as folder:
            os.environ["CLAUDE_CONFIG_DIR"] = folder
            self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR")
            path = folder + "/settings.json"
            mine = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
            with open(path, "w") as f:
                json.dump(mine, f)
            commands.change_settings(True)
            commands.change_settings(True)
            with open(path) as f:
                now = json.load(f)
            self.assertEqual((len(now["hooks"]["Stop"]), len(now["hooks"]["PermissionRequest"]), now["model"]), (2, 1, "opus"))
            commands.change_settings(False)
            with open(path) as f:
                self.assertEqual(json.load(f), mine)


if __name__ == "__main__":
    unittest.main()
