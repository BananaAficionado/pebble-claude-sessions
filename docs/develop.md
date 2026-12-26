# Building, testing, and running it from a terminal

The watch app needs the [Pebble SDK](https://developer.repebble.com/sdk/), 4.44 or later. The Mac app needs Rust and Node.js.
The bridge needs Python 3.13.

## Without the Mac app

    uv venv bridge/.venv
    uv pip install --python bridge/.venv/bin/python -r bridge/requirements.txt
    cd bridge
    .venv/bin/python -m claude_sessions hooks       # shows what would be added, and changes nothing
    .venv/bin/python -m claude_sessions install     # adds the hooks, and starts the bridge at login
    .venv/bin/python -m claude_sessions sign-in     # for summaries on your plan, and for new sessions
    .venv/bin/python -m claude_sessions pair        # copies the pairing code

`uninstall` undoes `install`. The Mac app takes over from this when you press Connect, and the phone stays paired.

## The watch app

With the phone's developer connection on:

    pebble build && pebble install --phone PHONE-ADDRESS

## The Mac app

Build the watch app first, as the Mac app carries it, from a folder named `claude-sessions`, which is where the file gets its name.

    pebble build
    uv pip install --python bridge/.venv/bin/python pyinstaller==6.22.3
    bridge/.venv/bin/python desktop/freeze.py       # the bridge, as a program that needs no Python
    cd desktop && npx -y @tauri-apps/cli@2.11.5 build --ci --bundles app,dmg

It's a small Tauri program. It runs the bridge as its child and talks to it over a private pipe, not a port, and the bridge stops when the
app does. The window never receives the pairing code; Copy puts it straight on the clipboard.

## How answers get back

Two hooks do it. `PermissionRequest` carries permission and questions, and `Stop` lets a reply wake a finished session. The prompt on the
Mac stays open too, and the first answer wins. Claude Code's grey suggested prompt isn't stored anywhere, so the suggestions on the watch are
the answers Claude itself offers with a question.

A session's permission mode can only be changed along with a yes, through `updatedPermissions` in that same answer. To make one ask more, sessions
started from the watch have a third hook, `PreToolUse`, in their own `--settings`. `modes.py` explains it. A side chat is `claude -p --resume … --fork-session
--no-session-persistence`, and lives in `incognito.py` with the others that aren't saved.

## Tests

    bridge/.venv/bin/python -m unittest discover -s tests -p 'test_bridge.py'
    bridge/.venv/bin/python -m unittest discover -s tests -p 'test_app.py'       # what the Mac app asks of the bridge
    node tests/phone.js
    python3 desktop/try_it.py "desktop/target/release/bundle/macos/Claude Sessions.app/Contents/MacOS/claude-sessions"
    bridge/.venv/bin/python tests/test_claude.py /path/to/claude    # real Claude Code with a stand-in model, free
    bridge/.venv/bin/python tests/test_chats.py /path/to/claude     # the same, for chats and incognito
    bridge/.venv/bin/python tests/test_modes.py /path/to/claude     # the same, for permissions and side chats

GitHub runs all but the last three for every push, and builds both apps. It also lets the Mac app take over from a real terminal install
(`desktop/take_over.py`), which only runs there, as it changes the account's own settings.

## Pictures

`bridge/.venv/bin/python store/draw.py` draws the animated icon and the banners. It puts the icon and `store/emery_demo.gif`, a
shorter film, into `package.json`, where the Pebble app finds them for an app that isn't from the store. It needs Pillow and a Mac.
