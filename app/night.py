"""
The night around a character that sleeps: tonight's moon, twinkling stars, a shooting star now and then, and fireflies.
One of the fireflies is curious: it comes down, sits on the sleeper's nose for a moment, lighting it up, until
the sleeper shakes its head and scares it away.

The standing fox and wolf do not sleep on their feet: curled() draws them lying in a ball, the head on the paws and the
tail wrapped around to under the chin.
"""
from __future__ import annotations

import math

from PIL import Image

from . import moon as moons

FRAMES, FRAME_MS = 72, 160  # the night's loop: long and smooth enough for the fireflies to cross the whole panel
WET = ("rain", "storm", "snow")  # no firefly flies in this weather
STEPS = 48  # the same loop in steps of the sleeper, which breathes every 16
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


def _free(img, x, y, over) -> bool:
    """Whether a firefly may light this LED: an unlit one, or one inside the box over (everywhere without a box)."""
    return not over or img.getpixel((x, y)) == (0, 0, 0) or (over[0] <= x < over[2] and over[1] <= y < over[3])


def _light(img, x, y, color, amount, over=None) -> None:
    """Adds light to what is already there."""
    if 0 <= x < img.width and 0 <= y < img.height and _free(img, x, y, over):
        old = img.getpixel((x, y))
        img.putpixel((x, y), tuple(min(255, round(old[i] + color[i] * amount)) for i in range(3)))


def firefly(img, x, y, glow: float, over=None) -> None:
    """One firefly, glow 0 to 1; near its brightest it has a faint halo."""
    if glow < 0.12:
        return
    if glow > 0.8:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            _light(img, x + dx, y + dy, HALO, 0.4, over)
    if 0 <= x < img.width and 0 <= y < img.height:  # over the sleeper, a dim one is a soft light, not a dark dot
        _put(img, x, y, _mix(img.getpixel((x, y)), GLOW, glow))


# the routes of the fireflies over the whole panel, each closed so the loop has no jump:
# (start, rows it centers on, rows it swings, times it goes up and down, way round, in front of the sleeper)
ROUTES = ((0.00, 9, 8, 2, 1, False), (0.30, 18, 12, 1, -1, True), (0.55, 13, 12, 1, 1, False),
          (0.78, 22, 8, 2, -1, True), (0.15, 7, 6, 3, -1, False))


def _route(i: int, u: float) -> tuple[float, float]:
    start, middle, swing, waves, way, _ = ROUTES[i]
    turn = 2 * math.pi * (u * way + start)
    return 15.5 + 15.5 * math.sin(turn), middle + swing * math.sin(2 * math.pi * (u * waves + start * 1.7))


def fireflies(img, frame: int, front: bool, count: int = 5, over=None) -> None:
    """Fireflies crossing the panel from side to side, up and down, over the night's FRAMES. Their light breathes as
    they fly and leaves a short trail. front: the ones in front of the sleeper, or the ones that go behind it.
    over: where they may be drawn besides unlit LEDs, a box (x0, y0, x1, y1); by default anywhere."""
    for i, route in enumerate(ROUTES[:count]):
        if route[5] != front:
            continue
        for back in (2, 1, 0):  # the trail first, so the firefly ends on top
            u = ((frame - back) % FRAMES) / FRAMES
            x, y = (round(v) for v in _route(i, u))
            if not (0 <= x < img.width and 0 <= y < img.height):
                continue
            if not _free(img, x, y, over):
                continue  # behind the clock's digits
            glow = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(2 * math.pi * (u * (3 + i % 2) + i * 0.29)))
            if back == 0:
                firefly(img, x, y, glow, over)
            elif img.getpixel((x, y)) == (0, 0, 0):
                _put(img, x, y, _mix((0, 0, 0), HALO, glow * (0.5 if back == 1 else 0.22)))


def sky(img, step: float, moon: tuple[int, int] | None = (26, 5), stars: bool = True,
        look=None) -> None:
    """The stars, each twinkling in its turn, the moon (look: its phase) and a shooting star (step: 0 to STEPS over the
    night)."""
    slow = int(step) // 2
    for i, (x, y) in enumerate(STARS if stars else ()):
        bright = 0.9 if (i * 3 + slow) % 8 == 0 else 0.45 if (i * 3 + slow) % 8 in (1, 7) else 0.22
        _put(img, x, y, _mix((0, 0, 0), (205, 215, 255), bright))
    if moon:
        moons.draw(img, *moon, 3.5, look)
    t = step % STEPS - STEPS + 5
    if 0 <= t < 5:
        for k in range(5):
            x, y = round(3 + t * 5) - k, round(1 + t * 2 - k * 0.4)
            _put(img, x, y, _mix((0, 0, 0), (235, 240, 255), (1 - k / 5) ** 1.5))


