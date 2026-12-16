"""
The moon as it is tonight: its phase comes from the date (the main terms of Meeus, "Astronomical Algorithms", chapter
48, good to a fraction of a degree), so it needs no internet. South of the equator the same moon is seen upside down, so
the lit side is the other one.
"""
from __future__ import annotations

import datetime as dt
import math

LIT = (240, 232, 170)
SEA = (205, 196, 138)  # the dark seas, which only show on a wide enough moon
SHADE = (52, 56, 78)  # the outline of the new moon
SAMPLES = 5  # points per LED and axis: the edge of the light moves a little every day, less than a whole LED

Look = tuple[float, bool]  # the phase (0 new, 0.25 first quarter, 0.5 full, 0.75 last quarter) and whether it is south
CRESCENT: Look = (0.13, False)  # for pictures that belong to no date


def phase(now: dt.datetime) -> float:
    """The phase at that moment, 0 to 1. A time without a zone is the PC's local time."""
    epoch = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)
    days = (now.astimezone(dt.timezone.utc) - epoch).total_seconds() / 86400
    t = days / 36525
    d = math.radians(297.8501921 + 445267.1114034 * t)  # the moon's mean elongation from the sun
    m = math.radians(357.5291092 + 35999.0502909 * t)  # the sun's mean anomaly
    n = math.radians(134.9633964 + 477198.8675055 * t)  # the moon's
    angle = math.degrees(d) + 6.289 * math.sin(n) - 2.1 * math.sin(m) + 1.274 * math.sin(2 * d - n) \
        + 0.658 * math.sin(2 * d) + 0.214 * math.sin(2 * n) + 0.11 * math.sin(d)
    return angle % 360 / 360


def light(at: float) -> float:
    """How much of the disc is lit at that phase, 0 to 1."""
    return (1 - math.cos(2 * math.pi * at)) / 2


def key(look: Look | None) -> str:
    """Changes about twice a day: enough to draw the moon again."""
    return f"{round(look[0] * 59) % 59}{'s' if look[1] else 'n'}" if look else ""


def draw(img, cx: int, cy: int, radius: float, look: Look | None = None) -> None:
    """The moon centered on that LED. The part in the dark is left as it is, except on the new moon."""
    at, south = look or CRESCENT
    turn = math.cos(2 * math.pi * at)
    waxing = at < 0.5
    right = waxing != south  # the side that is lit
    tilt = math.radians(32 * max(0.0, turn))  # a thin crescent leans toward the sun, below the horizon
    new = light(at) < 0.03
    edge = min(1 - 1.5 / radius, turn)  # a thin crescent stays wide enough to see
    reach = math.ceil(radius)
    for y in range(-reach, reach + 1):
        for x in range(-reach, reach + 1):
            if not (0 <= cx + x < img.width and 0 <= cy + y < img.height) or x * x + y * y > radius * radius:
                continue
            if new:
                if (abs(x) + 1) ** 2 + y * y > radius * radius or x * x + (abs(y) + 1) ** 2 > radius * radius:
                    img.putpixel((cx + x, cy + y), SHADE)
                continue
            lit = 0
            for i in range(SAMPLES):
                for j in range(SAMPLES):
                    px, py = x + (i + 0.5) / SAMPLES - 0.5, y + (j + 0.5) / SAMPLES - 0.5
                    px = px if right else -px
                    px, py = px * math.cos(tilt) + py * math.sin(tilt), py * math.cos(tilt) - px * math.sin(tilt)
                    lit += px >= edge * math.sqrt(max(0.0, (radius + 0.2) ** 2 - py * py))
            part = min(1.0, 1.35 * lit / SAMPLES ** 2)
            if part < 0.25:
                continue
            sea = light(at) > 0.6 and (x, y) in (((-1, -1), (0, -1), (1, 1)) if radius < 4 else
                                                 ((-2, -2), (-1, -2), (-2, -1), (2, 0), (1, 1), (2, 1), (-1, 2)))
            color, under = SEA if sea else LIT, img.getpixel((cx + x, cy + y))
            img.putpixel((cx + x, cy + y), tuple(round(u + (c - u) * part) for u, c in zip(under, color)))
