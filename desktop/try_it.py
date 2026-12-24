"""Starts the built app with a folder of its own, and checks that it serves the phone and cleans up after itself.

    python desktop/try_it.py "…/Claude Sessions.app/Contents/MacOS/claude-sessions" [PICTURES]

With a folder for PICTURES it saves what's on the screen, so only do that on a computer with nothing private on it.
"""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def until(what, true, seconds=40):
    end = time.time() + seconds
    while not true():
        if time.time() > end:
            sys.exit("Gave up waiting: " + what)
        time.sleep(0.25)
    print("OK:", what)


def answers(port):
    """The bridge refuses anything that isn't sealed with its key, which is how it's known to be there."""
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/" % port, b"hello"), timeout=3)
    except urllib.error.HTTPError as e:
        return 400 <= e.code < 500
    except OSError:
        return False
    return True


def picture(folder, name):
    os.makedirs(folder, exist_ok=True)
    subprocess.run(["screencapture", "-x", os.path.join(folder, name + ".png")], timeout=60)


program, pictures = os.path.abspath(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
for on in (False, True):
    with tempfile.TemporaryDirectory(dir="/private/tmp") as home, socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with open(home + "/config.json", "w") as f:
            json.dump({"key": secrets.token_hex(32), "port": port, "addresses": ["127.0.0.1"], "summaries": {"by": "off"}, "app": on}, f)
        child = subprocess.Popen([program], env={**os.environ, "CLAUDE_SESSIONS_HOME": home, "CLAUDE_CONFIG_DIR": home + "/claude"})
        bridge = lambda: subprocess.run(["pgrep", "-P", str(child.pid), "-f", "claude-sessions-bridge"], capture_output=True, text=True).stdout.split()
        until("the app starts its bridge", bridge)
        if on:
            until("the phone's port answers", lambda: answers(port))
        time.sleep(6)
        assert child.poll() is None, "The app stopped"
        assert answers(port) == on, "It should only answer once it's turned on"
        assert not os.path.exists(home + "/claude/settings.json"), "It changed Claude Code's settings by itself"
        if pictures:
            picture(pictures, "on" if on else "setup")
        first = bridge()
        subprocess.run(["kill", *first])
        until("it starts its bridge again if that stops", lambda: bridge() and bridge() != first)
        last = bridge()[0]
        child.kill()
        child.wait()
        until("the bridge stops, even when the app crashes", lambda: subprocess.run(["ps", "-p", last], capture_output=True).returncode != 0)
