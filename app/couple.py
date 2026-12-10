"""
Kitsune & Fodyum: the fox and the gray wolf in love, three original 32x32 loops for the Models gallery.
hug: side by side, a heart beating above them; kiss: they come together and a heart bursts; names: their names
scroll under them.
"""
from __future__ import annotations

import math

from PIL import Image

from . import characters

S = 32
PINK, HI, BLUSH = (255, 70, 120), (255, 210, 225), (255, 120, 150)
FOX_C, WOLF_C = (255, 140, 50), (190, 195, 210)
BIG = [".XX...XX.", "XXXX.XXXX", "XXXXXXXXX", "XXXXXXXXX", ".XXXXXXX.", "..XXXXX..", "...XXX...", "....X...."]
MID = [".XX.XX.", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X..."]
SMALL = [".X.X.", "XXXXX", ".XXX.", "..X.."]
TINY = ["X.X", "XXX", ".X."]
FONT = {  # 3x5, just the letters the names need; "*" is a heart
    "K": ["X.X", "X.X", "XX.", "X.X", "X.X"], "I": ["XXX", ".X.", ".X.", ".X.", "XXX"],
    "T": ["XXX", ".X.", ".X.", ".X.", ".X."], "S": [".XX", "X..", ".X.", "..X", "XX."],
    "U": ["X.X", "X.X", "X.X", "X.X", "XXX"], "N": ["XX.", "X.X", "X.X", "X.X", "X.X"],
    "E": ["XXX", "X..", "XX.", "X..", "XXX"], "F": ["XXX", "X..", "XX.", "X..", "X.."],
    "O": [".X.", "X.X", "X.X", "X.X", ".X."], "D": ["XX.", "X.X", "X.X", "X.X", "XX."],
    "Y": ["X.X", "X.X", ".X.", ".X.", ".X."], "M": ["X.X", "XXX", "XXX", "X.X", "X.X"],
    "*": ["...", "X.X", "XXX", "XXX", ".X."], " ": ["..", "..", "..", "..", ".."],
}


def _put(img, x, y, color) -> None:
    if 0 <= x < S and 0 <= y < S:
        img.putpixel((x, y), color)


def _glyph(img, rows, x, y, color, shine: bool = False) -> None:
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch == "X":
                _put(img, x + i, y + j, color)
    if shine:
        _put(img, x + 1, y + 1, HI)


def _head(name: str, happy: bool) -> Image.Image:
    """The 16x16 head, blushing; happy closes the eyes into little arcs."""
    sprite = characters.sprite(name).copy()
    spec = characters.spec_of(name)
    row, left, right = spec["eyes"]
    skin = spec["colors"][spec["skin"]] + (255,)
    dark = spec["colors"][spec["eye"]] + (255,)
    for x0 in (left, right):
        if happy:
            for dx in (0, 1):
                for dy in (0, 1):
                    sprite.putpixel((x0 + dx, row + dy), skin)
            for x, y in ((x0 - 1, row + 1), (x0, row), (x0 + 1, row), (x0 + 2, row + 1)):
                if 0 <= x < 16:
                    sprite.putpixel((x, y), dark)
    for x in (left - 1, right + 2):
        if 0 <= x < 16:
            sprite.putpixel((x, row + 3), BLUSH + (255,))
    return sprite


def _paste(img, sprite, x, y) -> None:
    img.paste(sprite, (x, y), sprite)


def _floating(img, t: int, x0: int, phase: int) -> None:
    y = 28 - ((t * 2 + phase) % 30)
    if y > 2:
        _glyph(img, TINY, x0 + round(math.sin((t + phase) / 2.0)), y, PINK)


def hug(n: int = 16):
    frames = []
    for t in range(n):
        img = Image.new("RGB", (S, S))
        _floating(img, t, 1, 0)
        _floating(img, t, 28, 15)
        happy = t % 8 >= 5
        _paste(img, _head("fox", happy), 1, 14 + (t % 4 == 1))
        _paste(img, _head("wolf", happy), 15, 14 + (t % 4 == 3))
        if t % 4 < 2:
            _glyph(img, BIG, 11, 3, PINK, True)
        else:
            _glyph(img, MID, 12, 4, PINK, True)
        frames.append(img)
    return frames, [160] * n


def kiss(n: int = 24):
    frames = []
    for t in range(n):
        img = Image.new("RGB", (S, S))
        k = min(t, 8) / 8 if t < 18 else (n - t) / 6  # 0 apart, 1 together
        together = k >= 1
        _paste(img, _head("wolf", together), round(19 - 5 * k), 15)
        _paste(img, _head("fox", together), round(-3 + 5 * k), 15)
        if together:
            s = t - 8
            if s < 2:
                _glyph(img, SMALL, 14, 8, PINK)
            elif s < 4:
                _glyph(img, MID, 13, 6, PINK, True)
            else:
                _glyph(img, BIG, 12, 4 - s % 2, PINK, True)
                for i, (bx, by) in enumerate(((5, 6), (24, 4), (3, 1), (27, 9))):
                    if (s + i) % 3:
                        _glyph(img, TINY, bx, by - s % 4, PINK)
        frames.append(img)
    return frames, [110] * n


def _strip(first: str, second: str) -> list:
    cols = []
    for word, color in ((first, FOX_C), (" ", None), ("*", PINK), (" ", None), (second, WOLF_C), ("   ", None)):
        for ch in word:
            rows = FONT[ch]
            for i in range(len(rows[1])):
                cols.append([color if rows[j][i:i + 1] == "X" else None for j in range(5)])
            cols.append([None] * 5)
    return cols


def names():
    cols = _strip("KITSUNE", "FODYUM")
    frames = []
    for t in range(len(cols)):
        img = Image.new("RGB", (S, S))
        happy = (t // 6) % 5 == 4
        _paste(img, _head("fox", happy), 0, 3 + (t // 4) % 2)
        _paste(img, _head("wolf", happy), 16, 3 + (t // 4 + 1) % 2)
        if (t // 3) % 2:
            _glyph(img, SMALL, 14, 0, PINK)
        else:
            _glyph(img, TINY, 15, 0, PINK)
        for x in range(S):
            for j, color in enumerate(cols[(t + x) % len(cols)]):
                if color:
                    _put(img, x, 23 + j, color)
        frames.append(img)
    return frames, [90] * len(frames)
