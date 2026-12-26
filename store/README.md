# The Pebble store listing

`description.txt`, the icons, banners and pictures here are for the [Developer Dashboard](https://developer.repebble.com/guides/appstore-publishing/publishing-an-app/).
There's no review: changes are live at once.

- Name: Claude Sessions. Category: Tools & Utilities.
- Source code: https://github.com/BananaAficionado/pebble-claude-sessions
- It's [in the store](https://apps.repebble.com/a6b5101f816b40cfbd05c926) as **Listed**, since 25 December 2026. Listed apps are also copied to archive.org. **Unlisted** or **Hidden** can be
  chosen in the dashboard.
- Banners can only be added in the dashboard: open the app, then Edit.

For later versions, with `claude-sessions.pbw` from the latest release:

    pebble publish --pbw claude-sessions.pbw --non-interactive --no-gif-all-platforms --is-published --release-notes "…"

If the pictures changed, add `--replace-screenshots --screenshots store/gabbro_[0-4]_* store/emery_[0-4]_* store/basalt_[0-4]_*`.

To change only the text or icons: `pebble app-update --description "$(cat store/description.txt)"`

| | Icons | Banner | Pictures, in order |
|---|---|---|---|
| Round 2 | `icon_large.gif`, `icon_small.gif` | `gabbro_banner.png` | `gabbro_0_demo.gif` to `gabbro_4_….png` |
| Time 2 | the same | `emery_banner.png` | `emery_0_demo.gif` to `emery_4_….png` |
| Time | the same | `basalt_banner.png` | `basalt_0_demo.gif` to `basalt_4_….png` |

The demo comes first for each watch. They're all from the emulator, with made-up sessions.

The mascot in the banners is Anthropic's, as `description.txt` says. If Anthropic or the store asks for it to go, take `mascot` out of
`draw.py` and draw the banners again.
