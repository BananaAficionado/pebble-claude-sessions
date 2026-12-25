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
- Sessions started from the watch ask before doing things, unless you choose otherwise in the app's settings, and only run in folders
  Claude Code already trusts.
- The pairing key is in a file only your Mac account can read. The app's window never
  receives it. API keys you enter are kept in the Mac's Keychain.

## What leaves the Mac

- **To your phone and watch:** the names, steps, messages and requests of your sessions, encrypted.
- **To whoever writes the summaries:** a session's latest messages. [Choose who](summaries.md), or nobody.
- **To Pebble:** what you dictate, as in every Pebble app.

Nothing goes to the maker of this app. It has no accounts, analytics or server of its own.

## Found a problem?

Please report it [privately](https://github.com/BananaAficionado/pebble-claude-sessions/security/advisories/new), not in a public issue.