LANDS, LEAVES = 27, 43  # the frames in which the curious firefly sits on the nose
TWITCH = (35, 36, 39)  # an ear shakes, which does not impress it...
SHAKE = {43: -1, 44: 1, 45: -1, 46: 1}  # ...so the whole head does, and off it goes: how far, in each frame


def nudge(img, before, dx: int, bottom: int) -> None:
    """Moves what was drawn since before, down to that row, to the side: a shake of the head."""
    drawn = img.copy()
    for y in range(min(bottom, img.height)):
        for x in range(img.width):
            img.putpixel((x, y), before.getpixel((x, y)))
        for x in range(img.width):
            if 0 <= x + dx < img.width and drawn.getpixel((x, y)) != before.getpixel((x, y)):
                img.putpixel((x + dx, y), drawn.getpixel((x, y)))


def visitor(img, frame: int, nose: tuple[int, int], over=None) -> None:
    """The curious firefly: in from the right, a turn over the whole panel, down to the nose, then away to the left."""
    nx, ny = nose[0], nose[1] - 1
    if LANDS <= frame <= LEAVES:
        glow = 0.75 + 0.25 * math.sin((frame - LANDS) * 1.05)
        for dx in range(-3, 4):
            for dy in range(-3, 3):
                away = math.hypot(dx, dy)
                if 0 < away <= 3.2:
                    _light(img, nx + dx, ny + dy, (90, 120, 20), glow * (1 - away / 3.6), over)
        _put(img, nx, ny, _mix((0, 0, 0), (235, 255, 130), glow))
        return
    arriving = frame < LANDS
    points = ((34, 12), (27, 3), (16, 7), (5, 4), (3, 14), (nx + 1, ny - 4), (nx, ny)) if arriving else \
        ((nx, ny), (nx + 6, ny - 6), (25, 12), (20, 3), (9, 5), (-4, 12))
    for back in (2, 1, 0):
        at = frame - back
        if at < 0 or (not arriving and at <= LEAVES):
            continue
        t = at / LANDS if arriving else 1 - (1 - (at - LEAVES) / (FRAMES - LEAVES)) ** 1.4  # startled
        x, y = (round(v) for v in _spline(points, t))
        if not (0 <= x < img.width and 0 <= y < img.height):
            continue
        if not _free(img, x, y, over):
            continue
        if back == 0:
            firefly(img, x, y, 0.95, over)
        elif img.getpixel((x, y)) == (0, 0, 0):
            _put(img, x, y, _mix((0, 0, 0), HALO, 0.6 if back == 1 else 0.28))


def _spline(points, t: float) -> tuple[float, float]:
    """A smooth curve through the points (Catmull-Rom), t 0 to 1."""
    at = min(max(t, 0.0), 0.9999) * (len(points) - 1)
    i, f = int(at), at - int(at)
    p = [points[min(max(k, 0), len(points) - 1)] for k in (i - 1, i, i + 1, i + 2)]
    return tuple(0.5 * (2 * p[1][a] + (p[2][a] - p[0][a]) * f
                        + (2 * p[0][a] - 5 * p[1][a] + 4 * p[2][a] - p[3][a]) * f * f
                        + (3 * p[1][a] - p[0][a] - 3 * p[2][a] + p[3][a]) * f ** 3) for a in (0, 1))


ZED = (["11", "01", "10", "11"], ["111", "001", "010", "100", "111"])


def zz(img, frame: int, small: tuple[int, int], big: tuple[int, int] | None) -> None:
    """The two letters z of the small characters, side by side and taking turns: each is drawn whole, big enough to
    read as a z. They float up and down by a pixel, and no drop of rain shows through them."""
    for i, (spot, rows) in enumerate(((small, ["1111", "0010", "0100", "1111"]),
                                      (big, ["11111", "00010", "00100", "01000", "11111"]))):
        if spot is None:
            continue
        wave = 0.5 + 0.5 * math.sin(2 * math.pi * (frame / (FRAMES / 3) - i * 0.3))
        color = _mix((0, 0, 0), (170, 190, 255), 0.35 + 0.65 * wave)
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                _put(img, spot[0] + rx, spot[1] + ry - round(wave), color if bit == "1" else (0, 0, 0))


def zeds(img, step: float, x: int, y: int) -> None:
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


def curled(img: Image.Image, kind: str, pal: dict, breath: int, twitch: bool = False, rosy: bool = True,
           dx: int = 0) -> None:
    """The fox or the wolf asleep in a ball (pal: the fox's bigpet coat; the wolf has its own colors). twitch: an ear
    shakes. dx: the head, to the side."""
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
        _put(img, x + dx, y, colors[ch])
