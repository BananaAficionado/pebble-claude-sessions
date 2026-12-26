# Privacy and security

**Whoever can use the watch app can answer your sessions**, and an answer can let Claude run a command on your Mac. So:

- Treat the **pairing code** as a password. It holds the key that encrypts everything between phone and Mac. If someone may have seen it,
  press **New Code** in the Mac app, and pair the phone again. The old code stops working.
- Anyone holding your **paired phone or watch** can answer too.

## What protects it

- The Mac app listens only on Tailscale and on the Mac itself, never on the home network or the internet.
- Everything is encrypted and signed with the pairing key, on top of Tailscale. A message that's been recorded can't be sent again, and
  each answer counts once.
- **Allow** covers the one request shown, and never adds a rule. The menu opens on Deny. If a request is too long for the watch, it says
  how much is missing.
- Sessions started from the watch only run in folders Claude Code already trusts. Nothing on the watch can turn Claude Code's checks off.
- The pairing key is in a file only your Mac account can read. The app's window never
  receives it. API keys you enter are kept in the Mac's Keychain.

## What leaves the Mac

- **To your phone and watch:** the names, steps, messages and requests of your sessions, encrypted.
- **To whoever writes the summaries:** a session's latest messages. [Choose who](summaries.md), or nobody.
- **To Pebble:** what you dictate, as in every Pebble app.

Nothing goes to the maker of this app. It has no accounts, analytics or server of its own.

## How much Claude asks

New Claude Code sessions start in Auto, as they do in Claude Code itself. Claude then runs commands and changes files without asking you. A
second model checks each step first and blocks what looks risky, but it can miss things. If you'd rather see each step, choose **Ask me** in
the app's settings on the phone. Up to version 0.2.0 that was the default.

Anyone who has your paired watch, or the pairing code, can change this as you can.

A session started from the watch runs a small check on your Mac before each tool. It does nothing until you choose to be asked more, and then
makes Claude ask from its next step.

## Side chats

A side chat is a copy of a session, kept only in memory as an incognito one is. It can read files and search the web, but has no tools to change
anything. The session it's about keeps its own transcript as it was, and never hears of it.

## Incognito

An incognito session, started from the watch, leaves less behind:

- Claude Code is told to save no transcript, prompt history, memory or copies of files, and the conversation is only in the Mac app's
  memory. It's gone when you choose **End and forget**, after an hour without a message, or when the Mac app quits.
- No other model sees it, so it has no written summary.
- It isn't in the Claude app, and can't be reopened.

What it doesn't change: your messages still go to Anthropic, under the same terms as the rest of your Claude account, and count towards your
plan. Pebble still turns your voice into text. Files that Claude Code changes stay changed, and hooks or MCP servers you've added to Claude
Code still run. It isn't the same thing as the Claude app's own incognito chats.

## Chats

A chat started from the watch can search the web, and nothing else: it can't run commands, open files or read your Claude Code
instructions. Unless it's incognito, it's saved like any Claude Code session, and Remote Control shows it in the Claude app.

## Found a problem?

Please report it [privately](https://github.com/BananaAficionado/pebble-claude-sessions/security/advisories/new), not in a public issue.
