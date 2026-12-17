"""
Screens the app draws itself, with the fox: a clock, the weather and a countdown. Everything is laid out on a 32x32
canvas and scaled to the panel, then encoded like any other GIF (same palette rules, same LED correction).

The clock and the weather need the app running, because a GIF cannot know the time: the app sends a fresh one every
minute (clock) or every 15 minutes (weather). The countdown is one GIF that holds the whole countdown, so it keeps
going with the PC off.
"""
from __future__ import annotations

import base64
import datetime as dt
import math

from PIL import Image

from . import characters, convert, moon, night, samples, weather

BASE = 32

BIG = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
}
SMALL = {
    "0": ["111", "101", "101", "101", "111"], "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"], "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"], "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"], "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"], "9": ["111", "101", "111", "001", "111"],
    "/": ["001", "001", "010", "100", "100"],
}
DEGREE = ["010", "101", "010"]

White = (255, 255, 255)


# ---------- drawing helpers ----------

def _canvas() -> Image.Image:
    return Image.new("RGB", (BASE, BASE), (0, 0, 0))


def _put(img: Image.Image, x: int, y: int, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), tuple(int(c) for c in color))


def _glyph(img: Image.Image, rows: list[str], x: int, y: int, color) -> None:
    for ry, row in enumerate(rows):
        for rx, bit in enumerate(row):
            if bit == "1":
                _put(img, x + rx, y + ry, color)


def _text_width(text: str, font: dict, gap: int = 1) -> int:
    return sum(len(font[ch][0]) + gap for ch in text) - gap if text else 0


def _text(img: Image.Image, text: str, font: dict, x: int, y: int, color, gap: int = 1) -> None:
    for ch in text:
        _glyph(img, font[ch], x, y, color)
        x += len(font[ch][0]) + gap


def _fox(img: Image.Image, x: int, y: int, blink: bool = False, classic: bool = False) -> None:
    sprite = samples.fox_frame(blink=blink, transparent=True, classic=classic)
    img.paste(sprite.convert("RGB"), (x, y), sprite)


def _dim(color, factor: float):
    return tuple(round(c * factor) for c in color)


def _time_digits(img: Image.Image, digits: str, y: int, color, colon: bool, suffix: str | None = None) -> None:
    """Four big digits with a colon in the middle, centered (25 px wide). suffix: "A" or "P" for a 12 hour clock:
    like an old digital watch, a small dot at the top right means PM and nothing means AM."""
    x0 = (BASE - (27 if suffix else 25)) // 2 + 1
    for i, d in enumerate(digits):
        _glyph(img, BIG[d], x0 + i * 6 + (2 if i >= 2 else 0), y, color)
    if colon:
        _put(img, x0 + 12, y + 2, color)
        _put(img, x0 + 12, y + 4, color)
    if suffix == "P":
        _put(img, x0 + 26, y, _blend(color, (255, 255, 255), 0.35))


# ---------- fox weather ----------

def _disk(img, cx, cy, r, color, clip_x=16):
    for y in range(int(cy - r - 1), int(cy + r + 2)):
        for x in range(int(cx - r - 1), int(cx + r + 2)):
            if x >= clip_x and (x - cx) ** 2 + (y - cy) ** 2 <= r * r + 0.5:
                _put(img, x, y, color)


# clouds drawn by hand: 3 is where the light falls, 2 the cloud, 1 its shade, 0 the flat bottom
CLOUDS = {
    "big": [".....3333......",
            "....333333.....",
            "....3333332.33.",
            ".33.33333323333",
            "333323333223332",
            "333222222222222",
            "322222222222221",
            "222222222221111",
            ".1111111111111.",
            "..00000000000.."],
    "small": ["...333.....",
              "..33333.33.",
              ".3333323333",
              "33332223332",
              "22222222211",
              ".111111111."],
    "mini": ["..333...",
             ".3333.33",
             "33332333",
             "22222221",
             ".11111.."],
    "far": ["..222..",
            "2222221",
            ".11111."],
}
CLOUD_TONES = {  # from the bottom to the light
    "day": ((112, 128, 168), (160, 176, 208), (212, 222, 240), (255, 255, 255)),
    "rain": ((78, 90, 124), (112, 124, 156), (156, 166, 192), (204, 212, 232)),
    "storm": ((48, 46, 74), (74, 72, 102), (104, 102, 134), (146, 144, 178)),
    "flash": ((120, 112, 130), (170, 162, 170), (222, 216, 200), (255, 250, 220)),  # lit by its own lightning
    "night": ((46, 52, 84), (72, 80, 116), (106, 116, 154), (164, 176, 216)),
    "wet night": ((38, 44, 72), (58, 66, 98), (86, 96, 130), (130, 142, 178)),
}


def cloud_tones(kind: str | None, is_day: bool, flash: bool = False):
    if kind == "storm":
        return CLOUD_TONES["flash" if flash else "storm"]
    if kind in ("rain", "snow"):
        return CLOUD_TONES["rain" if is_day else "wet night"]
    return CLOUD_TONES["day" if is_day else "night"]


