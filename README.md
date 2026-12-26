<div align="center">

<img src="docs/icon.png" width="88" alt="">

# Claude Sessions for Pebble

**Check on Claude Code, and answer it, from a Pebble Time, Time 2 or Round 2.**

[Get started](#get-started) · [Watch app](https://apps.repebble.com/a6b5101f816b40cfbd05c926) · [Downloads](https://github.com/BananaAficionado/pebble-claude-sessions/releases/latest) · [Help](https://github.com/BananaAficionado/pebble-claude-sessions/issues)

<img src="docs/demo.gif" width="300" alt="A black Pebble Time 2. A list shows three Claude Code sessions, and one is opened to show its time, tokens and steps. Another session asks to run a command, and it's allowed. A third asks whether to commit, and the suggested answer is sent. Last, a new Claude chat is started by voice.">

<sub>A session's progress, a permission request, a suggested answer, and a new chat by voice. Recorded in the Pebble emulator with made-up sessions.</sub>

</div>

## Get started

You need a Mac that runs [Claude Code](https://claude.com/claude-code), 2.1.355 or later, and [Tailscale](https://tailscale.com) (free) on the Mac and your iPhone.

| | Step by step | Download |
|---|---|---|
| **1. Mac app** | **[Set up the Mac](docs/setup.md#1-the-mac)** | [Apple Silicon](https://github.com/BananaAficionado/pebble-claude-sessions/releases/latest/download/Claude-Sessions-Mac-Apple-Silicon.dmg) |
| **2. Watch app** | **[Put it on the watch](docs/setup.md#2-the-watch)** | [Pebble store](https://apps.repebble.com/a6b5101f816b40cfbd05c926), or [the file](https://github.com/BananaAficionado/pebble-claude-sessions/releases/latest/download/claude-sessions.pbw) |
| **3. Pairing** | **[Pair the phone](docs/setup.md#3-the-phone)** | |

Then, if you like:

- **[Choose who writes the summaries](docs/summaries.md)**: Haiku, a model of your own, or nobody
- **[Open it when Claude needs you](docs/setup.md#open-it-when-claude-needs-you)**, with an iPhone shortcut

> [!TIP]
> The Mac has to be awake for the watch to reach it. The Mac app can keep it from sleeping by itself, but not with the lid closed.

> [!IMPORTANT]
> **The pairing code is a password.** Whoever has it can answer your sessions, and so can anyone holding your paired phone or watch.

## What it does

- **Shows every session** running on the Mac: whether it's working, waiting for you or done, for how long, and at which step.
- **Follows one closely.** Time, tokens, how full the context is, a checklist of its steps, what it's doing right now, a short
  summary, and Claude's full message.
- **Answers permission requests.** Read exactly what Claude wants to do, then Deny, Allow once, or allow it and go on in Auto. The request on the Mac stays open
  too, and the first answer counts.
- **Replies.** Pick one of the answers Claude offers, or dictate your own. Claude's multiple-choice questions work too.
- **Starts new sessions** from your voice: Claude Code in a folder of yours, or a Claude chat that just talks and can search the web. Choose
  the model and effort, or leave them at Opus for Claude Code and Sonnet for a chat.
- **Asks as much as you like.** A new Claude Code session starts in Auto, where a safety check decides instead of you. Choose Accept edits or
  Ask me instead, for each session or for all, and change it [while it runs](docs/setup.md#how-much-claude-asks).
- **Opens a side chat** about a session, even while it's busy. It knows what was said, and adds nothing to the session.
- **Goes incognito** when you want. That session isn't saved on the Mac, and is forgotten when you end it.
- **Shows your usage.** Plan limits, and tokens over the last 5 hours and 7 days.
- **Works by touch or buttons**, in light or dark.

<table><tr>
<td width="50%"><img src="docs/window.png" alt="The Mac app's window: three sessions, one of them asking something, the phone connected, and who writes the summaries"></td>
<td width="50%"><img src="docs/setup.png" alt="The same window during set-up, with six steps and three of them ticked"></td>
</tr><tr><td align="center"><sub>The Mac app, from the menu bar</sub></td><td align="center"><sub>It goes through the set-up with you</sub></td></tr></table>

## How it works

```
Claude Code  ⇄  Claude Sessions on the Mac  ⇄  Pebble app on the iPhone  ⇄  watch
                     └─ Haiku, or a model you choose, for the summaries
```

The Mac app reads the session files Claude Code keeps on the Mac. Two of Claude Code's
[hooks](https://code.claude.com/docs/en/hooks) carry your answers back. The phone reaches the Mac through Tailscale, so nothing needs a
port opened on your router.

## Status

An early version.

| | State |
|---|---|
| Round 2, with an iPhone | Working |
| Time 2 and Time | Tried in the emulator, not yet on real watches |
| Android | Not tried |
| Mac app | New. Built and tested automatically, for Apple Silicon only |
| Windows, Linux, Intel Macs | Not made yet |
| Summaries by Haiku, on a Claude plan | Working |
| Summaries by other models | New. Tested with stand-ins, not yet with real accounts |

What it can't do:

- **Cloud sessions** that don't run on the Mac aren't shown.
- **Your ordinary chats in the Claude app** can't be read or added to, as Claude doesn't let other apps do that. Chats from the watch run
  through Claude Code on the Mac, and show in the Claude app under **Code**, if your account has Remote Control.
- **Some requests** still need an answer at the Mac, when Claude Code's own safety checks insist. The watch says so. In
  an incognito session, those are refused.
- **Sessions started in the Claude app** keep their permissions: only that app can change them.
- **Plan limits** are only as fresh as the watch says: they're what the Claude app last noted. Token counts are for this Mac.
- **An idle background session** may be stopped after about an hour, and then can't be woken from the watch.

## Who can read what

| | |
|---|---|
| **Between watch and Mac** | Encrypted, with a key made on your Mac and shared only by the pairing code. Tailscale encrypts it again |
| **On the home network or the internet** | Nothing listens there. The Mac app answers only through Tailscale and on the Mac itself |
| **Summaries** | A session's latest messages go to whoever writes its summary. What looks like a key or password is taken out first, but that's a guess, not a guarantee. With a model at home, or none, nothing extra leaves |
| **Incognito** | Kept only in memory on the Mac, and no other model summarises it. Anthropic handles it like any other message. [Exactly what that means](docs/security.md#incognito) |
| **Dictation** | Turned into text by Pebble's own service, as in every Pebble app |
| **Allow** | Covers the one request shown, and never adds a rule. The menu opens on Deny |
| **Auto** | Claude works without asking. A second model checks each step first, and can miss things. [More](docs/security.md#how-much-claude-asks) |

[More about privacy and security](docs/security.md)

## Develop

- `src/c`: the watch app. `src/pkjs` and `config.html`: its phone side and settings
- `bridge`: the part that talks to Claude Code, in Python
- `desktop`: the Mac app around it, in Rust with [Tauri](https://tauri.app)
- `store`: the [store listing](store/README.md), icons, banners and pictures

[Building, testing, and running it from a terminal](docs/develop.md)

**To release:** set the same version in `package.json`, `desktop/tauri.conf.json` and `desktop/Cargo.toml`, then push a tag such as `v0.1.0`.

## Licence

[MIT](LICENSE), for this project's own code and pictures.

This is an independent, unofficial project. It isn't made, endorsed or supported by Anthropic, Pebble or Apple. Claude, Claude Code, their
names and logos, the Claude mascot in the store banners, and any other Anthropic property belong to Anthropic. They're used here only to say
what this app works with.
