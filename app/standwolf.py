"""
The gray wolf standing, facing the viewer: the whole-body look of the wolf. Upright ears with golden insides, amber
eyes, a darker brow, tufts of fur sticking out of the cheeks, a light muzzle down to a black nose, a white chest,
four legs darker at the feet and a bushy tail curving up on the right with a dark tip.

It shares the standing fox's head box (see standfox): ears at rows 1-5, eyes at rows 7-8 (columns 5-6 and 11-12),
the nose by row 11, the free space right of the head and the ground at the bottom right. So everything the standing
pet wears or holds fits it too.
"""
from __future__ import annotations

import math

from PIL import Image

from . import standfox

COLORS = {"O": (128, 130, 138), "D": (94, 96, 104), "d": (66, 68, 76), "L": (236, 182, 72), "G": (176, 178, 186),
          "W": (226, 227, 232), "K": (20, 20, 24), "H": (255, 255, 255), "Y": (242, 172, 40), "R": (86, 88, 96),
          "B": (52, 52, 58), "T": (104, 106, 114), "P": (255, 150, 180)}

# left halves (x 0..8), mirrored to 17 - x
HEAD = {
    1: "...d.....",
    2: "...dO....",
    3: "...OLO...",
    4: "...OLLOOD",
    5: "..OOLLODD",
    6: "..OOOOODD",
    7: ".OOOOKKOO",
    8: ".OOOOKKOG",
    9: "OOWWGGGGG",
    10: ".OWWWGGGG",
    11: "OOWWWGGKK",
    12: "..OWWWGGK",
    13: "...OWWWWW",
    14: "....OOWWW",
}
BODY = {
    15: "...OOOWWW",
    16: "..OOOOWWW",
    17: "..OOOOGWW",
    18: "..OOOOOWW",
    19: "..OOOOOGW",
    20: "..OOOOOOG",
    21: "..DOOOOOO",
    22: "..DDOOOOO",
    23: "...OO.TT.",
    24: "...OO.TT.",
    25: "...OO.TT.",
    26: "...OD.TT.",
    27: "...RR.BB.",
    28: "...RR.BB.",
    29: "...RR.BB.",
    30: "..RRR.BB.",
}


def _rows(g: dict, rows: dict, dy: int = 0) -> None:
    for y, row in rows.items():
        for x, ch in enumerate(row):
            if ch != ".":
                g[(x, y + dy)] = ch
                g[(17 - x, y + dy)] = ch


def _tail(g: dict, sway: int) -> None:
    by, ty, bx, tx = 22, 10, 16, 23
    for y in range(ty, by + 1):
        t = (by - y) / (by - ty)  # 0 at the hip, 1 at the tip
        cx = bx + (tx - bx) * t + sway * t * t
        w = 1.2 + 2.0 * math.sin(math.pi * min(1.0, t * 0.9 + 0.1))
        a, b = round(cx - w), round(cx + w)
        for x in range(a, b + 1):
            g[(x, y)] = "d" if t > 0.85 else "O"
        if t <= 0.85:
            g[(b, y)] = "D"
            g[(a, y)] = "G" if t < 0.8 else "O"


def grid(eyes: str = "open", breath: int = 0, sway: int = 0, rosy: bool = False) -> dict:
    g: dict = {}
    _tail(g, sway)
    _rows(g, BODY)
    _rows(g, HEAD, breath)
    standfox.eyes_(g, breath, eyes)
    if eyes in ("open", "wide"):  # amber eyes: the outer half lights up, the inner half is the pupil
        for outer in (5, 12):
            g[(outer, 7 + breath)] = "Y"
            g[(outer, 8 + breath)] = "Y"
    if rosy:
        g[(3, 10 + breath)] = "P"
        g[(14, 10 + breath)] = "P"
    return g


# ---------- the face look: the canine diamond face of the standing fox, in the wolf's coat ----------

FACE_PALETTE = {"O": COLORS["O"], "S": COLORS["D"], "N": COLORS["d"], "C": COLORS["L"], "W": COLORS["W"],
                "K": COLORS["K"], "B": COLORS["P"]}
BROW, BROW_DARK = (100, 102, 110), (78, 80, 88)


def draw_face(img: Image.Image, dy: int = 0) -> None:
    """The wolf's big face with its eyes open (bigpet.draw_eyes paints the other moods over them): golden ear
    insides, a darker brow coming down the forehead in a V, amber eyes under a dark line, white cheeks."""
    standfox.draw_face(img, FACE_PALETTE, dy)
    width, height = img.size

    def put(x, y, color):
        for px in (x, 31 - x):
            if 0 <= px < width and 0 <= y + dy < height:
                img.putpixel((px, y + dy), color)

    def get(x, y):
        return img.getpixel((x, y + dy)) if 0 <= y + dy < height else None

    for y, (a, b) in {7: (13, 15), 8: (12, 15), 9: (12, 15), 10: (13, 15), 11: (14, 15), 12: (15, 15)}.items():
        for x in range(a, b + 1):
            if get(x, y) == COLORS["O"]:
                put(x, y, BROW)
    for y in (9, 10, 11):  # the deeper line down the middle of the brow
        put(15, y, standfox.palette(FACE_PALETTE)["D"])
    eye = standfox.FACE_EYE_ROW
    for y in range(eye, eye + 3):
        put(10, y, COLORS["Y"])
        put(11, y, COLORS["K"])
    for x in (9, 10, 11):
        put(x, eye - 1, BROW_DARK)


def draw(img: Image.Image, pal: dict | None, eyes: str, breath: int, sway: int, dy: int = 0,
         rosy: bool = False) -> None:
    """pal is ignored: the wolf keeps its own coat (the argument matches standfox.draw)."""
    width, height = img.size
    for (x, y), ch in grid(eyes, breath, sway, rosy).items():
        if 0 <= x < width and 0 <= y + dy < height:
            img.putpixel((x, y + dy), COLORS[ch])
