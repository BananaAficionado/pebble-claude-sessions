"""Draws the animated icon and the banners, and puts the icon and the demo into package.json for the Pebble app's own list.
It needs Pillow and a Mac's Helvetica Neue. The screens are from the emulator, with made-up sessions."""

import base64
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
CLAY, DEEP, CREAM, DARK = (181, 101, 80), (132, 62, 46), (250, 240, 232), (32, 26, 24)
CLAWD = (215, 119, 87)
BIG = 4  # Everything is drawn this much larger, then shrunk, for smooth edges.


def font(size, bold=False):
    return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=1 if bold else 0)


def shade(w, h):
    """The background: clay, darker towards the bottom right."""
    i = Image.new("RGB", (w, h))
    i.putdata([tuple(round(a + (b - a) * (x / w + y / h) / 2) for a, b in zip(CLAY, DEEP)) for y in range(h) for x in range(w)])
    return i


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def pop(t):
    """Grows a little past full size, then settles."""
    t = min(1, max(0, t)) - 1
    return 1 + 2.7 * t ** 3 + 1.7 * t ** 2


# The icon's story, in milliseconds: the prompt blinks, Claude works, and it's done.
LOOP, FRAME, MORPH, WORK, DONE, BACK = 4000, 40, 1400, 1560, 2600, 3560


def icon_frame(size, ms):
    """One frame, as places in PALETTE. Drawn in three flat colours, so only the edges between them are blended."""
    n = size * BIG
    i = Image.new("RGB", (n, n), CLAY)
    d = ImageDraw.Draw(i)
    d.rounded_rectangle([0.18 * n, 0.23 * n, 0.82 * n, 0.67 * n], 0.1 * n, fill=CREAM)
    d.polygon([(0.29 * n, 0.6 * n), (0.29 * n, 0.81 * n), (0.47 * n, 0.66 * n)], fill=CREAM)

    def stroke(points, middle, grow, width=0.056):
        points = [((middle[0] + (x - middle[0]) * grow) * n, (middle[1] + (y - middle[1]) * grow) * n) for x, y in points]
        w = width * n * grow
        d.line(points, fill=DEEP, width=max(1, round(w)), joint="curve")
        for x, y in points:
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=DEEP)

    middle = (0.5, 0.45)
    shown = 1 - smooth((ms - MORPH) / 160) if ms < WORK else pop((ms - BACK) / 280) if ms >= BACK else 0
    if shown > 0.02:
        stroke([(0.33, 0.35), (0.44, 0.45), (0.33, 0.55)], middle, shown)
        if not (400 <= ms < 700 or 1000 <= ms < 1240):
            stroke([(0.52, 0.55), (0.67, 0.55)], middle, shown)
    if WORK <= ms < DONE:
        grow = min(pop((ms - WORK) / 200), 1 - smooth((ms - DONE + 120) / 120))
        for k in range(3):
            t = ((ms - WORK - 120 - k * 90) % 520) / 300 if ms > WORK + 120 + k * 90 else 1
            y, r = middle[1] - (0.075 * 4 * t * (1 - t) if t < 1 else 0), 0.042 * grow
            x = middle[0] + (k - 1) * 0.145
            d.ellipse([(x - r) * n, (y - r) * n, (x + r) * n, (y + r) * n], fill=DEEP)
    if DONE <= ms < BACK:
        grow = pop((ms - DONE) / 280) if ms < BACK - 140 else 1 - smooth((ms - BACK + 140) / 140)
        if grow > 0.02:
            stroke([(0.37, 0.46), (0.465, 0.55), (0.64, 0.36)], middle, grow, 0.066)

    i = i.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (n, n))
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, n - 1, n - 1], n * 0.22, fill=255)
    flat = i.quantize(palette=PALETTE, dither=Image.Dither.NONE)
    flat.paste(0, mask=mask.resize((size, size), Image.LANCZOS).point(lambda v: 255 if v < 128 else 0))
    return flat


def palette(colours):
    p = Image.new("P", (1, 1))
    p.putpalette([v for c in colours for v in c] + list(colours[-1]) * (256 - len(colours)))
    return p


mix = lambda a, b, n: [tuple(round(x + (y - x) * k / n) for x, y in zip(a, b)) for k in range(n + 1)]
PALETTE = palette([(255, 0, 255)] + mix(CLAY, CREAM, 7) + mix(CREAM, DEEP, 7)[1:])  # The first stands for see-through.


def gif(frames, clear=None):
    """An endless GIF from (picture, milliseconds). Every frame is whole, as the Pebble app on iPhone draws each on its own."""
    merged = []
    for picture, ms in frames:
        if merged and merged[-1][0].tobytes() == picture.tobytes():
            merged[-1][1] += ms
        else:
            merged.append([picture, ms])
    first = merged[0][0]
    bits = max(1, (max(p.getextrema()[1] for p, _ in merged)).bit_length())
    colours = bytes(first.getpalette()[:3 * 2 ** bits]).ljust(3 * 2 ** bits, b"\0")
    size = b"".join(v.to_bytes(2, "little") for v in first.size)
    out = b"GIF89a" + size + bytes([0x80 | 0x70 | bits - 1, 0, 0]) + colours + b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
    for picture, ms in merged:
        flags = 0x04 if clear is None else 0x09
        out += b"\x21\xf9\x04" + bytes([flags]) + round(ms / 10).to_bytes(2, "little") + bytes([clear or 0, 0])
        out += b"\x2c\0\0\0\0" + size + b"\0" + lzw(picture.tobytes(), max(2, bits))
    return out + b"\x3b"


