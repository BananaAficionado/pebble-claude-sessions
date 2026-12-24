# Claude Sessions

Check on Claude Code from a Pebble, and answer it. For Pebble Round 2, Time 2 and Time.

- **Sessions:** each one running on the computer, with its state, time and step.
- **One session:** time, tokens, how full the context is, a checklist of its steps, what it's doing now, a short summary, and its full message.
- **Reply:** Claude's own suggested answers, quick replies, or your voice.
- **Permission:** read the exact request, then Deny or Allow once. Claude's questions can be answered too.
- **New session:** say what to do, and choose the model, effort and folder.
- **Usage:** plan limits, tokens, and who writes the summaries.

## How it works

    Claude Code ──hooks──> bridge on the Mac <──Tailscale, encrypted──> Pebble app on the phone <──> watch

The bridge reads the session files Claude Code keeps on the Mac. Two hooks carry answers back: `PermissionRequest` for permission and
questions, and `Stop`, which lets a reply wake a finished session. The prompt on the computer stays open too, and the first answer wins.

## Set up

Needs macOS, Claude Code 2.1.355 or a later version, the Pebble SDK, and Tailscale on the Mac and the phone.

    uv venv bridge/.venv
    uv pip install --python bridge/.venv/bin/python -r bridge/requirements.txt
    cd bridge
    .venv/bin/python -m claude_sessions hooks       # shows what would be added, and changes nothing
    .venv/bin/python -m claude_sessions install     # adds the hooks, and starts the bridge at login
    .venv/bin/python -m claude_sessions sign-in     # for summaries on your plan, and for new sessions
    .venv/bin/python -m claude_sessions pair        # copies the pairing code

Then put the app on the watch, with the phone's developer connection on, and paste the pairing code in its settings in the Pebble app:

    pebble build && pebble install --phone PHONE-ADDRESS

`install` changes `~/.claude/settings.json` and keeps the earlier file beside it. `uninstall` takes the hooks and the bridge out again.
Sessions that were already open may need one message, or a restart, before they can be answered from the watch.

## Summaries

    python -m claude_sessions summaries plan                 # Haiku, on your Claude plan (default)
    python -m claude_sessions summaries api                  # Haiku, through the Claude API
    python -m claude_sessions summaries ollama URL MODEL     # a model of your own
    python -m claude_sessions summaries other URL MODEL      # another provider, with an OpenAI-style address
    python -m claude_sessions summaries off                  # Claude's own recap, or how its message starts

The API needs a sign-in or a key:

    ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

The latest messages of a session go to whoever writes its summary. Text that looks like a key or password is taken out first, but that's a
guess, not a guarantee. With `ollama` at home, nothing leaves your network. Until a summary arrives, or if one can't be made, the watch shows
Claude's own recap or how its message starts.

## New sessions

They run on the Mac, as Claude Code background sessions, and only in folders Claude Code already trusts. The model and effort begin at what
you use most; the app's settings can change that to the last choice, the computer's default, or a fixed one. They ask before doing things
unless you choose otherwise in those settings.

Open one on the Mac with `claude agents`.

## Limits

- Only sessions on this Mac. Cloud sessions that don't run on it aren't shown.
- The Mac has to be awake.
- The Claude iPhone app can't be reached from a Pebble app, and its choice of model can't be read.
- Claude Code's own safety checks, such as for odd file names, can insist on an answer at the computer. The watch says so.
- Plan limits are as old as the watch says: they're what the Claude app last noted. Token counts are for this Mac, counted live.
- Claude Code's grey suggested prompt isn't stored anywhere, so the suggestions are the answers Claude itself offers with a question.
- An idle background session may be stopped after about an hour, and then can't be woken from the watch.

## Security

- The bridge listens on Tailscale and on the Mac itself only, never on the home network or the internet.
- Everything is also encrypted with a key made on first use. **The pairing code contains it, so treat it as a password.** To replace it,
  run `pair --new` and pair the phone again.
- Old messages can't be sent again, and each answer counts once.
- Allow covers the one request shown and never adds a rule. The menu opens on Deny. If a request is too long for the watch, it says how much is missing.
- Anyone holding the paired phone or watch can answer your sessions.
- API keys are kept in the Mac's Keychain.

## Tests

    bridge/.venv/bin/python -m unittest discover -s tests -p 'test_bridge.py'
    node tests/phone.js
    bridge/.venv/bin/python tests/test_claude.py /path/to/claude    # real Claude Code with a stand-in model, free

## Pictures

`bridge/.venv/bin/python store/draw.py` draws the animated icon and the banner. It puts the icon and `store/emery_demo.gif`, filmed in the emulator, into
`package.json`, where the Pebble app finds them for a sideloaded app. It needs Pillow. The Pebble app shows a banner only for store apps.
