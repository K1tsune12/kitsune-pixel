"""Built-in art: the fox mascot (also the app icon) and a couple of starter animations for an empty library."""
from __future__ import annotations

import io
import math

from PIL import Image

FOX = [  # tall ears, a darker brow, amber eyes, white cheeks flaring out and a V muzzle down to the nose
    ".O............O.",
    ".OO..........OO.",
    ".OPO........OPO.",
    ".OPPO......OPPO.",
    ".OPPOOOSSOOOPPO.",
    ".OOOOOOSSOOOOOO.",
    ".OOOOOOOOOOOOOO.",
    ".OOYKOOOOOOKYOO.",
    "WOOYKOOOOOOKYOOW",
    "WWOOOOOOOOOOOOWW",
    "WWWWOOOOOOOOWWWW",
    ".WWWWWOOOOWWWWW.",
    "..WWWWWOOWWWWW..",
    "....WWWWWWWW....",
    "......WKKW......",
    ".......WW.......",
]
FOX_COLORS = {"O": (255, 120, 30), "S": (215, 85, 15), "P": (255, 205, 170), "W": (255, 240, 225),
              "K": (24, 12, 12), "Y": (255, 190, 40)}


# the first, simpler fox shape: the gamer screen keeps it, its headset was drawn for this head. Same details as
# the others: the darker mark on the forehead, amber eyes, cream ear insides.
FOX_CLASSIC = [
    "................",
    ".O............O.",
    ".OO..........OO.",
    ".OPO........OPO.",
    ".OPPOOOSSOOOPPO.",
    ".OOOOOOSSOOOOOO.",
    "OOOOOOOOOOOOOOOO",
    "OOOYKOOOOOOKYOOO",
    "OOOYKOOOOOOKYOOO",
    "WOOOOOOOOOOOOOOW",
    "WWOOOOOOOOOOOOWW",
    ".WWWOOOOOOOOWWW.",
    "..WWWWWKKWWWWW..",
    "...WWWWWWWWWW...",
    ".....WWWWWW.....",
    "................",
]
FOX_CLASSIC_COLORS = FOX_COLORS


def blink_rows(rows: list[str], classic: bool = False) -> list[str]:
    """The fox's rows with its eyes closed into a line."""
    rows = list(rows)
    if classic:
        rows[7] = "OOOOOOOOOOOOOOOO"
        rows[8] = "OOKKKOOOOOOKKKOO"
    else:
        rows[7] = ".OOOOOOOOOOOOOO."
        rows[8] = "WOKKKOOOOOOKKKOW"
    return rows


def fox_frame(blink: bool = False, transparent: bool = False, classic: bool = False) -> Image.Image:
    rows, colors = (FOX_CLASSIC, FOX_CLASSIC_COLORS) if classic else (FOX, FOX_COLORS)
    if blink:
        rows = blink_rows(rows, classic)
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0 if transparent else 255))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in colors:
                img.putpixel((x, y), colors[ch] + (255,))
    return img


def _gif(frames: list[Image.Image], durations: list[int]) -> bytes:
    buffer = io.BytesIO()
    frames = [frame.convert("RGB") for frame in frames]
    frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=0,
                   disposal=2, optimize=False)
    return buffer.getvalue()


def fox_gif() -> bytes:
    open_, shut = fox_frame(), fox_frame(blink=True)
    return _gif([open_, shut, open_, shut], [1600, 140, 380, 140])


def plasma_gif(size: int = 64, frames: int = 36) -> bytes:
    images = []
    for t in range(frames):
        phase = t / frames * 2 * math.pi
        img = Image.new("RGB", (size, size))
        pixels = img.load()
        for y in range(size):
            for x in range(size):
                u, v = x / size * 6, y / size * 6
                value = (math.sin(u + phase) + math.sin(v * 0.8 - phase) + math.sin((u + v) * 0.6 + phase)
                         + math.sin(math.hypot(u - 3, v - 3) * 1.4 - 2 * phase)) / 4
                hue = (value + 1) / 2
                pixels[x, y] = _hsv(hue + t / frames, 0.85, 0.9)
        images.append(img)
    return _gif(images, [70] * frames)


def heart_gif() -> bytes:
    shape = [
        "................",
        "................",
        "...RRR....RRR...",
        "..RRRRR..RRRRR..",
        ".RRHRRRRRRRRRRR.",
        ".RHHRRRRRRRRRRR.",
        ".RRRRRRRRRRRRRR.",
        ".RRRRRRRRRRRRRR.",
        "..RRRRRRRRRRRR..",
        "...RRRRRRRRRR...",
        "....RRRRRRRR....",
        ".....RRRRRR.....",
        "......RRRR......",
        ".......RR.......",
        "................",
        "................",
    ]
    base = Image.new("RGB", (16, 16))
    for y, row in enumerate(shape):
        for x, ch in enumerate(row):
            if ch == "R":
                base.putpixel((x, y), (235, 40, 90))
            elif ch == "H":
                base.putpixel((x, y), (255, 190, 210))
    frames, durations = [], []
    for scale, ms in ((1.0, 420), (1.12, 90), (1.0, 110), (1.18, 90), (1.0, 500)):
        side = round(64 * scale)
        big = base.resize((side, side), Image.Resampling.NEAREST)
        canvas = Image.new("RGB", (64, 64))
        canvas.paste(big, ((64 - side) // 2, (64 - side) // 2))
        frames.append(canvas)
        durations.append(ms)
    return _gif(frames, durations)


def _hsv(h: float, s: float, v: float) -> tuple[int, int, int]:
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return round(r * 255), round(g * 255), round(b * 255)


STARTERS = (
    ("Raposinha.gif", fox_gif),
    ("Plasma.gif", plasma_gif),
    ("Coração.gif", heart_gif),
)


def app_icon(path: str) -> None:
    """Writes the fox as a multi-size .ico with hard pixel edges."""
    fox = fox_frame(transparent=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big = fox.resize((256, 256), Image.Resampling.NEAREST)
    big.save(path, format="ICO", sizes=[(size, size) for size in sizes])
