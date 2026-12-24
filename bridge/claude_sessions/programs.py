"""Claude Code itself, for writing summaries and starting sessions."""

import glob
import os
import subprocess


def claude_program():
    """An installed Claude Code, or the newest one inside the desktop app."""
    chosen = os.environ.get("CLAUDE_SESSIONS_CLAUDE")
    if chosen:
        return chosen
    for path in (os.path.expanduser("~/.local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
        if os.access(path, os.X_OK):
            return path
    inside = glob.glob(os.path.expanduser("~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude"))
    return max(inside, key=os.path.getmtime) if inside else None


def clean_environment():
    """Without what a surrounding Claude Code may have set, which would change the one started here."""
    kept = {"CLAUDE_CONFIG_DIR", "CLAUDE_SESSIONS_HOME"} | ({"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"} if os.environ.get("CLAUDE_SESSIONS_TEST") else set())
    return {k: v for k, v in os.environ.items() if k in kept or not k.startswith(("CLAUDE", "ANTHROPIC"))}


def signed_in():
    """Whether Claude Code can be used from here. The desktop app has a sign-in of its own."""
    program = claude_program()
    return bool(program) and subprocess.run([program, "auth", "status"], env=clean_environment(), capture_output=True).returncode == 0
