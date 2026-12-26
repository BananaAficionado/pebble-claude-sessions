# Set up

About 15 minutes. You need:

- a Mac with Apple Silicon and macOS 12 or later, with [Claude Code](https://claude.com/claude-code) 2.1.355 or later
- an iPhone with the Pebble app, and a Pebble Time, Time 2 or Round 2
- [Tailscale](https://tailscale.com/download), free, on both the Mac and the iPhone, signed in to the same account

## 1. The Mac

1. Download [Claude Sessions for the Mac](https://github.com/BananaAficionado/pebble-claude-sessions/releases/latest/download/Claude-Sessions-Mac-Apple-Silicon.dmg)
   and open it.
2. Drag **Claude Sessions** to **Applications**, and open it from there.
3. The first time, macOS says it can't check the app, because it isn't registered with Apple. If you trust where you got it, open
   **System Settings**, **Privacy & Security**, scroll down and choose **Open Anyway**.
4. In its window, press **Connect**.

<img src="setup.png" width="420" alt="The Mac app's window during set-up, with six steps and three of them ticked">

Nothing on the Mac changes until you press Connect. That adds two hooks to Claude Code's settings (`~/.claude/settings.json`), and keeps a
copy of the earlier file beside it. The app then opens at login, and lives in the menu bar.

> [!NOTE]
> Sessions that were already open may need one more message, or a restart, before the watch can answer them.

## 2. The watch

On the iPhone, open [Claude Sessions in the Pebble store](https://apps.repebble.com/a6b5101f816b40cfbd05c926) and install it.

To do it without the store, press **Show the File** in the Mac app, AirDrop it to the iPhone, and open it with the **Pebble** app.

## 3. The phone

1. In the Mac app, press **Copy Pairing Code**. It's a password, so don't share it. With Handoff on, you can paste it straight on the phone.
2. In the Pebble app, open **Claude Sessions**' settings, paste it into **Pairing code**, and tap **Pair**.
3. If the Pebble app asks whether Claude Sessions may reach an address, allow it.
4. Open Claude Sessions on the watch.

## 4. Summaries and new sessions

In the Mac app, press **Sign In** and finish in the browser. This lets Haiku write short summaries, and lets the watch start sessions. Both
use your Claude plan. You can skip it: the watch then shows Claude's own recap, or how its message starts.
[Other choices](summaries.md)

**New session** is at the top of the watch app. There you choose:

- **Session:** Claude Code, which works in a folder that Claude Code already trusts, or a Claude chat, which just talks and can search the web.
- **Model and effort.** Claude Code starts with Opus and a chat with Sonnet, unless you change that in the app's settings on the phone.
- **Permissions**, for Claude Code: [how much it asks](#how-much-claude-asks). It starts with Auto.
- **Incognito:** the session [isn't saved on the Mac](security.md#incognito). To end it, open it, press select and choose **End and forget**.

They run on the Mac. To open one there, run `claude agents`, unless it's incognito. Chats also show in the Claude app on your phone, under
**Code**, if your account has Remote Control.

### How much Claude asks

| On the watch | Claude Code's name | What happens |
|---|---|---|
| **Auto** | `auto` | Claude works without asking you. A second model checks each step, and blocks what looks risky |
| **Accept edits** | `acceptEdits` | It changes files in its folder without asking, and asks before most commands |
| **Ask me** | `manual` | It asks before every edit and most commands |

Auto is also what Claude Code itself starts with. Choose another for all new sessions in the app's settings on the phone, or for one session
when you start it. For a session that's running:

- **When it asks for something**, choose **Allow, then auto**.
- **At any other time**, open it, press select and choose **Permissions**. Asking more starts with the next thing Claude does. Asking less starts
  when you next allow something, as Claude Code takes the change only together with a yes.

Sessions you started in the Claude app can only be changed there. Those you started in a terminal, or from the watch before version 0.3.0, can
be made to ask less from the watch, but not more.

### Side chats

To ask about a session without adding to it, open it, press select and choose **Side chat**. It gets a copy of the conversation so far, even
while the session is working. It can read files and search the web, and can't change anything. It isn't saved: end it with **End and forget**,
or it goes after an hour without a message. Its first message sends the whole conversation again, so one about a long session uses more of
your plan. An incognito session can't have one.

## Open it when Claude needs you

A Pebble app can't start by itself, but an iPhone shortcut can open it. It needs Remote Control turned on for the session, so that the Claude
app sends notifications.

1. In Apple's **Shortcuts**, tap **+**, then **Automation**, then **Notification**.
2. Choose the **Claude** app.
3. Add the action **Launch Watch App on Watch**, from Pebble, and choose **Claude Sessions**.
4. Turn **Automation** on and **Notify** off.

## Updates

In the Mac app, press **Check for Updates**. It only looks when you ask. If there's a new version, download it, and drag it to **Applications**
over the old one. The watch app's updates come from the Pebble store.
If you didn't install it from there, press **Show the File** next to **Watch app** and put the new one on your watch too.

## If something's wrong

If macOS asks whether `claude-sessions-bridge` may accept incoming connections, allow it: that's your phone.

| The watch says | Try |
|---|---|
| Can't reach your computer | Is the Mac awake, with Claude Sessions in its menu bar? Is Tailscale on, on both? |
| Your computer refused the key | Copy the pairing code again in the Mac app, and pair again. Check that the phone's clock is right |
| Claude Code wants this one answered on your computer | Its own safety checks insist on it for that request |
| This session can't be woken yet | Send it one message on the Mac first |
| Claude Code doesn't trust that folder | Open Claude Code in it once, and say you trust it |

## Take it off again

Press **Turn Off** in the Mac app's window first: it takes the two hooks out of Claude Code's settings. Then move the app to the Bin. If you
delete the app first, the hooks stay behind but do nothing.