def cloud(img, shape: str, x: int, y: int, tones, dim: float = 1.0) -> None:
    """One of the CLOUDS with its top left corner there; dim: one farther away is darker, and bluer."""
    far = (0.8 + 0.2 * dim, 0.9 + 0.1 * dim, 1.0)
    for dy, row in enumerate(CLOUDS[shape]):
        for dx, tone in enumerate(row):
            if tone != ".":
                _put(img, x + dx, y + dy, tuple(round(c * dim * f) for c, f in zip(tones[int(tone)], far)))


def fog_bands(img, rows, x0: int, x1: int, step: int, is_day: bool = True) -> None:
    """Banks of fog sliding past each other, thinner toward the ground (8 steps bring them back where they began)."""
    for i, y in enumerate(rows):
        color = _dim((176, 186, 208) if is_day else (110, 120, 152), 1.0 - 0.17 * i)
        for x in range(x0, x1):
            at = (x + (step if i % 2 else -step) + i * 3) % 8
            if at < 6:
                _put(img, x, y, color if 0 < at < 5 else _dim(color, 0.55))


def _sun(img, cx, cy, r, step):
    _disk(img, cx, cy, r, (255, 196, 40))
    rays = 8
    for k in range(rays):
        if (k + step) % 2:
            continue
        angle = k * math.pi * 2 / rays
        for dist in (r + 2, r + 3):
            _put(img, round(cx + math.cos(angle) * dist), round(cy + math.sin(angle) * dist), (255, 150, 30))


def _moon(img, step, look=None):
    moon.draw(img, 24, 7, 5.5, look)
    for i, (sx, sy) in enumerate(((19, 2), (29, 12), (21, 13))):
        if (i + step) % 3:
            _put(img, sx, sy, (200, 200, 255))


