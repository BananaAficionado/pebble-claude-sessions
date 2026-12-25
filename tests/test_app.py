"""The bridge as the Mac app runs it: asked for things through a pipe, with folders of its own.

  bridge/.venv/bin/python -m unittest discover -s tests -p 'test_app.py'

To test the program inside the app instead, name it: CLAUDE_SESSIONS_PROGRAM="…/claude-sessions-bridge"
"""

import http.server
import json
import os
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bridge"), os.path.join(ROOT, "tests")]
from phone import Phone  # noqa: E402

PROGRAM = os.environ.get("CLAUDE_SESSIONS_PROGRAM")
MINE = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}


class Release(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"tag_name": "v0.10.0"}')

    def log_message(self, *_):
        pass


class App(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir="/private/tmp" if sys.platform == "darwin" else None)  # A socket's path has to be short.
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for name in ("home", "claude", "bin"):
            os.mkdir(f"{self.folder}/{name}")
        self.write("bin/pbcopy", f"#!/bin/sh\ncat > '{self.folder}/copied'\n")
        self.write("bin/claude", "#!/bin/sh\n[ \"$1 $2\" = 'auth status' ] && exit 1\nexit 0\n")
        for name in ("pbcopy", "claude"):
            os.chmod(f"{self.folder}/bin/{name}", 0o700)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.write("home/config.json", json.dumps({"key": "ab" * 32, "port": self.port, "addresses": ["127.0.0.1"], "summaries": {"by": "off"}}))
        self.write("claude/settings.json", json.dumps(MINE))
        self.env = {**os.environ, "CLAUDE_SESSIONS_HOME": self.folder + "/home", "CLAUDE_CONFIG_DIR": self.folder + "/claude",
                    "CLAUDE_SESSIONS_CLAUDE": self.folder + "/bin/claude", "PATH": f"{self.folder}/bin:{os.environ['PATH']}", "PYTHONPATH": ROOT + "/bridge"}
        self.number = 0
        self.start()
        self.addCleanup(self.stop)

    def write(self, name, text):
        with open(f"{self.folder}/{name}", "w") as f:
            f.write(text)

    def read(self, name):
        with open(f"{self.folder}/{name}") as f:
            return f.read()

    def program(self, *given):
        return [PROGRAM, *given] if PROGRAM else [sys.executable, "-m", "claude_sessions", *given]

    def start(self):
        self.child = subprocess.Popen(self.program("app"), env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertEqual(json.loads(self.child.stdout.readline()), {"ready": True, "error": ""})

    def stop(self):
        self.child.stdin.close()
        self.child.wait(10)
        self.child.stdout.close()

    def ask(self, do, **more):
        self.number += 1
        self.child.stdin.write(json.dumps({"id": self.number, "do": do, **more}) + "\n")
        self.child.stdin.flush()
        said = json.loads(self.child.stdout.readline())
        self.assertEqual(said["id"], self.number)
        return said

    def phone(self, key="ab" * 32):
        phone = Phone(f"http://127.0.0.1:{self.port}", key)
        end = time.time() + 5
        while not phone.up() and time.time() < end:
            time.sleep(0.05)
        return phone

    def test_nothing_changes_until_it_is_turned_on(self):
        now = self.ask("state")["ok"]
        self.assertEqual((now["on"], now["connected"], now["paired"]), (False, False, False))
        self.assertEqual(json.loads(self.read("claude/settings.json")), MINE)
        self.assertFalse(os.path.exists(self.folder + "/home/hook.sock"))

    def test_on_pair_and_off_again(self):
        self.assertIn("ok", self.ask("on"))
        now = self.ask("state")["ok"]
        self.assertEqual((now["on"], now["connected"], now["paired"], now["near"]), (True, True, False, False))
        self.assertEqual(len(json.loads(self.read("claude/settings.json"))["hooks"]["Stop"]), 2)

        self.assertIn("ok", self.ask("pair"))
        address, key = self.read("copied").split("#")
        self.assertEqual(address, f"127.0.0.1:{self.port}")
        self.phone(key).ask({"op": "state"})
        now = self.ask("state")["ok"]
        self.assertEqual((now["paired"], now["near"]), (True, True))

        self.assertIn("ok", self.ask("new_code"))
        with self.assertRaises(urllib.error.HTTPError):
            self.phone(key).ask({"op": "state"})
        self.assertFalse(self.ask("state")["ok"]["paired"])
        new = self.read("copied").split("#")[1]
        self.phone(new).ask({"op": "state"})

        # It carries on by itself the next time the app opens.
        self.stop()
        self.start()
        self.phone(new).ask({"op": "state"})

        self.assertIn("ok", self.ask("off"))
        self.assertEqual(self.child.wait(10), 0)
        self.assertEqual(json.loads(self.read("claude/settings.json")), MINE)
        self.child.stdin.close()
        self.child.stdout.close()
        self.start()
        self.assertFalse(self.ask("state")["ok"]["on"])

    def test_it_waits_for_an_old_copy_and_carries_on_later(self):
        old = subprocess.Popen([sys.executable, "-m", "claude_sessions", "run"], env=self.env)
        self.phone()
        self.assertIn("Another copy", self.ask("on")["error"])
        self.assertFalse(self.ask("state")["ok"]["on"])
        old.terminate()
        old.wait(10)
        self.stop()
        self.start()
        self.assertTrue(self.ask("state")["ok"]["connected"])

    def test_a_code_is_never_in_an_answer_or_an_error(self):
        said = json.dumps([self.ask(do) for do in ("on", "state", "pair", "new_code", "state")])
        key = json.loads(self.read("home/config.json"))["key"]
        self.assertNotIn(key, said)
        self.assertNotIn("ab" * 32, said)

    def test_broken_settings_are_left_alone(self):
        self.write("claude/settings.json", "{ oops")
        self.assertIn("mistake", self.ask("on")["error"])
        self.assertEqual(self.read("claude/settings.json"), "{ oops")
        self.assertFalse(self.ask("state")["ok"]["on"])

    def test_summaries_are_only_changed_to_what_works(self):
        self.assertIn("https", self.ask("summaries", by="other", url="http://example.com/v1", model="m")["error"])
        self.assertIn("reached", self.ask("summaries", by="ollama", url="http://127.0.0.1:9", model="m")["error"])
        self.assertEqual(json.loads(self.read("home/config.json"))["summaries"], {"by": "off"})
        self.assertIn("ok", self.ask("summaries", by="off"))

    def test_the_copy_of_the_settings_is_from_before(self):
        self.ask("on")
        self.ask("on")
        self.assertEqual(json.loads(self.read("claude/settings.json.before-claude-sessions")), MINE)

    def test_it_says_when_there_is_something_newer(self):
        # Not an HTTPServer, which looks up this Mac's name, so macOS asks about finding devices.
        with socketserver.TCPServer(("127.0.0.1", 0), Release) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.stop()
            self.env["CLAUDE_SESSIONS_RELEASES"] = f"http://127.0.0.1:{server.server_address[1]}/"
            self.start()
            self.assertEqual([self.ask("updates", version=v)["ok"]["newer"] for v in ("0.1.0", "0.9.9", "0.10.0", "1.0.0")], ["0.10.0", "0.10.0", "", ""])
            server.shutdown()
        self.assertIn("Couldn't check", self.ask("updates", version="0.1.0")["error"])

    def test_https_works(self):
        """The Python inside the app doesn't come with a list of who to trust. This one needs the internet."""
        self.stop()
        self.env["CLAUDE_SESSIONS_RELEASES"] = "https://api.github.com/repos/cli/cli/releases/latest"
        self.start()
        said = self.ask("updates", version="0.1.0")
        self.assertRegex(said.get("ok", {}).get("newer", str(said)), r"^\d+\.\d+\.\d+$")

    def test_the_hook_does_its_job_and_keeps_quiet_without_the_app(self):
        self.ask("on")
        script = self.folder + "/home/hook.sh"
        event = json.dumps({"session_id": "s", "hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "/w"})
        if PROGRAM:
            with subprocess.Popen(["/bin/sh", script], env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as hook:
                hook.stdin.write(event)
                hook.stdin.close()
                phone, asks = self.phone(), []
                end = time.time() + 10
                while not asks and time.time() < end:
                    asks = phone.ask({"op": "state"})["asks"]
                phone.ask({"op": "decide", "id": asks[0]["id"], "allow": True, "nonce": "1"})
                self.assertIn('"allow"', hook.stdout.read())
        self.write("home/hook.sh", self.read("home/hook.sh").replace("[ -x ", "[ -x /gone"))
        r = subprocess.run(["/bin/sh", script], env=self.env, input=event, capture_output=True, text=True, timeout=5)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