def lzw(data, bits):
    """GIF's own compression."""
    clear = 1 << bits
    out, held, count = bytearray(), 0, 0
    table, width = {bytes([k]): k for k in range(clear)}, bits + 1

    def put(code):
        nonlocal held, count
        held |= code << count
        count += width
        while count >= 8:
            out.append(held & 255)
            held >>= 8
            count -= 8

    put(clear)
    after, run = clear + 2, b""
    for k in range(len(data)):
        longer = run + data[k:k + 1]
        if longer in table:
            run = longer
            continue
        put(table[run])
        if after < 4096:
            table[longer] = after
            after += 1
            if after > 1 << width and width < 12:
                width += 1
        else:
            put(clear)
            table, width, after = {bytes([k]): k for k in range(clear)}, bits + 1, clear + 2
        run = data[k:k + 1]
    put(table[run])
    put(clear + 1)
    if count:
        out.append(held & 255)
    return bytes([bits]) + b"".join(bytes([len(out[k:k + 255])]) + out[k:k + 255] for k in range(0, len(out), 255)) + b"\0"


def icon(size):
    return gif([(icon_frame(size, ms), FRAME) for ms in range(0, LOOP, FRAME)], clear=0)


def mascot(unit):
    """Clawd, Claude Code's mascot, as Claude Code draws it in a terminal. It belongs to Anthropic."""
    rows = [" ▐▛███▜▌ ", "▝▜█████▛▘", "  ▘▘ ▝▝  "]
    parts = {" ": "", "█": "abcd", "▐": "bd", "▌": "ac", "▛": "abc", "▜": "abd", "▝": "b", "▘": "a"}
    i = Image.new("RGBA", (len(rows[0]) * 2 * unit, len(rows) * 4 * unit))
    d = ImageDraw.Draw(i)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            for q in parts[c]:  # Each letter is a quarter, twice as tall as it's wide.
                k = "abcd".index(q)
                left, top = (x * 2 + k % 2) * unit, (y * 4 + k // 2 * 2) * unit
                d.rectangle([left, top, left + unit - 1, top + 2 * unit - 1], fill=CLAWD)
    return i.crop(i.getbbox())


def readme_icon(size):
    """The icon standing still, with smooth corners."""
    n = size * BIG
    i = icon_frame(n, 0).convert("RGB")
    mask = Image.new("L", (n, n))
    ImageDraw.Draw(mask).rounded_rectangle([8, 8, n - 9, n - 9], n * 0.22, fill=255)
    i.putalpha(mask)
    return i.resize((size, size), Image.LANCZOS)


def watch(name, height, rim):
    """A screen in its rim: round for the Round 2, with rounded corners for the others."""
    screen = Image.open(HERE / name).convert("RGB")
    w, h = round(screen.width * height / screen.height), height
    whole, corner = screen.width == screen.height, 8
    n, m = (w + 2 * rim, h + 2 * rim), (w * BIG, h * BIG)
    i = Image.new("RGBA", (n[0] * BIG, n[1] * BIG))
    ImageDraw.Draw(i).rounded_rectangle([0, 0, n[0] * BIG - 1, n[1] * BIG - 1], n[0] * BIG / 2 if whole else 26 * BIG, fill=DARK)
    i = i.resize(n, Image.LANCZOS)
    mask = Image.new("L", m)
    ImageDraw.Draw(mask).rounded_rectangle([4, 4, m[0] - 5, m[1] - 5], m[0] / 2 if whole else corner * BIG, fill=255)
    i.paste(screen.resize((w, h), Image.LANCZOS), (rim, rim), mask.resize((w, h), Image.LANCZOS))
    return i


def banner(name):
    """One for each watch, with its own screens."""
    whole = name == "gabbro"
    i = shade(720, 320).convert("RGBA")
    back, front = (watch(f"{name}_{n}.png", 212 if whole else 206, 10 if whole else 14) for n in ("3_reply", "1_session"))
    i.alpha_composite(back, (350, 14) if whole else (346, 18))
    i.alpha_composite(front, (472, 74) if whole else (690 - front.width, 68))
    d = ImageDraw.Draw(i)
    clawd = mascot(6)
    d.rounded_rectangle([36, 30, 36 + clawd.width + 28, 30 + clawd.height + 22], 14, fill=CREAM)
    i.alpha_composite(clawd, (50, 41))
    d.text((36, 128), "Claude", font=font(44, True), fill="white")
    d.text((36, 172), "Sessions", font=font(44, True), fill="white")
    d.multiline_text((38, 233), "Check on Claude Code,\nand answer it, from\nyour Pebble.", font=font(19), fill=CREAM, spacing=4)
    return i.convert("RGB")


def link(data):
    return "data:image/gif;base64," + base64.b64encode(data).decode()


(HERE / "icon_large.gif").write_bytes(icon(144))
(HERE / "icon_small.gif").write_bytes(icon(80))
readme_icon(256).save(HERE.parent / "docs" / "icon.png", optimize=True)
for name in ("gabbro", "emery", "basalt"):
    banner(name).save(HERE / f"{name}_banner.png", optimize=True)

package = HERE.parent / "package.json"
pictures = {"list": link((HERE / "icon_large.gif").read_bytes()), "screenshot": link((HERE / "emery_demo.gif").read_bytes())}
images = json.dumps(pictures, indent=2).replace("\n", "\n    ")
text = re.sub(r'\n    "images": \{.*?\n    \},', "", package.read_text(), flags=re.S)
text = text.replace('\n    "targetPlatforms"', f'\n    "images": {images},\n    "targetPlatforms"', 1)
json.loads(text)
package.write_text(text)
