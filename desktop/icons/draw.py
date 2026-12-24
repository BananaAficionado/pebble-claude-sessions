"""Draws the app's icons, in the watch app's colours. Then, in desktop/: npx @tauri-apps/cli@2.11.5 icon icons/icon.png"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
CLAY, DEEP, CREAM = (181, 101, 80), (132, 62, 46), (250, 240, 232)
N = 4096


def bubble(d, box, ink, prompt):
    x, y, w = box
    p = lambda a, b: (x + a * w, y + b * w)
    d.rounded_rectangle([*p(0.18, 0.23), *p(0.82, 0.67)], 0.1 * w, fill=ink)
    d.polygon([p(0.29, 0.6), p(0.29, 0.81), p(0.47, 0.66)], fill=ink)
    for line in ([(0.33, 0.35), (0.44, 0.45), (0.33, 0.55)], [(0.52, 0.55), (0.67, 0.55)]):
        points, r = [p(*q) for q in line], prompt[1] * w / 2
        d.line(points, fill=prompt[0], width=round(2 * r), joint="curve")
        for a, b in points:
            d.ellipse([a - r, b - r, a + r, b + r], fill=prompt[0])


# macOS leaves room around an icon, for its shadow.
i = Image.new("RGBA", (N, N))
d = ImageDraw.Draw(i)
edge = N * 100 // 1024
d.rounded_rectangle([edge, edge, N - edge, N - edge], N * 185 / 1024, fill=CLAY)
bubble(d, (edge, edge, N - 2 * edge), CREAM, (DEEP, 0.056))
i.resize((1024, 1024), Image.LANCZOS).save(HERE / "icon.png", optimize=True)

# The menu bar's: one colour, which macOS turns light or dark. It fills the height, so only the bubble is drawn.
mask = Image.new("L", (N, N))
size = N * 1.62
bubble(ImageDraw.Draw(mask), (N / 2 - size / 2, N / 2 - size * 0.52, size), 255, (0, 0.066))
t = Image.new("RGBA", (N, N), (0, 0, 0, 0))
t.putalpha(mask)
t.resize((44, 44), Image.LANCZOS).save(HERE / "tray.png", optimize=True)
