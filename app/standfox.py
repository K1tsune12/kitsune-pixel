"""
The fox standing, three quarters to the right with the head turned to the viewer: the whole-body look of the fox
(the other animals sit). A V face with white cheeks that flare out, a white bib, slim legs fading into brown socks, paws
included (the far ones darker) and a bushy tail curving up to a white tip.

Its head box is 14 wide: ears at rows 1-5, eyes at rows 7-8 (columns 5-6 and 11-12), the nose at row 13. The space
to the right of the head (columns 18-23, rows 1-8) is free for what floats, and the ground at the bottom right
(columns 23-31, rows 22-30) for what it has with it.
"""
from __future__ import annotations

import math

from PIL import Image

EYE_X = (5, 11)  # left column of each 2x2 eye
EYE_Y = 7


def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def palette(pal: dict) -> dict:
    """The standing fox's colors from a bigpet coat."""
    main, shade, dark = pal["O"], pal["S"], pal["N"]
    sock = _mix(dark, (0, 0, 0), 0.3)
    far_leg = _mix(shade, dark, 0.45)
    return {"O": main, "D": shade, "d": _mix(dark, shade, 0.3), "L": pal["C"], "W": pal["W"],
            "G": _mix(pal["W"], (120, 115, 125), 0.3), "K": pal["K"], "H": (255, 255, 255), "N": pal["K"],
            "R": far_leg, "P": pal["B"], "Y": pal.get("Y", (255, 190, 40)),
            # brown socks, the paw the same tone as the sock; the far legs one step darker. "m" is the one row
            # where the leg fades into the sock.
            "s": _mix(sock, far_leg, 0.12), "S": _mix(sock, (0, 0, 0), 0.22),
            "m": far_leg, "M": _mix(far_leg, sock, 0.5)}


def _span(g, y, x0, x1, ch):
    for x in range(x0, x1 + 1):
        g[(x, y)] = ch


def _head(g, dy: int, eyes: str, rosy: bool) -> None:
    S = lambda y, a, b, ch: _span(g, y + dy, a, b, ch)
    P = lambda x, y, ch: g.__setitem__((x, y + dy), ch)
    for y, (a, b) in {1: (3, 3), 2: (3, 4), 3: (3, 5), 4: (3, 6)}.items():  # ears
        S(y, a, b, "O")
        S(y, 17 - b, 17 - a, "O")
    for x, y in ((3, 1), (14, 1), (3, 2), (14, 2)):
        P(x, y, "d")
    for y, (a, b) in {3: (4, 4), 4: (4, 5), 5: (4, 5)}.items():
        S(y, a, b, "L")
        S(y, 17 - b, 17 - a, "L")
    S(4, 7, 10, "O")
    for y in (5, 6):
        S(y, 3, 14, "O")
    S(5, 4, 5, "L")
    S(5, 12, 13, "L")
    S(4, 8, 9, "D")  # the darker mark on the forehead, like every fox
    S(5, 8, 9, "D")
    for y in (7, 8):
        S(y, 2, 15, "O")
    for y, (w0, o0) in {9: (1, 4), 10: (1, 5), 11: (2, 6), 12: (3, 7)}.items():  # the V and the cheeks
        S(y, w0, o0 - 1, "W")
        S(y, o0, 17 - o0, "O")
        S(y, 18 - o0, 17 - w0, "W")
    for x, y in ((1, 10), (16, 10), (2, 11), (15, 11), (5, 13), (12, 13)):
        P(x, y, "G")
    S(13, 6, 7, "W")
    S(13, 8, 9, "N")
    S(13, 10, 11, "W")
    S(14, 6, 11, "W")
    eyes_(g, dy, eyes)
    if rosy:
        P(4, 10, "P")
        P(13, 10, "P")


def eyes_(g, dy: int, mode: str) -> None:
    """The eyes, mirrored. Modes like bigpet's: open, blink, happy, sleep, half, angry, sad, heart, wide."""
    P = lambda x, y, ch: g.__setitem__((x, y + dy), ch)
    y = EYE_Y
    for side, ex in enumerate(EYE_X):
        outer, inner = (ex, ex + 1) if side == 0 else (ex + 1, ex)
        if mode in ("open", "wide"):  # amber like every fox: the outer half lit, the pupil toward the nose
            P(outer, y, "Y")
            P(outer, y + 1, "Y")
            P(inner, y, "K")
            P(inner, y + 1, "K")
            if mode == "wide":
                P(outer, y - 1, "K")
                P(inner, y - 1, "K")
        elif mode in ("blink", "sleep"):
            P(ex, y + 1, "K")
            P(ex + 1, y + 1, "K")
            if mode == "sleep":
                P(outer + (-1 if side == 0 else 1), y + 1, "K")
        elif mode == "happy":
            P(ex, y, "K")
            P(ex + 1, y, "K")
            P(outer + (-1 if side == 0 else 1), y + 1, "K")
            P(inner + (1 if side == 0 else -1), y + 1, "K")
        elif mode == "half":
            P(ex, y + 1, "K")
            P(ex + 1, y + 1, "K")
            P(outer, y, "D")
            P(inner, y, "D")
        elif mode == "angry":
            P(inner, y, "K")
            P(ex, y + 1, "K")
            P(ex + 1, y + 1, "K")
            P(outer, y + 1, "K")
            P(inner + (1 if side == 0 else -1), y - 1, "D")
        elif mode == "sad":
            P(outer, y, "K")
            P(ex, y + 1, "K")
            P(ex + 1, y + 1, "K")
            P(outer + (-1 if side == 0 else 1), y - 1, "D")
        elif mode == "heart":
            for x in (ex, ex + 1):
                P(x, y, "P")
                P(x, y + 1, "P")
            P(outer + (-1 if side == 0 else 1), y, "P")
            P(inner, y + 1, "P")


