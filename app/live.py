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

from . import convert, samples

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


def _fox(img: Image.Image, x: int, y: int, blink: bool = False) -> None:
    sprite = samples.fox_frame(blink=blink, transparent=True)
    img.paste(sprite.convert("RGB"), (x, y), sprite)


def _dim(color, factor: float):
    return tuple(round(c * factor) for c in color)


def _time_digits(img: Image.Image, digits: str, y: int, color, colon: bool) -> None:
    """Four big digits with a colon in the middle, centered (25 px wide)."""
    x0 = (BASE - 25) // 2 + 1
    for i, d in enumerate(digits):
        _glyph(img, BIG[d], x0 + i * 6 + (2 if i >= 2 else 0), y, color)
    if colon:
        _put(img, x0 + 12, y + 2, color)
        _put(img, x0 + 12, y + 4, color)


# ---------- fox clock ----------

def fox_clock_frames(now: dt.datetime, color=(255, 122, 26), hour24: bool = True, date: bool = True,
                     month_first: bool = False) -> tuple[list[Image.Image], list[int]]:
    """The fox over the time; the date is day/month, or month/day for English."""
    hours = now.hour if hour24 else (now.hour % 12 or 12)
    digits = f"{hours:02d}{now.minute:02d}"
    frames, durations = [], []
    for colon, blink, ms in ((True, False, 1000), (False, False, 1000), (True, False, 860), (True, True, 140),
                             (False, False, 1000)):
        img = _canvas()
        _fox(img, 8, 0, blink)
        _time_digits(img, digits, 17 if date else 20, color, colon)
        if date:
            label = f"{now.month:02d}/{now.day:02d}" if month_first else f"{now.day:02d}/{now.month:02d}"
            _text(img, label, SMALL, (BASE - _text_width(label, SMALL)) // 2 + 1, 26, _dim(color, 0.7))
        frames.append(img)
        durations.append(ms)
    return frames, durations


# ---------- fox weather ----------

def _disk(img, cx, cy, r, color, clip_x=16):
    for y in range(int(cy - r - 1), int(cy + r + 2)):
        for x in range(int(cx - r - 1), int(cx + r + 2)):
            if x >= clip_x and (x - cx) ** 2 + (y - cy) ** 2 <= r * r + 0.5:
                _put(img, x, y, color)


def _cloud(img, ox=0, oy=0, color=(225, 230, 240), shade=(150, 160, 180)):
    for cx, cy, r in ((21, 8, 3), (25, 6, 4), (28.5, 8.5, 3)):
        _disk(img, cx + ox, cy + oy, r, color)
    for x in range(19, 31):
        for y in range(9, 12):
            _put(img, x + ox, y + oy, color)
    for x in range(19, 31):
        _put(img, x + ox, 12 + oy, shade)


def _sun(img, cx, cy, r, step):
    _disk(img, cx, cy, r, (255, 196, 40))
    rays = 8
    for k in range(rays):
        if (k + step) % 2:
            continue
        angle = k * math.pi * 2 / rays
        for dist in (r + 2, r + 3):
            _put(img, round(cx + math.cos(angle) * dist), round(cy + math.sin(angle) * dist), (255, 150, 30))


def _moon(img, step):
    for y in range(1, 15):
        for x in range(17, 31):
            inside = (x - 24) ** 2 + (y - 7) ** 2 <= 30
            cut = (x - 27) ** 2 + (y - 5) ** 2 <= 26
            if inside and not cut:
                _put(img, x, y, (240, 232, 170))
    for i, (sx, sy) in enumerate(((19, 2), (29, 12), (21, 13))):
        if (i + step) % 3:
            _put(img, sx, sy, (200, 200, 255))


def _icon(img, kind: str, is_day: bool, step: int) -> None:
    if kind == "clear":
        _sun(img, 24, 7, 4, step) if is_day else _moon(img, step)
    elif kind == "partly":
        if is_day:
            _sun(img, 27, 4, 3, step)
        else:
            _put(img, 28, 2, (240, 232, 170))
        _cloud(img, -1, 3 + (step % 2))
    elif kind == "cloudy":
        _cloud(img, 0, 1 + (step % 2))
    elif kind == "fog":
        for row, y in enumerate((4, 7, 10, 13)):
            shift = (step + row) % 4
            for x in range(17 + shift, 29 + shift):
                if x < 32:
                    _put(img, x, y, (170, 175, 190))
    elif kind in ("rain", "snow", "storm"):
        dark = kind == "storm"
        _cloud(img, 0, 0, (120, 125, 140) if dark else (215, 220, 235), (80, 85, 100) if dark else (140, 150, 170))
        if kind == "storm" and step in (1, 2):
            for x, y in ((25, 13), (24, 14), (25, 14), (26, 14), (25, 15), (24, 15)):
                _put(img, x, y, (255, 235, 80))
        drop = (90, 160, 255) if kind != "snow" else White
        for i, x in enumerate((20, 23, 26, 29)):
            y = 13 + (step + i * 2) % 3
            _put(img, x, y, drop)
            if kind == "rain":
                _put(img, x, y + 1, _dim(drop, 0.6))


def _temp_color(temp: int):
    if temp <= 10:
        return (110, 170, 255)
    if temp <= 18:
        return (90, 220, 200)
    if temp <= 27:
        return (255, 196, 60)
    return (255, 110, 50)


def fox_weather_frames(weather: dict) -> tuple[list[Image.Image], list[int]]:
    temp = int(weather.get("temp", 0))
    kind = weather.get("kind", "clear")
    is_day = bool(weather.get("isDay", True))
    label = f"{max(-99, min(99, temp))}"
    color = _temp_color(temp)
    frames, durations = [], []
    for step in range(8):
        img = _canvas()
        _fox(img, 0, 0, blink=step == 7)
        _icon(img, kind, is_day, step)
        width = _text_width(label, BIG) + 1 + 3 + 1 + 5
        x = (BASE - width) // 2 + 1
        _text(img, label, BIG, x, 19, color)
        x += _text_width(label, BIG) + 1
        _glyph(img, DEGREE, x, 19, color)
        _glyph(img, BIG["C"], x + 4, 19, _dim(color, 0.75))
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


def fox_timer_frames(total_seconds: int, color=(255, 122, 26)) -> tuple[list[Image.Image], list[int]]:
    total = max(1, min(99 * 60 + 59, int(total_seconds)))
    frames, durations = [], []
    for index, (left, ms) in enumerate(_countdown_steps(total)):
        img = _canvas()
        _fox(img, 8, 0, blink=index % 7 == 6 and ms == 1)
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
        _fox(img, 8, 0, blink=i % 2 == 1)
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
    gif, reduced, colors = convert._encode(frames, durations, "auto", gamma)
    preview = {
        "width": frames[0].width,
        "height": frames[0].height,
        "frames": [base64.b64encode(frame.convert("RGB").tobytes()).decode("ascii") for frame in reduced],
        "durations": durations,
        "bytes": len(gif),
        "colors": colors,
    }
    return gif, preview
