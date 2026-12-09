"""
The characters of the app's own screens (fox clock, fox weather, fox timer), all original pixel art at 16x16, and
the little things they wear or do as the weather and the hour change.

Every character says where its eyes, the top of its head and its neck are, so the same accessories fit all of them.
The user's own mascot (made on the gamer page) can stand in too; it has no known eyes, so it skips the eye tricks.
"""
from __future__ import annotations

import base64
import math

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
        "colors": {"O": (215, 230, 245), "P": (140, 185, 255), "W": (255, 255, 255), "K": (20, 30, 60)},
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 5, "neck": 13,
    },
    "violet": {
        "name": "Raposa roxa",
        "art": samples.FOX,
        "colors": {"O": (150, 80, 235), "P": (255, 120, 210), "W": (235, 215, 255), "K": (25, 8, 40)},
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
        "eyes": (7, 3, 11), "skin": "O", "eye": "K", "hat": 6, "neck": 12,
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
ORDER = ("fox", "arctic", "violet", "fennec", "cat", "bunny", "frog", "penguin")
MASCOT = "mascot"


def clean(value) -> str:
    return value if value in CHARACTERS or value == MASCOT else "fox"


def sprite(name: str, blink: bool = False, mascot: Image.Image | None = None) -> Image.Image:
    """The character as a 16x16 RGBA picture (the mascot falls back to the fox when there is none)."""
    if name == MASCOT:
        if mascot is not None:
            return mascot.convert("RGBA").resize((16, 16), Image.Resampling.NEAREST)
        name = "fox"
    spec = CHARACTERS.get(name, CHARACTERS["fox"])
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
    if name in CHARACTERS:
        spec = CHARACTERS[name]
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


def catalog(mascot: Image.Image | None = None) -> list[dict]:
    """For the pages: id, name and a 16x16 RGB thumbnail (on black) of every character."""
    out = []
    names = list(ORDER) + ([MASCOT] if mascot is not None else [])
    for name in names:
        picture = Image.new("RGB", (16, 16), (0, 0, 0))
        art = sprite(name, mascot=mascot)
        picture.paste(art.convert("RGB"), (0, 0), art)
        out.append({"id": name, "name": CHARACTERS[name]["name"] if name in CHARACTERS else "Meu mascote",
                    "rgb": base64.b64encode(picture.tobytes()).decode("ascii")})
    return out


# ---------- accessories and reactions, drawn on a canvas around a character placed at (x, y) ----------

def _put(img: Image.Image, x: int, y: int, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), tuple(int(c) for c in color[:3]))


def place(img: Image.Image, name: str, x: int, y: int, blink: bool = False, mascot=None) -> None:
    art = sprite(name, blink, mascot)
    img.paste(art.convert("RGB"), (x, y), art)


def sunglasses(img: Image.Image, name: str, x: int, y: int) -> None:
    eyes = info(name)["eyes"]
    if not eyes:
        return
    row, left, right = eyes
    lens, shine = (55, 50, 80), (170, 220, 255)
    for x0 in (left, right):
        for dx in (-1, 0, 1, 2):
            for dy in (0, 1):
                _put(img, x + x0 + dx, y + row + dy, lens)
        _put(img, x + x0 - 1, y + row, shine)
    for bx in range(left + 3, right - 1):
        _put(img, x + bx, y + row, lens)


def beanie(img: Image.Image, name: str, x: int, y: int, color=(230, 60, 80)) -> None:
    top = info(name)["hat"]
    stripe = (255, 240, 240)
    for bx in range(3, 13):
        _put(img, x + bx, y + top, stripe if bx % 2 else color)
        _put(img, x + bx, y + top - 1, color)
    for bx in range(4, 12):
        _put(img, x + bx, y + top - 2, color)
    for bx in range(5, 11):
        _put(img, x + bx, y + top - 3, color)
    _put(img, x + 7, y + top - 4, stripe)
    _put(img, x + 8, y + top - 4, stripe)


def scarf(img: Image.Image, name: str, x: int, y: int, step: int, color=(60, 150, 255)) -> None:
    neck = info(name)["neck"]
    light = tuple(min(255, c + 80) for c in color)
    for bx in range(3, 13):
        _put(img, x + bx, y + neck, color if (bx // 2) % 2 else light)
    tail = 12 + (step % 2)  # the end of the scarf sways
    _put(img, x + tail, y + neck + 1, color)
    _put(img, x + tail, y + neck + 2, light)


def sweat(img: Image.Image, x: int, y: int, step: int) -> None:
    drop = (120, 200, 255)
    dy = step % 3
    _put(img, x + 14, y + 3 + dy, drop)
    _put(img, x + 14, y + 4 + dy, (200, 235, 255))


def sleeping(img: Image.Image, x: int, y: int, step: int, color=(170, 190, 255)) -> None:
    """Little z letters that float up and fade."""
    for i, size in enumerate((2, 3)):
        rise = (step + i * 2) % 4
        zx, zy = x + 12 + i * 3, y + 4 - i * 3 - rise
        fade = 1 - rise * 0.2
        c = tuple(round(v * fade) for v in color)
        for k in range(size):
            _put(img, zx + k, zy, c)
            _put(img, zx + size - 1 - k, zy + k, c)
            _put(img, zx + k, zy + size - 1, c)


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
    if flags.get("shiver") and step % 2:
        x += 1
    closed = flags.get("sleep") or (blink if blink is not None else step % 8 == 7)
    place(img, name, x, y, closed, mascot)
    if flags.get("glasses") and not flags.get("sleep"):
        sunglasses(img, name, x, y)
    if flags.get("beanie"):
        beanie(img, name, x, y)
    if flags.get("scarf"):
        scarf(img, name, x, y, step)
    if flags.get("sweat") and not flags.get("sleep"):
        sweat(img, x, y, step)
    if flags.get("umbrella") and room_above:
        umbrella(img, x, y)
    if flags.get("sleep"):
        sleeping(img, x, y, step)
    if flags.get("party"):
        sparkles(img, x, y, step)


def arc_point(fraction: float, left: int, right: int, top: int, bottom: int) -> tuple[int, int]:
    """A point on a half circle from left to right (the sun or the moon crossing the sky)."""
    fraction = min(1.0, max(0.0, fraction))
    angle = math.pi * (1 - fraction)
    cx, rx = (left + right) / 2, (right - left) / 2
    return round(cx + math.cos(angle) * rx), round(bottom - math.sin(angle) * (bottom - top))