def _tail(g, sway: int) -> None:
    by, ty, bx, tx = 19, 3, 24, 28
    for y in range(ty, by + 1):
        t = (by - y) / (by - ty)  # 0 at the hip, 1 at the tip
        cx = bx + (tx - bx) * t + sway * t * t
        w = 1.4 + 2.2 * math.sin(math.pi * min(1.0, t * 0.92 + 0.08))
        a, b = round(cx - w), round(cx + w)
        white = t > 0.74
        _span(g, y, a, b, "W" if white else "O")
        g[(b, y)] = "G" if white else "D"


def _legs(g, specs) -> None:
    for x0, far, y0 in specs:
        for y in range(y0, 26):
            _span(g, y, x0, x0 + 1, "R" if far else "O")
        if not far:
            g[(x0 + 1, y0)] = "D"
        _span(g, 26, x0, x0 + 1, "M" if far else "m")
        for y in (27, 28, 29):
            _span(g, y, x0, x0 + 1, "S" if far else "s")
        _span(g, 30, x0 - 1, x0 + 1, "S" if far else "s")


def grid(eyes: str = "open", breath: int = 0, sway: int = 0, rosy: bool = False) -> dict:
    g: dict = {}
    _tail(g, sway)
    _legs(g, ((17, True, 21), (21, False, 22)))
    _legs(g, ((10, True, 20), (6, False, 20)))
    for y, (a, b) in {13: (13, 16), 14: (12, 18), 15: (11, 20), 16: (11, 21), 17: (10, 22), 18: (10, 23),
                      19: (10, 24), 20: (9, 25), 21: (9, 25), 22: (18, 24), 23: (20, 23)}.items():
        _span(g, y, a, b, "O")
    _span(g, 21, 11, 17, "D")
    for x, y in ((24, 19), (25, 20), (25, 21), (24, 22), (23, 23), (18, 22)):
        g[(x, y)] = "D"
    for y, (a, b) in {15: (5, 10), 16: (5, 10), 17: (5, 10), 18: (5, 9), 19: (5, 9), 20: (6, 9)}.items():
        _span(g, y, a, b, "W")
    _span(g, 21, 6, 8, "G")
    g[(10, 18)] = "G"
    _head(g, breath, eyes, rosy)
    return g


def draw(img: Image.Image, pal: dict, eyes: str, breath: int, sway: int, dy: int = 0, rosy: bool = False) -> None:
    colors = palette(pal)
    width, height = img.size
    for (x, y), ch in grid(eyes, breath, sway, rosy).items():
        if 0 <= x < width and 0 <= y + dy < height:
            img.putpixel((x, y + dy), colors[ch])


# ---------- the face look: a diamond head narrowing to a pointed chin, the nose at its tip ----------

FACE_EYE_ROW = 16  # at head row 0: matches bigpet's eyes (head row 9 with the head at y 7)


def _face_spans() -> dict:
    """The left half (x < 16) of the face at rest, {row: [(x0, x1, key)]}; the right half mirrors it."""
    s: dict = {}

    def add(y, a, b, ch):
        s.setdefault(y, []).append((a, b, ch))

    for i, (a, b) in enumerate(((5, 5), (5, 6), (5, 7), (5, 8), (4, 9), (4, 10), (4, 11), (4, 12))):  # ears
        add(1 + i, a, b, "O")
    for i, (a, b) in enumerate(((6, 6), (6, 7), (6, 8), (6, 9), (6, 9), (7, 10))):
        add(3 + i, a, b, "L")
    add(1, 5, 5, "d")
    add(2, 5, 6, "d")
    add(7, 13, 15, "O")
    for y in range(8, 15):
        add(y, 3 if y < 11 else 2, 15, "O")
    for y, (a, b) in {14: (2, 3), 15: (1, 4), 16: (0, 5), 17: (1, 6), 18: (1, 7), 19: (2, 8), 20: (3, 9),
                      21: (4, 10), 22: (6, 11), 23: (8, 12), 24: (10, 13), 25: (12, 13)}.items():
        add(y, a, 15, "O")
        add(y, a, b, "W")
    add(16, 0, 0, "G")
    add(18, 1, 1, "G")
    add(22, 6, 6, "G")
    add(24, 14, 15, "K")
    add(25, 14, 15, "K")
    add(26, 13, 15, "W")
    for y in (9, 10, 11):  # the darker mark on the forehead, like every fox
        add(y, 15, 15, "D")
    return s


_FACE = _face_spans()


def draw_face(img: Image.Image, pal: dict, dy: int = 0, mark: bool = True) -> None:
    """The fox's face with its eyes open (bigpet.draw_eyes paints the other moods over them). dy moves it down;
    mark off leaves out the dark mark on the forehead."""
    colors = palette(pal)
    width, height = img.size

    def put(x, y, ch):
        if 0 <= x < width and 0 <= y + dy < height:
            img.putpixel((x, y + dy), colors[ch])

    for y, items in _FACE.items():
        for x0, x1, ch in items:
            if ch == "D" and not mark:
                continue
            for x in range(x0, x1 + 1):
                put(x, y, ch)
                put(31 - x, y, ch)
    for y in range(FACE_EYE_ROW, FACE_EYE_ROW + 3):  # amber eyes: the outer column lit, the pupil toward the nose
        put(10, y, "Y")
        put(21, y, "Y")
        put(11, y, "K")
        put(20, y, "K")
