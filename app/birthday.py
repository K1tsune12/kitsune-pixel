"""
The user's birthday: a date (dd/mm) and a name, set once in the settings. On that day the panel throws a surprise
party on its own (see LiveScheduler): the fox and the gray wolf in party hats behind a cake with flickering candles,
confetti falling, then "PARABÉNS" and the name scrolling under them. All drawn here, original, at 32x32.
"""
from __future__ import annotations

import calendar
import datetime as dt
import random
import re
import unicodedata

from PIL import Image

from . import characters

S = 32
DEFAULT = {"date": "", "name": "", "party": True}
NAME_MAX = 16
EVERY_MINUTES = 30  # the party comes back every half hour of the day
PARTY_SECONDS = 60
GREETING = {"pt": "PARABÉNS", "en": "HAPPY BIRTHDAY", "es": "FELIZ CUMPLE"}

CONFETTI = ((255, 70, 120), (255, 200, 40), (80, 200, 255), (120, 230, 120), (190, 120, 255), (255, 255, 255))
CAKE, CAKE_D, CREAM, CREAM_D = (150, 90, 60), (110, 62, 40), (255, 200, 225), (240, 150, 190)
PLATE = (200, 205, 220)
CANDLE = ((80, 200, 255), (255, 200, 40), (120, 230, 120))
FLAME = ((255, 230, 120), (255, 150, 40))
HEART = (255, 70, 120)
HAT = (((255, 70, 120), (255, 200, 40)), ((80, 200, 255), (255, 255, 255)))

FONT = {  # 3x5 capitals and digits; an accent sits on the row above
    "A": [".X.", "X.X", "XXX", "X.X", "X.X"], "B": ["XX.", "X.X", "XX.", "X.X", "XX."],
    "C": [".XX", "X..", "X..", "X..", ".XX"], "D": ["XX.", "X.X", "X.X", "X.X", "XX."],
    "E": ["XXX", "X..", "XX.", "X..", "XXX"], "F": ["XXX", "X..", "XX.", "X..", "X.."],
    "G": [".XX", "X..", "X.X", "X.X", ".XX"], "H": ["X.X", "X.X", "XXX", "X.X", "X.X"],
    "I": ["XXX", ".X.", ".X.", ".X.", "XXX"], "J": ["..X", "..X", "..X", "X.X", ".X."],
    "K": ["X.X", "X.X", "XX.", "X.X", "X.X"], "L": ["X..", "X..", "X..", "X..", "XXX"],
    "M": ["X.X", "XXX", "XXX", "X.X", "X.X"], "N": ["XX.", "X.X", "X.X", "X.X", "X.X"],
    "O": [".X.", "X.X", "X.X", "X.X", ".X."], "P": ["XX.", "X.X", "XX.", "X..", "X.."],
    "Q": [".X.", "X.X", "X.X", "XX.", ".XX"], "R": ["XX.", "X.X", "XX.", "X.X", "X.X"],
    "S": [".XX", "X..", ".X.", "..X", "XX."], "T": ["XXX", ".X.", ".X.", ".X.", ".X."],
    "U": ["X.X", "X.X", "X.X", "X.X", "XXX"], "V": ["X.X", "X.X", "X.X", "X.X", ".X."],
    "W": ["X.X", "X.X", "XXX", "XXX", "X.X"], "X": ["X.X", "X.X", ".X.", "X.X", "X.X"],
    "Y": ["X.X", "X.X", ".X.", ".X.", ".X."], "Z": ["XXX", "..X", ".X.", "X..", "XXX"],
    "0": ["XXX", "X.X", "X.X", "X.X", "XXX"], "1": [".X.", "XX.", ".X.", ".X.", "XXX"],
    "2": ["XX.", "..X", ".X.", "X..", "XXX"], "3": ["XX.", "..X", ".X.", "..X", "XX."],
    "4": ["X.X", "X.X", "XXX", "..X", "..X"], "5": ["XXX", "X..", "XX.", "..X", "XX."],
    "6": [".XX", "X..", "XXX", "X.X", "XXX"], "7": ["XXX", "..X", ".X.", ".X.", ".X."],
    "8": ["XXX", "X.X", "XXX", "X.X", "XXX"], "9": ["XXX", "X.X", "XXX", "..X", "XX."],
    "!": ["X", "X", "X", ".", "X"], "&": [".X.", "X.X", ".X.", "X.X", ".XX"], "-": ["...", "...", "XXX", "...", "..."],
    "*": ["...", "X.X", "XXX", "XXX", ".X."], " ": ["..", "..", "..", "..", ".."],
}


def _date(value) -> str:
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})\s*$", str(value or ""))
    if not m:
        return ""
    day, month = int(m.group(1)), int(m.group(2))
    try:
        dt.date(2024, month, day)  # a leap year, so 29/02 is fine
    except ValueError:
        return ""
    return f"{day:02d}/{month:02d}"


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options if isinstance(options, dict) else {})}
    name = " ".join(str(o.get("name") or "").split())[:NAME_MAX]
    return {"date": _date(o.get("date")), "name": name, "party": bool(o.get("party"))}


