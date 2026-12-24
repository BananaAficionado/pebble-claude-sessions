"""Turns the bridge into a program that needs no Python, in desktop/bridge/, for the app to carry.

    uv pip install -r bridge/requirements.txt pyinstaller==6.22.3
    python desktop/freeze.py
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "bridge"
# Claude Code starts one of these for every finished turn, and it may wait for hours, so a hook loads nothing else.
START = """import sys
if sys.argv[1:] == ["hook"]:
    from claude_sessions import hook
    hook.run()
import os
os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")  # macOS's own, as there's no Python here to bring any.
from claude_sessions.__main__ import main
main()
"""

with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    (work / "start.py").write_text(START)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--name", "claude-sessions-bridge", "--console",
        "--paths", str(SOURCE), "--specpath", str(work), "--workpath", str(work / "work"), "--distpath", str(work / "dist"),
        "--collect-submodules", "claude_sessions", "--hidden-import", "_cffi_backend",
        "--exclude-module", "tkinter", str(work / "start.py")], check=True)
    out = HERE / "bridge"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(work / "dist" / "claude-sessions-bridge", out, symlinks=True)
print("Made", out)
