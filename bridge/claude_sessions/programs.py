"""Claude Code itself, for writing summaries and starting sessions."""

import functools
import glob
import os
import shutil
import subprocess


@functools.cache
def search_path():
    """The PATH your terminal has, so the same programs are found. An app started from the Dock is given a much shorter one."""
    try:
        r = subprocess.run([os.environ.get("SHELL") or "/bin/zsh", "-lc", 'printf "%s" "$PATH"'], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
        return r.stdout.strip().splitlines()[-1]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return os.environ.get("PATH", "/usr/bin:/bin")


def claude_program():
    """An installed Claude Code, or the newest one inside the desktop app."""
    chosen = os.environ.get("CLAUDE_SESSIONS_CLAUDE")
    if chosen:
        return chosen
    for path in (os.path.expanduser("~/.local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
        if os.access(path, os.X_OK):
            return path
    elsewhere = shutil.which("claude", path=search_path())
    if elsewhere:
        return elsewhere
    inside = glob.glob(os.path.expanduser("~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude"))
    return max(inside, key=os.path.getmtime) if inside else None


def clean_environment():
    """Without what a surrounding Claude Code may have set, which would change the one started here."""
    kept = {"CLAUDE_CONFIG_DIR", "CLAUDE_SESSIONS_HOME"} | ({"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"} if os.environ.get("CLAUDE_SESSIONS_TEST") else set())
    kept_out = ("CLAUDE", "ANTHROPIC", "_PYI", "DYLD_")
    return {**{k: v for k, v in os.environ.items() if k in kept or not k.startswith(kept_out)}, "PATH": search_path()}


def signed_in():
    """Whether Claude Code can be used from here. The desktop app has a sign-in of its own."""
    program = claude_program()
    return bool(program) and subprocess.run([program, "auth", "status"], env=clean_environment(), capture_output=True).returncode == 0