def is_today(options: dict, now: dt.datetime) -> bool:
    today = now.strftime("%d/%m")
    if options["date"] == "29/02" and today == "28/02" and not calendar.isleap(now.year):
        return True  # no 29th this year: the party is on the 28th
    return bool(options["date"]) and options["date"] == today


def _letters(text: str) -> list[tuple[str, bool]]:
    """(base letter, has an accent) for each character the font can draw; the rest become spaces."""
    out = []
    for ch in text.upper():
        base = unicodedata.normalize("NFD", ch)
        letter, accent = base[0], len(base) > 1
        out.append((letter, accent) if letter in FONT else (" ", False))
    return out


def _columns(text: str, colors) -> list[list]:
    """The text as columns of 6 pixels (the accent row, then 5), each letter in the next color."""
    cols, i = [], 0
    for letter, accent in _letters(text):
        rows = FONT[letter]
        color = (HEART if letter == "*" else colors[i % len(colors)]) if letter != " " else None
        i += letter != " "
        width = len(rows[0])
        for x in range(width):
            col = [color if accent and x == width // 2 else None]
            col += [color if rows[y][x] == "X" else None for y in range(5)]
            cols.append(col)
        cols.append([None] * 6)
    return cols


def _put(img, x, y, color) -> None:
    if 0 <= x < S and 0 <= y < S:
        img.putpixel((x, y), color)


def _head(img, name: str, x: int, y: int, happy: bool) -> None:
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
            for px, py in ((x0 - 1, row + 1), (x0, row), (x0 + 1, row), (x0 + 2, row + 1)):
                if 0 <= px < 16:
                    sprite.putpixel((px, py), dark)
    img.paste(sprite, (x, y), sprite)


def _hat(img, cx: int, top: int, colors, tilt: int) -> None:
    """A party cone, striped, with a pompom; tilt leans it one pixel."""
    for i in range(6):
        half = i // 2
        for x in range(cx - half, cx + half + 1):
            _put(img, x + (tilt if i < 3 else 0), top + i, colors[(i // 2) % 2])
    _put(img, cx + tilt, top - 1, (255, 255, 255))


def _cake(img, t: int, x0: int = 9, top: int = 22) -> None:
    for y in range(top, top + 7):
        for x in range(x0, x0 + 14):
            _put(img, x, y, CAKE if y < top + 6 else CAKE_D)
    for x in range(x0, x0 + 14):  # cream on top, dripping
        _put(img, x, top, CREAM)
        _put(img, x, top + 1, CREAM if x % 3 else CREAM_D)
        if x % 4 == 1:
            _put(img, x, top + 2, CREAM_D)
    for x in range(x0 + 1, x0 + 13, 3):  # sprinkles
        _put(img, x, top + 4, CONFETTI[(x // 3) % 4])
    for x in range(x0 - 2, x0 + 16):
        _put(img, x, top + 7, PLATE)
    for i, cx in enumerate((x0 + 3, x0 + 7, x0 + 11)):
        for y in range(top - 4, top):
            _put(img, cx, y, CANDLE[i])
        flick = (t + i) % 3
        _put(img, cx, top - 5, FLAME[0])
        _put(img, cx + (flick == 1) - (flick == 2), top - 6, FLAME[1])


def _confetti(img, t: int, seed: int = 12, bottom: int = S) -> None:
    rnd = random.Random(seed)
    for i in range(18):
        x0, speed, phase = rnd.randrange(S), rnd.choice((1, 1, 2)), rnd.randrange(40)
        y = (phase + t * speed) % 40 - 6
        x = x0 + (1 if (t + i) % 6 < 3 else 0)
        if y < bottom:
            _put(img, x, y, CONFETTI[i % len(CONFETTI)])


def frames(name: str = "", lang: str = "pt"):
    """The party loop: a few seconds of cake and dancing, then the greeting and the name scrolling by."""
    out, durations = [], []
    for t in range(24):  # the cake, the candles and the dancing
        img = Image.new("RGB", (S, S))
        _confetti(img, t)
        happy = t % 8 >= 4
        _head(img, "fox", -3, 7 + (t % 4 == 1), happy)
        _head(img, "wolf", 19, 7 + (t % 4 == 3), happy)
        _hat(img, 5, 4 + (t % 4 == 1), HAT[0], (t // 4) % 2)  # between the ears
        _hat(img, 27, 4 + (t % 4 == 3), HAT[1], -((t // 4) % 2))
        _cake(img, t)
        out.append(img)
        durations.append(120)
    text = GREETING.get(lang, GREETING["pt"]) + "!" + (f" {name}" if name else "") + " *  "
    cols = _columns(text, CONFETTI[:5])
    lead = [[None] * 6] * S  # the text comes in from the right edge
    cols = lead + cols
    for t in range(len(cols) - S + 8):
        img = Image.new("RGB", (S, S))
        _confetti(img, t + 24, bottom=21)  # none over the text
        happy = (t // 5) % 4 == 3
        _head(img, "fox", 0, 2 + (t // 3) % 2, happy)
        _head(img, "wolf", 16, 2 + (t // 3 + 1) % 2, happy)
        for x in range(S):
            index = t + x
            if index < len(cols):
                for j, color in enumerate(cols[index]):
                    if color:
                        _put(img, x, 23 + j, color)
        out.append(img)
        durations.append(70)
    return out, durations
