"""What Claude Code runs. It hands the event to the bridge and passes back what was chosen on the watch.

It must never get in Claude's way: if the bridge isn't running, or anything goes wrong, it says nothing, and Claude Code
carries on as if it weren't there. Only the standard library, so any Python 3 will do.

  PermissionRequest  waits for Allow or Deny. The usual prompt stays open on the computer, and the first answer wins.
  Stop               waits in the background for a reply. Exit code 2 wakes the session and shows Claude the reply.
"""

import json
import os
import select
import socket
import sys
import time

GIVE_UP = 600  # How long a finished session keeps looking for a bridge that has gone away.


def home():
    return os.environ.get("CLAUDE_SESSIONS_HOME") or os.path.expanduser("~/Library/Application Support/claude-sessions")


def ask(payload):
    """The bridge's answer, None if there's none to be had, or False if the bridge went away before answering."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(5)
        s.connect(os.path.join(home(), "hook.sock"))
        s.sendall(json.dumps(payload).encode() + b"\n")
        heard = b""
        while not heard.endswith(b"\n"):
            # Claude Code has gone, so nobody is left to tell.
            if os.getppid() == 1:
                return None
            if not select.select([s], [], [], 5)[0]:
                continue
            more = s.recv(65536)
            if not more:
                return False
            heard += more
        s.sendall(b"ok\n")
        return json.loads(heard)
    except (OSError, ValueError):
        return False
    finally:
        s.close()


def main():
    payload = json.load(sys.stdin)
    # Only what's needed to know it's still the same session if the bridge restarts.
    answer = ask(payload)
    if payload.get("hook_event_name") == "Stop":
        lost = time.monotonic()
        while answer is False and time.monotonic() - lost < GIVE_UP and os.getppid() != 1:
            time.sleep(5)
            tried = time.monotonic()
            answer = ask(payload)
            if time.monotonic() - tried > 30:  # It was back for a while, so this is a new loss.
                lost = time.monotonic()
    if not answer:
        return 0
    if answer.get("reply"):
        sys.stderr.write("The user replied from their Pebble watch: " + answer["reply"] + "\n")
        return 2
    if answer.get("output"):
        print(json.dumps(answer["output"]))
    return 0


def run():
    try:
        code = main()
    except Exception:
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    run()
