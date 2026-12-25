"""Sets up the terminal version for real, then lets the Mac app's bridge take over from it.

    python desktop/take_over.py "…/claude-sessions-bridge"

It changes the account's own Claude Code settings and login items, so it only runs on GitHub's computers.
"""

import json
import os
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
OURS = HOME + "/Library/Application Support/claude-sessions"
AGENT = HOME + "/Library/LaunchAgents/local.claude-sessions.plist"
SETTINGS = HOME + "/.claude/settings.json"

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("Only on GitHub's computers. It would replace your own set-up.")


def read(path):
    with open(path) as f:
        return json.load(f)


def service():
    return subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/local.claude-sessions"], capture_output=True).returncode == 0


def start():
    app = subprocess.Popen([os.path.abspath(sys.argv[1]), "app"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert json.loads(app.stdout.readline())["ready"]

    def ask(do):
        app.stdin.write(json.dumps({"id": 1, "do": do}) + "\n")
        app.stdin.flush()
        said = json.loads(app.stdout.readline())
        assert "ok" in said, said
        return said["ok"]
    return app, ask


os.makedirs(HOME + "/.claude", exist_ok=True)
mine = {"model": "opus"}
with open(SETTINGS, "w") as f:
    json.dump(mine, f)
bridge = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bridge")
subprocess.run([sys.executable, "-m", "claude_sessions", "install"], cwd=bridge, check=True)
for _ in range(40):
    if os.path.exists(OURS + "/hook.sock"):
        break
    time.sleep(0.25)
key = read(OURS + "/config.json")["key"]
assert service() and os.path.exists(AGENT), "The terminal version isn't running"
print("OK: the terminal version runs")

app, ask = start()
now = ask("state")
assert now["terminal"] and not now["on"], now
ask("on")
now = ask("state")
assert now["on"] and now["connected"] and not now["terminal"], now
assert not service() and not os.path.exists(AGENT), "The terminal version is still there"
assert read(OURS + "/config.json")["key"] == key, "The phone would have to be paired again"
hooks = read(SETTINGS)["hooks"]
assert all(len(groups) == 1 and "hook.sh" in json.dumps(groups) for groups in hooks.values()), hooks
print("OK: the app took over, and the phone stays paired")

ask("off")
assert read(SETTINGS) == mine and read(SETTINGS + ".before-claude-sessions") == mine
print("OK: turned off, and Claude Code's settings are as they were")
