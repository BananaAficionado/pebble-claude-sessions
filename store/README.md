# The Pebble store listing

`description.txt`, the icons, banners and pictures here are for the [Developer Dashboard](https://developer.repebble.com/guides/appstore-publishing/publishing-an-app/).
**It isn't in the store yet.**

- Name: Claude Sessions. Category: Tools & Utilities.
- Source code: this repository, once it's public. Until then leave the field empty, as the link wouldn't open for anyone.
- App visibility: **Unlisted**, so it isn't in search or categories, but anyone with its link can install it. **Hidden** closes the link too.
- Upload `claude-sessions.pbw` from the latest release.

Make the page in the dashboard. Don't use `pebble publish` for the first one: it always makes an app **Listed**, and live at once, with no
review. Listed apps are also copied to archive.org.

| | Icons | Banner | Pictures, in order |
|---|---|---|---|
| Round 2 | `icon_large.gif`, `icon_small.gif` | `gabbro_banner.png` | `gabbro_0_demo.gif` to `gabbro_4_….png` |
| Time 2 | the same | `emery_banner.png` | `emery_0_demo.gif` to `emery_4_….png` |
| Time | the same | `basalt_banner.png` | `basalt_0_demo.gif` to `basalt_4_….png` |

The demo comes first for each watch. They're all from the emulator, with made-up sessions.

Before it's listed for everyone: make the repository public, as the description and guides link to it, and turn on private vulnerability
reporting in its settings, which `docs/security.md` relies on.
