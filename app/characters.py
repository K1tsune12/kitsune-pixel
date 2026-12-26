"""
The characters of the app's own screens (fox clock, fox weather, fox timer), all original pixel art at 16x16, and
the little things they wear or do as the weather and the hour change.

Every character says where its eyes, the top of its head and its neck are, so the same accessories fit all of them.
The user's own mascot (made on the gamer page) can stand in too; it has no known eyes, so it skips the eye tricks.
"""
from __future__ import annotations

import base64
import math
import random
import re

from PIL import Image

from . import samples

# eyes: (row, left eye column, right eye column), each eye 2x2; hat: the row a hat band sits on; neck: scarf row
CHARACTERS = {
    "fox": {
        "name": "Raposa",
        "art": samples.FOX,
        "colors": samples.FOX_COLORS,
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "arctic": {
        "name": "Raposa do ártico",
        "art": samples.FOX,
        "colors": {"O": (215, 230, 245), "S": (180, 198, 222), "d": (120, 140, 175), "P": (140, 185, 255),
                   "W": (255, 255, 255), "K": (20, 30, 60), "Y": (90, 160, 240)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "violet": {
        "name": "Raposa roxa",
        "art": samples.FOX,
        "colors": {"O": (150, 80, 235), "S": (115, 55, 195), "d": (60, 25, 110), "P": (255, 120, 210),
                   "W": (235, 215, 255), "K": (25, 8, 40), "Y": (255, 200, 90)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "fennec": {
        "name": "Feneco",
        "art": [
            "O..............O",
            "OO............OO",
            "OPO..........OPO",
            "OPPO........OPPO",
            ".OPPOOOOOOOOPPO.",
            ".OOOOOOOOOOOOOO.",
            "OOOOOOOOOOOOOOOO",
            "OOOKKOOOOOOKKOOO",
            "OOOKKOOOOOOKKOOO",
            "WOOOOOOOOOOOOOOW",
            "WWOOOOOOOOOOOOWW",
            ".WWWOOOOOOOOWWW.",
            "..WWWWWKKWWWWW..",
            "...WWWWWWWWWW...",
            ".....WWWWWW.....",
            "................",
        ],
        "colors": {"O": (235, 185, 110), "P": (255, 160, 140), "W": (255, 245, 225), "K": (40, 20, 10)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "cat": {
        "name": "Gato",
        "art": [
            "................",
            ".O............O.",
            ".OO..........OO.",
            ".OPO........OPO.",
            ".OPPOOOOOOOOPPO.",
            ".OODOOODDOOODOO.",
            "OOOOOOODDOOOOOOO",
            "OOOYYOOOOOOYYOOO",
            "OOOYKOOOOOOYKOOO",
            "OOOOOOOOOOOOOOOO",
            "LLOOOOOPPOOOOOLL",
            ".OLOOOWOOWOOOLO.",
            "..OOOOOWWOOOOO..",
            "...OOOOOOOOOO...",
            ".....OOOOOO.....",
            "................",
        ],
        "colors": {"O": (120, 120, 145), "D": (75, 75, 95), "P": (255, 140, 170), "Y": (190, 235, 80),
                   "K": (15, 15, 20), "W": (235, 235, 245), "L": (210, 210, 225)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "bunny": {
        "name": "Coelho",
        "art": [
            "...OO......OO...",
            "...OPO....OPO...",
            "...OPO....OPO...",
            "...OPO....OPO...",
            "...OOO....OOO...",
            "..OOOOOOOOOOOO..",
            ".OOOOOOOOOOOOOO.",
            ".OOKKOOOOOOKKOO.",
            ".OOKKOOOOOOKKOO.",
            ".OPOOOOOOOOOOPO.",
            ".OOOOOOPPOOOOOO.",
            "..OOOOOMMOOOOO..",
            "...OOOOOOOOOO...",
            "....OOOOOOOO....",
            "................",
            "................",
        ],
        "colors": {"O": (245, 245, 252), "P": (255, 150, 190), "K": (30, 20, 40), "M": (200, 110, 140)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 12,
    },
    "frog": {
        "name": "Sapo",
        "art": [
            "................",
            "................",
            "..GGGG....GGGG..",
            ".GWWWWG..GWWWWG.",
            ".GWKKWGGGGWKKWG.",
            ".GWKKWGGGGWKKWG.",
            ".GGWWGGGGGGWWGG.",
            "GGGGGGGGGGGGGGGG",
            "GGGGGGGGGGGGGGGG",
            "GPGGGGGGGGGGGGPG",
            "GGDDDDDDDDDDDDGG",
            ".GGGGGGGGGGGGGG.",
            ".LLGGLLLLLLGGLL.",
            "..LLLLLLLLLLLL..",
            "...GG......GG...",
            "................",
        ],
        "colors": {"G": (80, 200, 90), "W": (240, 250, 240), "K": (15, 25, 15), "P": (255, 140, 160),
                   "D": (30, 110, 45), "L": (190, 240, 150)},
        "eyes": (4, 3, 11), "skin": "W", "eye": "K", "hat": 2, "neck": 11,
    },
    "wolf": {
        "name": "Lobo cinza",
        "art": [
            "..d..........d..",
            "..dO........Od..",
            "..OLO......OLO..",
            "..OLLOODDOOLLO..",
            ".OOLLODDDDOLLOO.",
            ".OOOOODDDDOOOOO.",
            "OOOOOOODDOOOOOOO",
            "OOOYKOOOOOOKYOOO",
            "OOOYKGGGGGGKYOOO",
            "OOWWGGGGGGGGWWOO",
            "OOWWWGGGGGGWWWOO",
            ".OOWWWKKKKWWWOO.",
            "O.OOWWWKKWWWOO.O",
            "...OOWWWWWWOO...",
            ".....OWWWWO.....",
            "................",
        ],
        "colors": {"O": (128, 130, 138), "D": (94, 96, 104), "d": (66, 68, 76), "L": (236, 182, 72),
                   "G": (176, 178, 186), "W": (226, 227, 232), "K": (20, 20, 24), "Y": (242, 172, 40)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 4, "neck": 13,
    },
    "penguin": {
        "name": "Pinguim",
        "art": [
            "................",
            ".....KKKKKK.....",
            "...KKKKKKKKKK...",
            "..KKKKKKKKKKKK..",
            ".KKKKKKKKKKKKKK.",
            ".KKKWWWKKWWWKKK.",
            ".KKWWWWWWWWWWKK.",
            ".KWEEWWWWWWEEWK.",
            ".KWEEWWWWWWEEWK.",
            ".KWWWWYYYYWWWWK.",
            ".KWWPWWYYWWWPWK.",
            ".KWWWWWWWWWWWWK.",
            "..KWWWWWWWWWWK..",
            "...KWWWWWWWWK...",
            "....YY....YY....",
            "................",
        ],
        "colors": {"K": (45, 60, 110), "W": (240, 245, 255), "E": (10, 10, 25), "Y": (255, 160, 40),
                   "P": (255, 150, 180)},
        "eyes": (7, 3, 11), "skin": "W", "eye": "E", "hat": 4, "neck": 12,
    },
}
ORDER = ("fox", "arctic", "violet", "fennec", "wolf", "cat", "bunny", "frog", "penguin")
MASCOT = "mascot"
# the frame the lightning strikes on every fox screen (it shows on this one and the next)
BOLT_STEP = 4


GENERATED = re.compile(r"^g\d{1,9}$")


def clean(value) -> str:
    value = str(value or "")
    return value if value in CHARACTERS or value == MASCOT or GENERATED.match(value) else "fox"


# ---------- generated pets: a real animal (species, coat and name) from one number ----------

# the 16x16 look of each species: ears, muzzle, head pattern, mouth
SMALL = {"fox": ("pointy", "muzzle", "none", "nose"), "fennec": ("pointy", "muzzle", "none", "nose"),
         "cat": ("pointy", "cheeks", "none", "cat"), "dog": ("round", "muzzle", "none", "nose"),
         "shiba": ("pointy", "muzzle", "none", "nose"), "husky": ("pointy", "muzzle", "mask", "nose"),
         "wolf": ("pointy", "muzzle", "none", "nose"),
         "bunny": ("long", "plain", "none", "cat"), "lop": ("round", "plain", "none", "cat"),
         "bear": ("round", "muzzle", "none", "nose"), "panda": ("round", "muzzle", "mask", "nose"),
         "redpanda": ("round", "cheeks", "mask", "nose"), "raccoon": ("round", "muzzle", "mask", "nose"),
         "hamster": ("round", "cheeks", "none", "cat"), "mouse": ("round", "plain", "none", "cat"),
         "koala": ("round", "plain", "none", "nose"), "pig": ("pointy", "plain", "none", "snout"),
         "cow": ("horns", "muzzle", "spots", "snout"), "lion": ("round", "muzzle", "none", "nose"),
         "tiger": ("round", "cheeks", "stripes", "cat"), "monkey": ("round", "muzzle", "none", "nose"),
         "squirrel": ("tufts", "muzzle", "none", "cat"), "deer": ("horns", "muzzle", "none", "nose"),
         "sheep": ("round", "plain", "none", "nose"), "owl": ("tufts", "plain", "none", "beak"),
         "penguin": ("none", "belly", "none", "beak"), "frog": ("none", "belly", "none", "smile")}


def generate(seed: int) -> dict:
    """
    A real animal from a seed: bigpet picks the species, the coat and the name, and this draws its 16x16 face for
    the clock, the weather and the pickers (the pet screen draws the big one). The same number always gives the
    same animal. The eyes sit where the other characters have them (rows 7-8, columns 3-4 and 11-12), so hats,
    glasses and the moods fit it too.
    """
    from . import bigpet
    animal = bigpet.animal(seed)
    pal = animal["palette"]
    ears, muzzle, pattern, mouth = SMALL.get(animal["species"], SMALL["fox"])
    if pal.get("marks") in ("stripes", "spots"):
        pattern = pal["marks"]
    colors = {"O": pal["O"], "D": pal.get("M1", pal["N"]), "W": pal["L"] if muzzle == "muzzle" else pal["W"],
              "P": pal["C"] if ears != "horns" else pal["P"], "K": pal["K"], "Y": pal["Y"], "H": (255, 255, 255),
              "E": pal["E"]}
    rnd = random.Random(int(seed))
    grid = [["."] * 16 for _ in range(16)]
    cy, rx, ry = 9.0, 7.0, 5.6
    for y in range(16):
        for x in range(16):
            if ((x - 7.5) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                grid[y][x] = "O"
    for y in (7, 8):  # the eyes always sit on the head
        for x in range(1, 15):
            grid[y][x] = "O"
    top = min(y for y in range(16) if grid[y][7] == "O")
    bottom = max(y for y in range(16) if grid[y][7] == "O")

    def put(x, y, ch):
        if 0 <= x < 16 and 0 <= y < 16:
            grid[y][x] = ch

    if ears == "pointy":
        for i in range(4):
            for x in range(1, 2 + i):
                put(x + 1, top - 3 + i, "E")
                put(14 - x, top - 3 + i, "E")
        for i in (1, 2):
            put(2 + i // 2, top - 3 + i + 1, "P")
            put(13 - i // 2, top - 3 + i + 1, "P")
    elif ears == "round":
        for cx in (3, 12):
            for y in range(top - 3, top + 1):
                for x in range(cx - 2, cx + 3):
                    if (x - cx) ** 2 + (y - (top - 1)) ** 2 <= 4.5:
                        put(x, y, "E")
            put(cx, top - 1, "P")
    elif ears == "long":
        for cx in (4, 11):
            for y in range(max(0, top - 5), top + 1):
                put(cx, y, "E")
                put(cx + (1 if cx < 8 else -1), y, "E")
            for y in range(max(0, top - 4), top):
                put(cx + (1 if cx < 8 else -1), y, "P")
    elif ears == "horns":
        for cx, lean in ((4, -1), (11, 1)):
            put(cx, top - 1, "W")
            put(cx, top - 2, "W")
            put(cx + lean, top - 3, "W")
    elif ears == "antenna":
        for y in range(max(1, top - 3), top):
            put(7, y, "D")
        put(7, max(0, top - 4), "P")
        put(8, max(0, top - 4), "P")
        put(8, max(1, top - 3), "P")
    elif ears == "tufts":
        for x, y in ((3, top - 1), (2, top - 2), (4, top - 1), (12, top - 1), (13, top - 2), (11, top - 1)):
            put(x, y, "D")

    for y in range(16):
        for x in range(16):
            if grid[y][x] != "O" or y < 9:
                continue
            if muzzle == "muzzle" and 10 <= y < bottom and abs(x - 7.5) < (3.0 if y > 10 else 2.0):
                grid[y][x] = "W"
            elif muzzle == "cheeks" and y in (9, 10, 11) and (x <= 2 or x >= 13):
                grid[y][x] = "W"
            elif muzzle == "belly" and y >= bottom - 2:
                grid[y][x] = "W"

    if pattern == "stripes":
        for x in (6, 9):
            put(x, top + 1, "D")
        put(7, top, "D")
        put(8, top, "D")
    elif pattern == "spots":
        spots = [(x, y) for y in range(top, 6) for x in range(2, 14) if grid[y][x] == "O"]
        spots += [(x, y) for y in range(10, bottom) for x in (1, 2, 13, 14) if grid[y][x] == "O"]
        for x, y in rnd.sample(spots, min(3, len(spots))):
            put(x, y, "D")
    elif pattern == "star":
        for x, y in ((7, top + 1), (8, top + 1), (7, top), (8, top + 2)):
            if grid[y][x] == "O":
                put(x, y, "W")
    elif pattern == "mask":
        for x in list(range(2, 6)) + list(range(10, 14)):
            if grid[6][x] == "O":
                put(x, 6, "D")
            if grid[9][x] == "O":
                put(x, 9, "D")

    if mouth == "nose":
        put(7, 10, "K")
        put(8, 10, "K")
    elif mouth == "cat":
        put(7, 10, "P")
        put(8, 10, "P")
        put(6, 11, "K")
        put(9, 11, "K")
        put(7, 12, "K") if grid[12][7] != "." else None
        put(8, 12, "K") if grid[12][8] != "." else None
    elif mouth == "snout":
        for x, y in ((6, 10), (7, 10), (8, 10), (9, 10), (6, 11), (9, 11)):
            put(x, y, "P")
        put(7, 11, "K")
        put(8, 11, "K")
    elif mouth == "beak":
        for x, y in ((7, 10), (8, 10), (7, 11), (8, 11)):
            put(x, y, "Y")
    elif mouth == "fangs":
        for x in range(6, 10):
            put(x, 11, "K")
        put(6, 12, "H")
        put(9, 12, "H")
    elif mouth == "smile":
        put(6, 11, "K")
        put(9, 11, "K")
        put(7, 12, "K")
        put(8, 12, "K")
    for x0 in (3, 11):  # the eyes, with a little shine
        for dx in (0, 1):
            for dy in (0, 1):
                put(x0 + dx, 7 + dy, "K")
        put(x0 + 1, 7, "H")
    return {"name": animal["name"], "species": animal["label"], "art": ["".join(row) for row in grid],
            "colors": colors,
            "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": max(1, top + 1), "neck": min(15, bottom - 1)}


_generated_cache: dict[str, dict] = {}


def spec_of(name: str) -> dict:
    """The drawing of a built-in or a generated character."""
    if name in CHARACTERS:
        return CHARACTERS[name]
    if GENERATED.match(name or ""):
        if name not in _generated_cache:
            _generated_cache[name] = generate(int(name[1:]))
        return _generated_cache[name]
    return CHARACTERS["fox"]


def new_seed() -> int:
    return random.SystemRandom().randrange(1, 10 ** 9)


def display_name(name: str) -> str:
    if name == MASCOT:
        return "Meu mascote"
    return spec_of(name)["name"]


def sprite(name: str, blink: bool = False, mascot: Image.Image | None = None) -> Image.Image:
    """The character as a 16x16 RGBA picture (the mascot falls back to the fox when there is none)."""
    if name == MASCOT:
        if mascot is not None:
            return mascot.convert("RGBA").resize((16, 16), Image.Resampling.NEAREST)
        name = "fox"
    spec = spec_of(name)
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y, row in enumerate(spec["art"]):
        for x, ch in enumerate(row):
            if ch in spec["colors"]:
                img.putpixel((x, y), spec["colors"][ch] + (255,))
    if blink:
        _close_eyes(img, spec)
    return img


def _close_eyes(img: Image.Image, spec: dict) -> None:
    row, left, right = spec["eyes"]
    skin = spec["colors"][spec["skin"]] + (255,)
    eye = spec["colors"][spec["eye"]] + (255,)
    for x0 in (left, right):
        for dy in (0, 1):
            for dx in (0, 1):
                img.putpixel((x0 + dx, row + dy), skin)
        for dx in (-1, 0, 1, 2):  # a closed eye: one line, a little wider than the open one
            if 0 <= x0 + dx < 16:
                img.putpixel((x0 + dx, row + 1), eye)


def info(name: str) -> dict:
    """Where the accessories go; the mascot gets fox-like guesses and no eyes."""
    if name in CHARACTERS or GENERATED.match(name or ""):
        spec = spec_of(name)
        return {"eyes": spec["eyes"], "hat": spec["hat"], "neck": spec["neck"]}
    return {"eyes": None, "hat": 4, "neck": 13}


def main_color(name: str, mascot: Image.Image | None = None) -> tuple[int, int, int]:
    """The color most of the character is painted in (the clock face uses it)."""
    picture = sprite(name, mascot=mascot)
    counts: dict[tuple, int] = {}
    for pixel in picture.getdata():
        if pixel[3] and sum(pixel[:3]) > 90:
            counts[pixel[:3]] = counts.get(pixel[:3], 0) + 1
    return max(counts, key=counts.get) if counts else (255, 120, 30)


def catalog(mascot: Image.Image | None = None, pets: list | None = None) -> list[dict]:
    """For the pages: id, name and a 16x16 RGB thumbnail (on black) of every character, the generated pets last."""
    out = []
    names = list(ORDER) + ([MASCOT] if mascot is not None else [])
    names += [p for p in (pets or []) if GENERATED.match(str(p))]
    for name in names:
        picture = Image.new("RGB", (16, 16), (0, 0, 0))
        art = sprite(name, mascot=mascot)
        picture.paste(art.convert("RGB"), (0, 0), art)
        out.append({"id": name, "name": display_name(name), "generated": bool(GENERATED.match(name)),
                    "species": spec_of(name).get("species", "") if GENERATED.match(name) else "",
                    "rgb": base64.b64encode(picture.tobytes()).decode("ascii")})
    return out


# ---------- accessories and reactions, drawn on a canvas around a character placed at (x, y) ----------

def _put(img: Image.Image, x: int, y: int, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), tuple(int(c) for c in color[:3]))


def place(img: Image.Image, name: str, x: int, y: int, blink: bool = False, mascot=None) -> None:
    art = sprite(name, blink, mascot)
    img.paste(art.convert("RGB"), (x, y), art)


GLINT, GLINT_TRAIL, GLINT_STAR = (255, 255, 255), (205, 205, 220), (185, 185, 205)


def glint(put, lenses: list, top: int, step: int, star: tuple[int, int]) -> None:
    """
    The sun catching the sunglasses: a light runs across the top of every lens at once, one pixel a step, then a
    little star blinks at the outer corner. Steps past that leave the lenses alone until the loop comes back.
    """
    for xs in lenses:
        if step < len(xs):
            put(xs[step], top, GLINT)
            if step:
                put(xs[step - 1], top + 1, GLINT_TRAIL)
    if step == len(lenses[0]):
        sx, sy = star
        put(sx, sy, GLINT)
        for ax, ay in ((sx - 1, sy), (sx + 1, sy), (sx, sy - 1), (sx, sy + 1)):
            put(ax, ay, GLINT_STAR)


def sunglasses(img: Image.Image, name: str, x: int, y: int, step: int | None = None) -> None:
    eyes = info(name)["eyes"]
    if not eyes:
        return
    row, left, right = eyes
    lens, shine = (20, 20, 30), (120, 120, 150)  # the same black lenses as the standing fox's
    for x0 in (left, right):
        for dx in (-1, 0, 1, 2):
            for dy in (0, 1):
                _put(img, x + x0 + dx, y + row + dy, lens)
        _put(img, x + x0 - 1, y + row, shine)
    for bx in range(left + 3, right - 1):
        _put(img, x + bx, y + row, lens)
    for bx in (left - 2, right + 3):  # the arms, out to the sides of the head
        _put(img, x + bx, y + row, lens)
    if step is not None:  # the star on the left, away from the sweat drop
        glint(lambda px, py, c: _put(img, x + px, y + py, c), [range(left - 1, left + 3), range(right - 1, right + 3)],
              row, step % 8, (left - 2, row - 1))


def beanie(img: Image.Image, name: str, x: int, y: int, color=(230, 60, 80)) -> None:
    top = info(name)["hat"]
    stripe = (255, 240, 240)
    if name == "frog":  # a small one, between its bulging eyes
        for by, (a, b) in {0: (7, 8), 1: (6, 9), 2: (5, 10), 3: (5, 10)}.items():
            for bx in range(a, b + 1):
                _put(img, x + bx, y + by, stripe if by == 0 or (by == 3 and bx % 2) else color)
        return
    for bx in range(3, 13):
        _put(img, x + bx, y + top, stripe if bx % 2 else color)
        _put(img, x + bx, y + top - 1, color)
    for bx in range(4, 12):
        _put(img, x + bx, y + top - 2, color)
    for bx in range(5, 11):
        _put(img, x + bx, y + top - 3, color)
    _put(img, x + 7, y + top - 4, stripe)
    _put(img, x + 8, y + top - 4, stripe)


def scarf(img: Image.Image, name: str, x: int, y: int, step: int, color=(60, 150, 255), mascot=None) -> None:
    neck = info(name)["neck"]
    light = tuple(min(255, c + 80) for c in color)
    art = sprite(name, mascot=mascot)
    low_nose = any(art.getpixel((bx, by))[3] and sum(art.getpixel((bx, by))[:3]) < 150
                   for by in range(neck, 16) for bx in range(5, 11))
    if low_nose:  # a pointed muzzle: the scarf goes around behind it, so the nose stays in sight
        for bx, by in ((2, 13), (3, 13), (3, 14), (4, 14), (5, 14), (5, 15), (6, 15),
                       (9, 15), (10, 15), (10, 14), (11, 14), (12, 14), (12, 13), (13, 13)):
            if not art.getpixel((bx, by))[3]:
                _put(img, x + bx, y + by, light if (bx + by) % 4 == 1 else color)
        tail = 13 + (step % 2)
        _put(img, x + tail, y + 14, color)
        _put(img, x + tail, y + 15, light)
        return
    lowest = {bx: max((by for by in range(16) if art.getpixel((bx, by))[3]), default=None) for bx in range(16)}
    foot = max((by for by in lowest.values() if by is not None), default=0)
    feet = any(lowest[bx] == foot for bx in (3, 4, 5))
    if lowest[7] is not None and lowest[7] < foot and feet:  # a whole body, not only a head
        row = neck + (1 if name == "frog" else 0)  # under the frog's wide mouth
        band = [(bx, row) for bx in range(16) if art.getpixel((bx, row))[3]]
    else:  # only a head: the scarf hugs it from below, along the jaw
        band = [(bx, by) for bx in range(2, 14) if lowest[bx] is not None
                for by in range(lowest[bx] + 1, min(16, lowest[bx] + 3))]
        if len(band) < 8:  # a head down to the last row
            band = [(bx, neck) for bx in range(3, 13)]
    for bx, by in band:
        _put(img, x + bx, y + by, light if (bx + by) % 4 == 1 else color)
    tail = 12 + (step % 2)  # the end of the scarf sways
    end = max((by for bx, by in band if bx >= 11), default=neck)
    for k, tone in ((1, color), (2, light)):
        if end + k < 16:
            _put(img, x + tail, y + end + k, tone)


SWIMMERS = ("frog", "penguin")  # rain runs off them
DROP, DROP_TAIL = (120, 180, 255), (55, 90, 155)


def splash(img: Image.Image, x: int, y: int, k: int) -> None:
    """The water flying off as it shakes itself dry, frame k of 4. Only over unlit LEDs: the time stays readable."""
    for i, (ax, ay) in enumerate(((-1.6, -0.5), (-1.3, 0.6), (-0.9, -1.2), (0.9, -1.2), (1.3, 0.6), (1.6, -0.5),
                                  (1.7, 0.2), (-1.7, 0.2))):
        far = 5.5 + (k + i % 2) * 1.7
        px, py = x + round(7.5 + ax * far), y + round(6 + ay * far * 0.7 + k * k * 0.3)
        if 0 <= px < img.width and y <= py < min(y + 16, img.height) and img.getpixel((px, py)) == (0, 0, 0):
            _put(img, px, py, DROP if k < 3 else DROP_TAIL)


def wet(img: Image.Image, name: str, x: int, y: int, step: int, mascot=None) -> None:
    """Out in the rain without an umbrella: the fur on top soaked dark, in locks, with blue glints of water; a drop
    runs down the forehead and others fall from the cheeks. The loop is 8 steps."""
    art = sprite(name, mascot=mascot)
    tops = {bx: next((by for by in range(16) if art.getpixel((bx, by))[3]), None) for bx in range(16)}
    if name not in SWIMMERS:
        for bx, top in tops.items():
            if top is None:
                continue
            depth = (3, 5, 2, 4)[bx % 4]  # uneven locks
            for by in range(top, min(top + depth, 7)):
                old = art.getpixel((bx, by))
                if old[3] and sum(old[:3]) >= 150:
                    _put(img, x + bx, y + by, tuple(round(c * 0.62 + k * 0.06) for c, k in zip(old, (60, 110, 200))))
        for i, bx in enumerate((4, 8, 11)):  # water on the fur
            if tops[bx] is not None and (step + i * 3) % 8 < 3:
                _put(img, x + bx, y + tops[bx] + 1, (70, 140, 255))
    run = step % 8  # down the forehead, between the eyes
    if tops[7] is not None and run < 6:
        _put(img, x + 7, y + tops[7] + run, DROP)
    for start, bx in ((0, 1), (4, 14), (6, 4), (2, 11)):  # from the cheeks and the jaw
        low = max((by for by in range(16) if art.getpixel((bx, by))[3]), default=None)
        fall = (step - start) % 8
        if low is None or fall > 3:
            continue
        for back, tone in ((1, DROP_TAIL), (0, DROP)):
            by = low + fall - back
            if low <= by < 16:
                _put(img, x + bx, y + by, tone)


MUSIC_GLOW = ((30, 215, 96), (20, 140, 60))  # Spotify green, pulsing


GAME_GLOW = ((90, 230, 255), (60, 150, 255))


HEADSET_BAND, HEADSET_CUP = (130, 130, 150), (70, 70, 90)
DARK_BAND, DARK_CUP = (66, 66, 92), (40, 40, 60)
GREY_COATS = ("wolf",)


def headset(img: Image.Image, x: int, y: int, glow, band: bool = True, mic=None, name: str = "fox") -> None:
    """Over-ear headphones on the 16x16 head at (x, y), like the standing fox's: a light band and cups that stand out
    beside the face, one column past the head (on the head's edge where the display ends).
    band: False under a beanie, where only the cups show. mic: the color of the microphone's tip, None without one.
    name: who wears it; on a grey coat the headset is a darker one, or it would vanish in the fur."""
    arch, cup = HEADSET_BAND, HEADSET_CUP
    if name in GREY_COATS:
        arch, cup = DARK_BAND, DARK_CUP
    left, right = max(0, x - 1), min(img.width - 2, x + 15)
    if band:
        for dx in range(5, 11):
            _put(img, x + dx, y + 1, arch)
        for dy in (3, 4):
            _put(img, left + 1, y + dy, arch)
            _put(img, right, y + dy, arch)
    for dy in range(5, 9):
        for cx in (left, right):
            _put(img, cx, y + dy, cup)
            _put(img, cx + 1, y + dy, cup)
    for dy in (6, 7):
        _put(img, left, y + dy, glow)
        _put(img, right + 1, y + dy, glow)
    if mic:  # short, beside the cheek: it never reaches the muzzle
        for mx, my in ((-1, 9), (-1, 10), (0, 11)):
            if x + mx >= 0:
                _put(img, x + mx, y + my, arch)
        _put(img, x + 1, y + 12, mic)


def headphones(img: Image.Image, x: int, y: int, step: int, band: bool = True, game: bool = False,
               music: bool = True, name: str = "fox") -> None:
    """A song plays: the headset with a light that pulses green. game: a game runs, so it has a microphone, and the
    light is blue unless a song plays too."""
    glow = (MUSIC_GLOW if music else GAME_GLOW)[0 if step % 4 < 2 else 1]
    headset(img, x, y, glow, band, GAME_GLOW[0] if game else None, name)


def sweat(img: Image.Image, x: int, y: int, step: int) -> None:
    drop = (120, 200, 255)
    dy = step % 3
    _put(img, x + 14, y + 3 + dy, drop)
    _put(img, x + 14, y + 4 + dy, (200, 235, 255))


def sparkles(img: Image.Image, x: int, y: int, step: int) -> None:
    """A little party for the full hour."""
    colors = ((255, 220, 60), (255, 120, 200), (120, 220, 255), (150, 255, 140))
    spots = ((0, 1), (15, 2), (1, 12), (14, 13), (8, -1))
    for i, (sx, sy) in enumerate(spots):
        if (i + step) % 2:
            continue
        c = colors[(i + step) % len(colors)]
        _put(img, x + sx, y + sy, c)
        _put(img, x + sx - 1, y + sy, c)
        _put(img, x + sx + 1, y + sy, c)
        _put(img, x + sx, y + sy - 1, c)
        _put(img, x + sx, y + sy + 1, c)


PARTY_HAT = ("...WW...",
             "...WW...",
             "...VV...",
             "...PV...",
             "..VPPD..",
             "..VVPP..",
             ".PVVVPD.",
             ".PPVVVD.",
             "WWWWWWWW")
PARTY_HAT_COLORS = {"W": (255, 255, 255), "V": (150, 80, 240), "D": (105, 50, 185), "P": (255, 130, 205)}


def party_hat(img: Image.Image, x: int, y: int, tilt: int = 0) -> None:
    """The party hat of every character: a cone 8 wide and 9 tall with slanted stripes; x, y is its top left corner.
    tilt leans its point one pixel."""
    for row, line in enumerate(PARTY_HAT):
        for col, ch in enumerate(line):
            if ch != ".":
                _put(img, x + col + (tilt if row < 4 else 0), y + row, PARTY_HAT_COLORS[ch])


def umbrella(img: Image.Image, x: int, y: int, color=(255, 90, 120)) -> None:
    """Over a character standing at (x, y): the canopy just above its head."""
    cx = x + 8
    light = tuple(min(255, c + 70) for c in color)
    for row, half in enumerate((3, 5, 7, 8)):
        for bx in range(cx - half, cx + half):
            _put(img, bx, y - 6 + row, light if (bx - cx) % 4 in (0, 1) else color)
    _put(img, cx - 1, y - 7, color)
    for hy in (y - 2, y - 1):  # a short shaft: it sits on the head like a hat
        _put(img, cx - 1, hy, (200, 200, 210))


def reaction(weather: dict | None, now_hour: int | None, is_day: bool = True) -> dict:
    """What the character does: a set of flags drawn by the screens."""
    flags = {"glasses": False, "beanie": False, "scarf": False, "sweat": False, "sleep": False, "shiver": False,
             "umbrella": False}
    if weather:
        temp = weather.get("feels", weather.get("temp", 20))
        kind = weather.get("kind", "clear")
        if kind in ("clear", "partly") and is_day and temp >= 24:
            flags["glasses"] = True
        if temp >= 30:
            flags["sweat"] = True
        if temp <= 14 or kind == "snow":
            flags["beanie"] = True
            flags["scarf"] = temp <= 10 or kind == "snow"
        if kind == "storm":
            flags["shiver"] = True
        if kind in ("rain", "storm"):
            flags["umbrella"] = True
    if now_hour is not None and (now_hour >= 23 or now_hour < 6):
        flags["sleep"] = True
        flags["glasses"] = False
    return flags


def draw(img: Image.Image, name: str, x: int, y: int, step: int, flags: dict, mascot=None,
         blink: bool | None = None, room_above: bool = False) -> None:
    """The character with its reaction. room_above: there is space over its head for the umbrella."""
    scared = flags.get("shiver") and step in (BOLT_STEP, BOLT_STEP + 1)  # while the lightning shows
    if flags.get("shiver") and step == BOLT_STEP:
        x += 1  # a start when the lightning strikes, once a loop, so it does not shake all the time
    closed = flags.get("sleep") or scared or (blink if blink is not None else step % 8 == 7)
    place(img, name, x, y, closed, mascot)
    if flags.get("wet"):
        wet(img, name, x, y, step, mascot)
    if flags.get("glasses") and not flags.get("sleep"):
        sunglasses(img, name, x, y, step)
    if flags.get("beanie"):
        beanie(img, name, x, y)
    if flags.get("scarf"):
        scarf(img, name, x, y, step, mascot=mascot)
    if (flags.get("music") or flags.get("game")) and not flags.get("sleep"):
        headphones(img, x, y, step, not flags.get("beanie"), bool(flags.get("game")), bool(flags.get("music")),
                   name)
    if flags.get("sweat") and not flags.get("sleep"):
        sweat(img, x, y, step)
    if flags.get("umbrella") and room_above:
        umbrella(img, x, y)
    if flags.get("party"):
        sparkles(img, x, y, step)


def arc_point(fraction: float, left: int, right: int, top: int, bottom: int) -> tuple[int, int]:
    """A point on a half circle from left to right (the sun or the moon crossing the sky)."""
    fraction = min(1.0, max(0.0, fraction))
    angle = math.pi * (1 - fraction)
    cx, rx = (left + right) / 2, (right - left) / 2
    return round(cx + math.cos(angle) * rx), round(bottom - math.sin(angle) * (bottom - top))
