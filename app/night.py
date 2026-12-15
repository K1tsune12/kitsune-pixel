"""
The night around a character that sleeps: a crescent moon, twinkling stars, a shooting star now and then, and fireflies.
One of the fireflies is curious: it comes down, sits on the sleeper's nose for a moment, lighting it up, and flies off.

The standing fox and wolf do not sleep on their feet: curled() draws them lying in a ball, the head on the paws and the
tail wrapped around to under the chin.
"""
from __future__ import annotations

import math

from PIL import Image

GLOW = (215, 255, 100)
HALO = (120, 170, 40)
STARS = ((3, 3), (9, 1), (13, 6), (19, 2), (30, 10), (1, 10), (22, 11), (29, 1), (16, 11), (6, 7))
CURLED_HEAD = 13  # rows the standing head moves down when the body lies in a ball
CURLED_NOSE = (9, 13 + CURLED_HEAD)


def _put(img, x, y, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((x, y), color)


def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _light(img, x, y, color, amount) -> None:
    """Adds light to what is already there."""
    if 0 <= x < img.width and 0 <= y < img.height:
        old = img.getpixel((x, y))
        img.putpixel((x, y), tuple(min(255, round(old[i] + color[i] * amount)) for i in range(3)))


def firefly(img, x, y, glow: float) -> None:
    """One firefly, glow 0 to 1; near its brightest it has a faint halo."""
    if glow < 0.12:
        return
    if glow > 0.8:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            _light(img, x + dx, y + dy, HALO, 0.4)
    _put(img, x, y, _mix((0, 0, 0), GLOW, glow))


def fireflies(img, step: int, frames: int, spots) -> None:
    """Fireflies drifting in little loops around their spots, each one on its own beat: lit for half of the loop."""
    for i, (bx, by) in enumerate(spots):
        turn = (step / frames + i * 0.37) * 2 * math.pi
        x = bx + round(1.4 * math.cos(turn) * (1 if i % 2 else -1))
        y = by + round(1.2 * math.sin(turn))
        firefly(img, x, y, max(0.0, math.sin(turn * (2 if i % 3 == 0 else 1) + i)))


def sky(img, step: int, moon: tuple[int, int] | None = (26, 5), stars: bool = True) -> None:
    """The stars, each twinkling in its turn, the moon and, once per 16 frames, a shooting star."""
    for i, (x, y) in enumerate(STARS if stars else ()):
        bright = 0.9 if (i * 3 + step // 2) % 8 == 0 else 0.45 if (i * 3 + step // 2) % 8 in (1, 7) else 0.22
        _put(img, x, y, _mix((0, 0, 0), (205, 215, 255), bright))
    if moon:
        cx, cy = moon
        for y in range(cy - 4, cy + 5):
            for x in range(cx - 4, cx + 5):
                if (x - cx) ** 2 + (y - cy) ** 2 <= 12 and (x - cx + 2) ** 2 + (y - cy + 1) ** 2 > 8:
                    _put(img, x, y, (240, 232, 170))
    t = step % 16 - 11
    if 0 <= t < 4:
        for k in range(5):
            _put(img, 3 + t * 5 - k, 1 + t * 2 - round(k * 0.4), _mix((0, 0, 0), (235, 240, 255), (1 - k / 5) ** 1.5))


def visitor(img, step: int, nose: tuple[int, int]) -> None:
    """The curious firefly: down to the nose by frame 5, there until frame 10, then up and away."""
    nx, ny = nose
    t = step % 16
    path = {1: (9, -12), 2: (7, -9), 3: (5, -7), 4: (2, -4), 11: (-2, -4), 12: (-5, -7), 13: (-8, -9), 14: (-10, -13)}
    if t in path:
        dx, dy = path[t]
        firefly(img, nx + dx, ny + dy, 0.95 if t % 2 else 0.6)
    elif 5 <= t <= 10:
        glow = (0.7, 1.0, 0.8, 0.5, 0.9, 1.0)[t - 5]
        for dx in range(-3, 4):
            for dy in range(-3, 3):
                away = math.hypot(dx, dy)
                if 0 < away <= 3.2:
                    _light(img, nx + dx, ny - 1 + dy, (90, 120, 20), glow * (1 - away / 3.6))
        _put(img, nx, ny - 1, _mix((0, 0, 0), (235, 255, 130), glow))


ZED = (["11", "01", "10", "11"], ["111", "001", "010", "100", "111"])


def zeds(img, step: int, x: int, y: int) -> None:
    """Two letters z going up from the sleeper, small and then big, fading out on top."""
    for i in (0, 1):
        t = ((step + i * 8) % 16) / 16
        rows = ZED[0] if t < 0.45 else ZED[1]
        color = _mix((0, 0, 0), (150, 175, 255), min(1.0, t * 6) * (1 - max(0.0, t - 0.5) * 1.8))
        zx, zy = x + round(math.sin(t * 2 * math.pi) * 1.2 + t * 2), y - round(t * 13)
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit == "1":
                    _put(img, zx + rx, zy + ry, color)


def curled(img: Image.Image, kind: str, pal: dict, breath: int, step: int, rosy: bool = True) -> None:
    """The fox or the wolf asleep in a ball (pal: the fox's bigpet coat; the wolf has its own colors)."""
    from . import standfox, standwolf
    wolf = kind == "wolf"
    colors = standwolf.COLORS if wolf else standfox.palette(pal)
    main, shade = colors["O"], colors["D"]
    deep = _mix(shade, (0, 0, 0), 0.3)
    tip = colors["d"] if wolf else colors["W"]
    rise = breath * 0.9  # the side goes up as it breathes in
    cx, cy, rx, ry = 18.5, 24.5 - rise / 2, 12.4, 7.2 + rise / 2
    for y in range(32):  # the back, darker along its edge on the right
        for x in range(32):
            d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
            if d <= 1:
                _put(img, x, y, shade if d > 0.8 and x > 20 else main)
    for x, y in ((22, 20), (23, 21), (24, 22), (24, 23), (24, 24)):  # the bent back leg, drawn by its shadow
        _put(img, x, y, shade)
    for x in range(3, 31):  # the tail around the front, from the hip to under the chin
        t = (30 - x) / 27  # 0 at the hip, 1 at the tip
        middle = 28.6 - 2.6 * max(0.0, 0.25 - t) * 4
        half = 1.2 + 1.5 * math.sin(math.pi * min(1.0, 0.12 + t * 0.8))
        top, bottom = round(middle - half), min(31, round(middle + half))
        for y in range(top, bottom + 1):
            white = t > 0.66 + (0.04 if (y + x) % 3 == 0 else 0)  # a ragged edge where the tip begins
            _put(img, x, y, tip if white else main)
        _put(img, x, bottom, _mix(tip, (90, 90, 110), 0.3) if t > 0.68 else shade)
        if t < 0.66:
            _put(img, x, top - 1, deep if wolf else shade)
    twitch = step % 16 == 11  # an ear shakes as the firefly leaves
    head: dict = {}
    if wolf:
        standwolf._rows(head, standwolf.HEAD, CURLED_HEAD)
        standfox.eyes_(head, CURLED_HEAD, "sleep")
        if rosy:
            head[(3, 10 + CURLED_HEAD)] = head[(14, 10 + CURLED_HEAD)] = "P"
    else:
        standfox._head(head, CURLED_HEAD, "sleep", rosy)
    for (x, y), ch in head.items():
        if twitch and x >= 12 and y <= 2 + CURLED_HEAD:
            x += 1
        _put(img, x, y, colors[ch])