def _icon(img, kind: str, is_day: bool, step: int, look=None) -> None:
    sway = 1 if step in (2, 3, 4, 5) else 0  # the near cloud drifts one way and the far ones the other
    tones = cloud_tones(kind, is_day, flash=step == 4)
    if kind == "clear":
        _sun(img, 24, 7, 4, step) if is_day else _moon(img, step, look)
    elif kind == "partly":
        if is_day:
            _sun(img, 27, 4, 3, step)
        else:
            _moon_disk(img, 27, 3, look)
        cloud(img, "big", 16 + sway, 6, tones)
    elif kind == "cloudy":
        cloud(img, "small", 21 - sway, 1, tones, 0.5)
        cloud(img, "big", 16 + sway, 5, tones)
    elif kind == "fog":
        cloud(img, "small", 18 + sway, 1, tones, 0.75)
        fog_bands(img, (9, 11, 13, 15), 16, 32, step, is_day)
    elif kind in ("rain", "snow", "storm"):
        if kind == "storm" and step in (4, 5):
            _bolt(img, 23, 9)
        cloud(img, "big", 16 + sway, 0, tones)
        for i, x in enumerate((18, 21, 24, 27, 30)):
            if kind == "snow":
                _put(img, x - (step + i) % 4 // 2, 11 + (step + i * 3) % 8 // 2 * 2 - i % 2, (235, 240, 255))
                continue
            if kind == "storm" and step in (4, 5) and x in (21, 24):
                continue  # the lightning is there
            y = 11 + (step * 2 + i * 3) % 8
            for dy, strength in ((0, 0.45), (1, 1.0)):
                if y + dy < 18:
                    _put(img, x - dy * (kind == "storm"), y + dy, _dim((90, 165, 255), strength))


# ---------- the characters' screens ----------

ICONS = {  # 7x7, for the info pages of the weather screen
    "drop": (["0001000", "0011100", "0011100", "0111110", "0111110", "0111110", "0011100"], (90, 170, 255)),
    "wind": (["0000110", "1111001", "0000000", "1111110", "0000001", "0111110", "0000000"], (190, 220, 235)),
    "umbrella": (["0011100", "0111110", "1111111", "0001000", "0001000", "0101000", "0010000"], (255, 90, 140)),
    "thermo": (["0010000", "0101000", "0101000", "0111000", "0111000", "1111100", "0111000"], (255, 120, 80)),
    "uv": (["1001001", "0101010", "0011100", "1111111", "0011100", "0101010", "1001001"], (255, 200, 40)),
}
UP = ["010", "111", "111"]
DOWN = ["111", "111", "010"]
PERCENT_BIG = ["11001", "11010", "00010", "00100", "01000", "01011", "10011"]


def _blend(a, b, t: float):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _temp_label(celsius, unit: str) -> str:
    value = weather.to_unit(celsius, unit)
    return str(max(-99, min(199 if unit == "F" else 99, int(value or 0))))


def _hour_of(text, fallback: float) -> float:
    try:
        hours, minutes = str(text).split(":")
        return int(hours) + int(minutes) / 60
    except (ValueError, AttributeError):
        return fallback


def _sky_colors(hour: float, kind: str | None, sunrise: float = 6.0, sunset: float = 18.0):
    """Top and bottom of a dim sky (a bright full screen glares on LEDs and washes the character out)."""
    day = sunrise <= hour < sunset
    if kind in ("cloudy", "fog", "rain", "snow"):
        return ((34, 38, 52), (62, 66, 82)) if day else ((8, 9, 16), (22, 24, 34))
    if kind == "storm":
        return (14, 12, 26), (34, 30, 50)
    if abs(hour - sunrise) < 0.75 or abs(hour - sunset) < 0.75:
        return (40, 16, 70), (170, 70, 30)  # dawn and dusk
    if day:
        return (8, 40, 120), (40, 110, 190)
    return (2, 3, 16), (10, 14, 44)


def _gradient(img, x0, y0, x1, y1, top, bottom) -> None:
    for y in range(y0, y1):
        color = _blend(top, bottom, (y - y0) / max(1, y1 - y0 - 1))
        for x in range(x0, x1):
            _put(img, x, y, color)


STARS = ((2, 2), (7, 5), (12, 1), (19, 3), (25, 6), (29, 2), (4, 9), (22, 10), (15, 7), (28, 11))


def _stars(img, step, x0=0, x1=32, y1=14) -> None:
    for i, (sx, sy) in enumerate(STARS):
        if x0 <= sx < x1 and sy < y1:
            bright = 1.0 if (i * 3 + step) % 5 == 0 else 0.35
            _put(img, sx, sy, _dim((210, 210, 255), bright))


def _puff(img, cx, cy, color, shade, wide=True) -> None:
    """A small drifting cloud (12x5, or 8x4 when not wide)."""
    parts = ((0, 1, 2), (3, 0, 3), (6, 1, 2)) if wide else ((0, 1, 1.5), (2.5, 0, 2), (5, 1, 1.5))
    for ox, oy, r in parts:
        for y in range(int(cy + oy - r), int(cy + oy + r + 1)):
            for x in range(int(cx + ox - r), int(cx + ox + r + 1)):
                if (x - cx - ox) ** 2 + (y - cy - oy) ** 2 <= r * r + 0.3:
                    _put(img, x, y, color)
    for x in range(int(cx - 1), int(cx + (8 if wide else 6))):
        _put(img, x, int(cy + 3), shade)


def _rain(img, step, heavy=False, x0=0, x1=32, y0=0, y1=28) -> None:
    drop, tail = (110, 170, 255), (50, 80, 140)
    span = max(1, y1 - y0)
    for i in range(0, x1 - x0, 3 if heavy else 4):
        x = x0 + i + (i // 3) % 2
        y = y0 + ((i * 7 + step * 3) % span)
        _put(img, x, y, drop)
        if y - 1 >= y0:
            _put(img, x, y - 1, tail)


def _snow(img, step, x0=0, x1=32, y0=0, y1=28) -> None:
    span = max(1, y1 - y0)
    for i in range(0, x1 - x0, 4):
        y = y0 + ((i * 5 + step) % span)
        x = x0 + i + (1 if (y // 3) % 2 else 0)
        _put(img, x, y, (235, 240, 255))


def _sun_disk(img, cx, cy, step, r=3) -> None:
    for y in range(cy - r - 1, cy + r + 2):
        for x in range(cx - r - 1, cx + r + 2):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r + 0.5:
                _put(img, x, y, (255, 200, 50))
    for k in range(8):
        if (k + step) % 2:
            continue
        angle = k * math.pi / 4
        _put(img, round(cx + math.cos(angle) * (r + 2)), round(cy + math.sin(angle) * (r + 2)), (255, 150, 30))


def _moon_disk(img, cx, cy, look=None) -> None:
    moon.draw(img, cx, cy, 3.3, look)


def _bolt(img, x, y) -> None:
    for dx, dy in ((2, 0), (1, 1), (0, 2), (1, 2), (2, 2), (1, 3), (0, 4)):
        _put(img, x + dx, y + dy, (255, 240, 90))


def _sky_window(img, x0, y0, size, hour, kind, step, sunrise, sunset, look=None) -> None:
    """
    A size x size corner of sky: the sun or the moon on its arc for the hour, plus the weather if known. No background
    color: on the LEDs a lit sky looked muddy next to the character, so only the sky's things are drawn.
    """
    day = sunrise <= hour < sunset
    if not day and kind in (None, "clear", "partly"):
        _stars(img, step, x0, x0 + size, y0 + size - 3)
    if kind in (None, "clear", "partly"):
        if day:
            fraction = (hour - sunrise) / max(0.1, sunset - sunrise)
        else:
            night = (24 - sunset) + sunrise
            fraction = ((hour - sunset) % 24) / max(0.1, night)
        px, py = characters.arc_point(fraction, x0 + 3, x0 + size - 4, y0 + 3, y0 + size - 4)
        if day:
            _sun_disk(img, px, py, step, 2)
        else:
            _moon_disk(img, px, py, look)
    if kind in ("partly", "cloudy", "rain", "storm", "snow", "fog"):
        tones = cloud_tones(kind, day, flash=step == 4)
        sway = 1 if step % 8 in (2, 3, 4, 5) else 0
        if kind == "partly":
            cloud(img, "mini", x0 + 1 + sway, y0 + 5, tones)
        else:
            cloud(img, "mini", x0 + 7 - sway, y0, tones, 0.5)
            cloud(img, "small", x0 + 2 + sway, y0 + 3, tones)
    if kind in ("rain", "storm"):
        _rain(img, step, kind == "storm", x0, x0 + size, y0 + 9, y0 + size)
        if kind == "storm" and step in (4, 5):
            _bolt(img, x0 + size // 2, y0 + 9)
    elif kind == "snow":
        _snow(img, step, x0, x0 + size, y0 + 9, y0 + size)
    elif kind == "fog":
        fog_bands(img, (y0 + 10, y0 + 12, y0 + 14), x0, x0 + size, step, day)


def _small_temp(img, label: str, x: int, y: int, color) -> None:
    """A temperature in the small font with a 2x2 degree sign."""
    if label.startswith("-"):
        _put(img, x, y + 2, color)
        _put(img, x + 1, y + 2, color)
        x += 3
        label = label[1:]
    _text(img, label, SMALL, x, y, color)
    x += _text_width(label, SMALL) + 1
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        _put(img, x + dx, y + dy, color)


def _small_temp_width(label: str) -> int:
    return (3 if label.startswith("-") else 0) + _text_width(label.lstrip("-"), SMALL) + 3


def _bottom_temp(img, label: str, x: int, y: int, color) -> None:
    """The temperature line under the clock; "--" when there is no weather to read."""
    if label != "--":
        _small_temp(img, label, x, y, color)
        return
    for dx in (0, 1, 3, 4):
        _put(img, x + dx, y + 2, color)
    for dx, dy in ((6, 0), (7, 0), (6, 1), (7, 1)):
        _put(img, x + dx, y + dy, color)


def _bottom_temp_width(label: str) -> int:
    return 8 if label == "--" else _small_temp_width(label)


# ---------- fox clock ----------

CLOCK_SCENES = ("classic", "sky", "peek", "full")
CLOCK_EXTRAS = ("date", "temp", "none")

LETTERS = {  # 3x5, for the day of the week
    "A": ["010", "101", "111", "101", "101"], "B": ["110", "101", "110", "101", "110"],
    "D": ["110", "101", "101", "101", "110"], "E": ["111", "100", "110", "100", "111"],
    "F": ["111", "100", "110", "100", "100"], "G": ["011", "100", "101", "101", "011"],
    "H": ["101", "101", "111", "101", "101"], "I": ["111", "010", "010", "010", "111"],
    "J": ["001", "001", "001", "101", "010"], "L": ["100", "100", "100", "100", "111"],
    "M": ["101", "111", "111", "101", "101"], "N": ["110", "101", "101", "101", "101"],
    "O": ["010", "101", "101", "101", "010"], "P": ["110", "101", "110", "100", "100"],
    "Q": ["010", "101", "101", "111", "011"],
    "R": ["110", "101", "110", "101", "101"], "S": ["011", "100", "010", "001", "110"],
    "T": ["111", "010", "010", "010", "010"], "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "101", "010"], "W": ["101", "101", "111", "111", "101"],
    "X": ["101", "101", "010", "101", "101"],
}
WEEKDAYS = {  # Monday first, like datetime.weekday()
    "pt": ("SEG", "TER", "QUA", "QUI", "SEX", "SAB", "DOM"),
    "en": ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"),
    "es": ("LUN", "MAR", "MIE", "JUE", "VIE", "SAB", "DOM"),
}
SMALL_PERCENT = ["101", "001", "010", "100", "101"]
NARROW_SLASH = ["01", "01", "01", "10", "10"]
SMALL_DROP = ["010", "010", "111", "111", "010"]


def _mini_weather(img, kind: str | None, is_day: bool, step: int, look=None, asleep: bool = False) -> None:
    """The weather in the top right corner (x 16-31, rows 0-9), right above the temperature. asleep: it keeps to the
    right, so the letter z beside the ear is not lost in the cloud."""
    kind = kind or "clear"
    sway = 1 if step % 4 in (1, 2) else 0
    if kind == "clear":
        if is_day:
            _sun_disk(img, 24, 4, step, 2)
        else:
            _moon_disk(img, 24, 4, look)
            for i, (sx, sy) in enumerate(((18, 1), (29, 7), (19, 8))):
                _put(img, sx, sy, _dim((210, 210, 255), 1.0 if (i + step) % 3 == 0 else 0.4))
        return
    light = (205, 210, 225) if is_day else (130, 135, 155)
    if kind == "partly":
        if is_day:
            _sun_disk(img, 27, 3, step, 2)
        else:
            _moon_disk(img, 27, 3, look)
        _puff(img, (23 if asleep else 18) + sway, 4, light, _dim(light, 0.6), wide=False)
        return
    if kind == "fog":
        for row, y in enumerate((2, 5, 8)):
            for x in range(21 if asleep and y < 6 else 16, 32):
                if (x + step + row * 2) % 8 < 6:  # the loop has 8 steps: no jump at its end
                    _put(img, x, y, (150, 155, 170))
        return
    if kind == "storm":
        light = (125, 125, 145)
    elif kind in ("rain", "snow"):
        light = (175, 180, 200) if is_day else (130, 135, 155)
    _puff(img, (23 if asleep else 19) + sway, 2, light, _dim(light, 0.6), wide=not asleep)
    if kind == "cloudy":
        return
    if kind == "snow":
        for i, x in enumerate((18, 22, 26, 30)):
            _put(img, x - (step + i) % 2, 7 + (step + i) % 3, (235, 240, 255))
        return
    for i, x in enumerate((18, 21, 24, 27, 30)):
        y = 6 + (step + i * 2) % 4
        _put(img, x, y, (110, 170, 255))
    if kind == "storm" and step in (4, 5):
        _bolt(img, 22, 5)


def _corner_text(img, rows_list, color) -> None:
    """Glyphs side by side, centered in the right half (x 16-31) on rows 10-14."""
    width = sum(len(g[0]) for g in rows_list) + len(rows_list) - 1
    x = 16 + (16 - width) // 2
    for g in rows_list:
        _glyph(img, g, x, 10, color)
        x += len(g[0]) + 1


# where the clock's sleeper has its letters z, beside its head: the small one and the big one
CLOCK_ZZ = {"classic": ((25, 8), (27, 1)), "sky": ((17, 12), (22, 11)), "peek": ((25, 26), (27, 19)),
            "full": ((18, 8), (20, 1))}


def fox_clock_frames(now: dt.datetime, color=(255, 122, 26), hour24: bool = True, date: bool = True,
                     month_first: bool = False, character: str = "fox", scene: str = "classic",
                     extra: str | None = None, react: bool = True, weather_data: dict | None = None,
                     unit: str = "C", mascot=None, lang: str = "pt",
                     music: bool = False, game: bool = False,
                     south: bool = False) -> tuple[list[Image.Image], list[int]]:
    """
    The character with the time. Scenes: classic (character over the time), sky (character beside a little window
    of sky where the sun and the moon cross for the hour, with the weather in it), peek (the time on top and the
    character peeking up from the bottom) and full (character, weather icon and temperature, the time, and the day of
    the week with the date). With react on, it sleeps late at night, throws a party on the full hour and dresses for
    the weather. music and game: a song plays, a game runs; either keeps it awake with headphones on.
    south: the place is south of the equator, for the side of the moon that is lit.
    """
    tonight = (moon.phase(now), south)
    hours = now.hour if hour24 else (now.hour % 12 or 12)
    digits = f"{hours:02d}{now.minute:02d}"
    suffix = None if hour24 else ("A" if now.hour < 12 else "P")  # AM or PM
    scene = scene if scene in CLOCK_SCENES else "classic"
    extra = extra if extra in CLOCK_EXTRAS else ("date" if date else "none")
    label = f"{now.month:02d}/{now.day:02d}" if month_first else f"{now.day:02d}/{now.month:02d}"
    # without a weather place (or offline) the temperature line says "--" instead of turning into the date
    temp = _temp_label(weather_data.get("temp"), unit) if weather_data else "--"
    is_day = bool((weather_data or {}).get("isDay", 6 <= now.hour < 18))
    flags = characters.reaction(weather_data if react else None, now.hour if react else None, is_day)
    flags["wet"] = flags["umbrella"]  # no room over the head on the clock: it gets wet
    flags["umbrella"] = False
    flags["music"] = music  # a song plays: headphones on
    flags["game"] = game and react  # the gaming headset, with the song's light while one plays too
    if music or game:
        flags["sleep"] = False  # the music or the game woke it up: late at night it keeps the user company
    party = react and now.minute == 0 and not flags["sleep"]
    hour = now.hour + now.minute / 60
    sunrise = _hour_of((weather_data or {}).get("sunrise"), 6.0)
    sunset = _hour_of((weather_data or {}).get("sunset"), 18.0)
    kind = (weather_data or {}).get("kind")
    soft = _dim(color, 0.7)

    def bottom(img, y):
        if extra == "date":
            _text(img, label, SMALL, (BASE - _text_width(label, SMALL)) // 2 + 1, y, soft)
        elif extra == "temp":
            _bottom_temp(img, temp, (BASE - _bottom_temp_width(temp)) // 2 + 1, y, soft)

    corner = (0, 0) if scene in ("full", "sky") else (8, 17) if scene == "peek" else (8, 0)  # where the character is
    dry = flags["sleep"] and kind not in night.WET  # fireflies keep it company
    box = (*corner, corner[0] + 16, corner[1] + 16)
    # the colon and the weather keep their half second: what moves faster has more frames in each
    if dry:
        plan = [(frame // 3 % 8, night.FRAME_MS, night.SHAKE.get(frame, 0)) for frame in range(night.FRAMES)]
    elif flags["wet"] and not flags["sleep"] and character not in characters.SWIMMERS:
        # soaked: every 8 seconds it shakes itself like a dog
        plan = [(i % 8, 500, 0) for i in range(15)] + [(7, 125, dx) for dx in (-1, 1, -1, 1)]
    else:
        plan = [(i, 500, 0) for i in range(8)]
    frames, durations = [], []
    for frame, (step, ms, shake) in enumerate(plan):
        img = _canvas()
        colon = step % 2 == 0
        blink = step == 6 or ms == 125  # eyes shut while it shakes
        if scene == "full":
            characters.draw(img, character, shake, 0, step, flags, mascot, blink=blink)
            if party:
                characters.sparkles(img, 0, 1, step)
            if weather_data:
                _mini_weather(img, kind, is_day, step, tonight, flags["sleep"])
                rain = weather_data.get("rain")
                if step >= 4 and rain is not None and rain >= 30:  # half the loop: the chance of rain
                    value = str(min(99, int(rain)))
                    _corner_text(img, [SMALL_DROP] + [SMALL[d] for d in value] + [SMALL_PERCENT], (120, 180, 255))
                elif extra != "temp":  # with the temperature line at the bottom, the corner shows only the icon
                    tc = _temp_color(int(weather_data.get("temp", 0)))
                    w = _small_temp_width(temp)
                    _small_temp(img, temp, 16 + (16 - w) // 2 + 1, 10, tc)
            _time_digits(img, digits, 17 if extra != "none" else 21, color, colon, suffix)
            if extra != "none":
                # "QUA 9/12" or "QUA 23°": no leading zeros and a thin slash, so it fits the 32 columns with a margin
                day = WEEKDAYS.get(lang, WEEKDAYS["pt"])[now.weekday()]
                if extra == "temp":
                    width = 11 + 3 + _bottom_temp_width(temp)
                else:
                    first, second = (now.month, now.day) if month_first else (now.day, now.month)
                    parts = [SMALL[d] for d in str(first)] + [NARROW_SLASH] + [SMALL[d] for d in str(second)]
                    width = 11 + 3 + sum(len(g[0]) for g in parts) + len(parts) - 1
                x = (BASE - width) // 2 + (1 if width < BASE - 1 else 0)
                _text(img, day, LETTERS, x, 26, _blend(color, (255, 255, 255), 0.45))
                x += 14
                if extra == "temp":
                    _bottom_temp(img, temp, x, 26, soft)
                else:
                    for g in parts:
                        _glyph(img, g, x, 26, soft)
                        x += len(g[0]) + 1
        elif scene == "peek":
            _time_digits(img, digits, 2, color, colon, suffix)
            bottom(img, 11)
            characters.draw(img, character, 8 + shake, 17, step, flags, mascot, blink=blink)
            if party:
                characters.sparkles(img, 8, 18, step)
        else:
            if scene == "sky":
                _sky_window(img, 16, 0, 16, hour, kind, step, sunrise, sunset, tonight)
                characters.draw(img, character, shake, 0, step, flags, mascot, blink=blink)
                if party:
                    characters.sparkles(img, 0, 1, step)
            else:
                characters.draw(img, character, 8 + shake, 0, step, flags, mascot, blink=blink)
                if party:
                    characters.sparkles(img, 8, 1, step)
            _time_digits(img, digits, 17 if extra != "none" else 20, color, colon, suffix)
            bottom(img, 26)
        if flags["sleep"]:
            small, big = CLOCK_ZZ[scene]
            if scene == "full" and weather_data:  # the weather has that corner: one z, between it and the ear
                small, big = (16, 1), None
            elif scene == "sky" and kind not in (None, "clear", "partly"):  # under the two clouds
                small, big = (19, 12), None
            night.zz(img, frame if dry else step * 6, small, big)
        if dry:  # behind the digits, over the character; one of them sits on its nose for a while
            night.fireflies(img, frame, front=False, count=4, over=(0, 0, 0, 0))
            night.fireflies(img, frame, front=True, count=4, over=box)
            night.visitor(img, frame, (corner[0] + 7, corner[1] + characters.info(character)["neck"]), over=box)
        if ms == 125:
            characters.splash(img, *corner, frame - 15)
        frames.append(img)
        durations.append(ms)
    return frames, durations


# ---------- fox weather ----------

def _temp_color(temp: int):
    if temp <= 10:
        return (110, 170, 255)
    if temp <= 18:
        return (90, 220, 200)
    if temp <= 27:
        return (255, 196, 60)
    return (255, 110, 50)


def _big_temp(img, label: str, unit: str, y: int, color) -> None:
    width = _text_width(label, BIG) + 1 + 3 + 1 + 5
    x = (BASE - width) // 2 + 1
    _text(img, label, BIG, x, y, color)
    x += _text_width(label, BIG) + 1
    _glyph(img, DEGREE, x, y, color)
    _glyph(img, BIG[unit], x + 4, y, _dim(color, 0.75))


def _icon_number(img, icon: str, value: str, percent: bool, degree: bool = False, y: int = 20) -> None:
    rows, color = ICONS[icon]
    text = (235, 235, 245)
    width = 7 + 2 + _text_width(value, BIG) + (6 if percent else 0) + (4 if degree else 0)
    x = (BASE - width) // 2 + 1
    _glyph(img, rows, x, y, color)
    x += 9
    _text(img, value, BIG, x, y, text)
    x += _text_width(value, BIG) + 1
    if percent:
        _glyph(img, PERCENT_BIG, x, y, _dim(text, 0.7))
    if degree:
        _glyph(img, DEGREE, x, y, _dim(text, 0.7))


def _info_pages(data: dict, unit: str) -> list:
    """The pages the info layout cycles through after the temperature, only those the forecast has."""
    pages = []
    if data.get("high") is not None and data.get("low") is not None:
        pages.append(("range", None))
    if data.get("feels") is not None and round(data["feels"]) != round(data.get("temp", 0)):
        pages.append(("thermo", _temp_label(data["feels"], unit)))
    if data.get("rain") is not None:
        pages.append(("umbrella", str(max(0, min(100, int(data["rain"]))))))
    if data.get("humidity") is not None:
        pages.append(("drop", str(max(0, min(99, int(data["humidity"]))))))
    if data.get("wind") is not None:
        pages.append(("wind", str(max(0, min(199, int(data["wind"]))))))
    if data.get("uv") is not None and data.get("isDay", True):
        pages.append(("uv", str(max(0, min(20, round(data["uv"]))))))
    return pages


def _range_page(img, data: dict, unit: str) -> None:
    high, low = _temp_label(data["high"], unit), _temp_label(data["low"], unit)
    for row, (arrow, value, color) in enumerate(((UP, high, (255, 120, 70)), (DOWN, low, (110, 170, 255)))):
        y = 18 + row * 7
        w = 3 + 2 + _small_temp_width(value)
        x = (BASE - w) // 2 + 1
        _glyph(img, arrow, x, y + 1, color)
        _small_temp(img, value, x + 5, y, color)


def _weather_scene(img, data: dict, character: str, flags: dict, step: int, mascot, label: str, color,
                   look=None) -> None:
    """The character peeking out of the grass (or the snow) under the sky it is having."""
    kind = data.get("kind", "clear")
    is_day = bool(data.get("isDay", True))
    sunrise = _hour_of(data.get("sunrise"), 6.0)
    sunset = _hour_of(data.get("sunset"), 18.0)
    hour = sunrise + (sunset - sunrise) / 2 if is_day else (sunset + 3) % 24
    top, bottom = _sky_colors(hour, kind, sunrise, sunset)
    if kind == "storm" and step == 4:
        top, bottom = (70, 66, 100), (110, 104, 140)  # the lightning lights the sky up
    _gradient(img, 0, 0, 32, 28, top, bottom)
    if not is_day and kind in ("clear", "partly"):
        _stars(img, step)
    if kind in ("clear", "partly"):
        if is_day:
            _sun_disk(img, 26, 5, step)
        else:
            _moon_disk(img, 26, 5, look)
    if kind in ("partly", "cloudy", "rain", "storm", "snow", "fog"):
        tones = cloud_tones(kind, is_day, flash=step == 4)
        sway = round(math.sin(step * math.pi * 2 / 12) * 1.5)  # a gentle back and forth that loops cleanly
        if kind == "partly":
            cloud(img, "small", 17 + sway, 5, tones, 0.9)  # in front of the sun
        else:
            cloud(img, "far", 1 - sway, 9, tones, 0.6)
            cloud(img, "far", 25 - sway, 12, tones, 0.5)
            cloud(img, "small", 17 + sway, 3, tones, 0.9)
    if kind == "storm" and step in (4, 5):
        _bolt(img, 23, 9)
    ground = (190, 200, 225) if kind == "snow" else (26, 110, 46)
    for x in range(32):
        for y in range(28, 32):
            tone = 1.0 if y == 28 else 0.7 if y < 31 else 0.5
            _put(img, x, y, _dim(ground, tone if (x + y) % 5 else tone * 0.85))
    if kind in ("rain", "storm"):
        _rain(img, step, kind == "storm")
        if step % 3 == 0:
            for x in (5, 20):  # splashes in the puddles
                _put(img, x, 29, (120, 170, 255))
    if kind == "snow":
        _snow(img, step)
    characters.draw(img, character, 8, 13, step, flags, mascot, blink=step == 10, room_above=True)
    if kind == "fog":
        for row in range(3):
            y = 10 + row * 6
            for x in range(32):
                if (x + step + row * 2) % 6 < 4:
                    _put(img, x, y, (110, 115, 130))
    w = _small_temp_width(label)
    for dx in range(-1, w + 1):  # a dark plate so the number reads over any sky
        for dy in range(-1, 6):
            _put(img, 1 + dx, 1 + dy, (0, 0, 0))
    _small_temp(img, label, 1, 1, color)


def fox_weather_frames(weather_data: dict, look: dict | None = None,
                       mascot=None, music: bool = False, game: bool = False,
                       tonight=None) -> tuple[list[Image.Image], list[int]]:
    """
    Layouts: scene (the character in a little landscape with the weather falling around it), fox (the character,
    the weather icon and the temperature) and info (the same, then the day's range, feels like, rain chance,
    humidity, wind and UV, one page each). tonight: the moon's phase and side (moon.Look).
    """
    look = {**weather.DEFAULT_LOOK, **(look or {})}
    unit = "F" if look.get("unit") == "F" else "C"
    character = characters.clean(look.get("character"))
    temp = int(weather_data.get("temp", 0))
    kind = weather_data.get("kind", "clear")
    is_day = bool(weather_data.get("isDay", True))
    label = _temp_label(temp, unit)
    color = _temp_color(temp)
    flags = characters.reaction(weather_data if look.get("react", True) else None, None, is_day)
    flags["music"] = music
    flags["game"] = game and bool(look.get("react", True))
    layout = look.get("layout") if look.get("layout") in weather.LAYOUTS else "scene"
    frames, durations = [], []

    if layout == "scene":
        for step in range(12):
            img = _canvas()
            _weather_scene(img, weather_data, character, flags, step, mascot, label, color, tonight)
            frames.append(img)
            durations.append(220)
        return frames, durations

    flags = {**flags, "umbrella": False, "wet": flags["umbrella"]}  # no room for it: wet fur
    pages = [("temp", None)] + (_info_pages(weather_data, unit) if layout == "info" else [])
    for page, value in pages:
        for step in range(8):
            img = _canvas()
            characters.draw(img, character, 0, 0, step, flags, mascot, blink=step == 7)
            _icon(img, kind, is_day, step, tonight)
            if page == "temp":
                _big_temp(img, label, unit, 19, color)
            elif page == "range":
                _range_page(img, weather_data, unit)
            elif page == "thermo":
                _icon_number(img, "thermo", value, False, degree=len(value) < 3)
            else:
                _icon_number(img, page, value, page in ("umbrella", "drop"))
            frames.append(img)
            durations.append(150 if step == 7 else 300)
    return frames, durations


# ---------- fox countdown ----------

def _countdown_steps(total: int) -> list[tuple[int, int]]:
    """(seconds left, how long that frame stays) from the start down to 1: every second in the last minute, every
    5 s in the last 10 minutes, every 30 s before that, so a long timer stays a small GIF."""
    steps, left = [], total
    while left > 0:
        step = 1 if left <= 60 else 5 if left <= 600 else 30
        # land on a round number first, so the countdown reads 09:55, 09:50...
        step = left % step or step
        if left > 60 and left - step < 60:
            step = left - 60
        if left > 600 and left - step < 600:
            step = left - 600
        steps.append((left, step))
        left -= step
    return steps


def fox_timer_frames(total_seconds: int, color=(255, 122, 26), character: str = "fox",
                     mascot=None) -> tuple[list[Image.Image], list[int]]:
    total = max(1, min(99 * 60 + 59, int(total_seconds)))
    frames, durations = [], []
    for index, (left, ms) in enumerate(_countdown_steps(total)):
        img = _canvas()
        characters.place(img, character, 8, 0, index % 7 == 6 and ms == 1, mascot)
        warn = (255, 70, 60) if left <= 10 else color
        _time_digits(img, f"{left // 60:02d}{left % 60:02d}", 17, warn, True)
        filled = round(28 * left / total)
        for x in range(2, 30):
            on = x - 2 < filled
            _put(img, x, 27, _dim(warn, 0.9) if on else (40, 30, 40))
            _put(img, x, 28, _dim(warn, 0.6) if on else (30, 22, 30))
        frames.append(img)
        durations.append(ms * 1000)
    # the end: "FIM" and a blinking fox, held for an hour since a GIF always loops back to its start
    for i in range(12):
        img = _canvas()
        characters.place(img, character, 8, 0, i % 2 == 1, mascot)
        if i % 2 == 0:
            _text(img, "FIM", BIG, (BASE - _text_width("FIM", BIG)) // 2 + 1, 20, (255, 70, 60))
        frames.append(img)
        durations.append(600 if i < 10 else 600_000)
    return frames, durations


# ---------- output ----------

def scale_frames(frames: list[Image.Image], panel: tuple[int, int]) -> list[Image.Image]:
    w, h = panel
    if (w, h) == (BASE, BASE):
        return frames
    out = []
    for frame in frames:
        scale = min(w / BASE, h / BASE)
        size = (max(1, round(BASE * scale)), max(1, round(BASE * scale)))
        canvas = Image.new("RGB", (w, h), (0, 0, 0))
        canvas.paste(frame.resize(size, Image.Resampling.NEAREST), ((w - size[0]) // 2, (h - size[1]) // 2))
        out.append(canvas)
    return out


def encode(frames: list[Image.Image], durations: list[int], panel: tuple[int, int], gamma: float
           ) -> tuple[bytes, dict]:
    """The GIF for the device and a preview the UI can draw (same shape as Rendered.to_preview)."""
    frames = scale_frames(frames, panel)
    gif, reduced, colors = convert._encode(frames, durations, "auto", gamma, steady=True)
    preview = {
        "width": frames[0].width,
        "height": frames[0].height,
        "frames": [base64.b64encode(frame.convert("RGB").tobytes()).decode("ascii") for frame in reduced],
        "durations": durations,
        "bytes": len(gif),
        "colors": colors,
    }
    return gif, preview


def stream_png(img: Image.Image) -> bytes:
    """A frame as PNG for the live stream, every row unfiltered (filter None).

    Pillow picks Paeth for detailed rows (a cover, the fox) and the panel decodes it wrong: those rows came out as
    colorful noise. With Sub and Up a little noise was still left in the middle, so no filter at all; it packs as
    small or smaller on these 32x32 frames anyway."""
    import struct
    import zlib

    img = img.convert("RGB")
    w, h = img.size
    data = img.tobytes()
    stride = w * 3
    raw = b"".join(b"\0" + data[y * stride:(y + 1) * stride] for y in range(h))

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
