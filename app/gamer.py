"""
The gamer screen: the fox with a headset, the FPS and three meters (CPU, GPU, RAM, VRAM, GPU or CPU temperature), in a game
look. The fox reacts: it sweats when the FPS drops, burns when the PC runs hot and sparkles when the FPS flies.

Layout on 32x32: fox top-left, FPS top-right, three meter rows at the bottom: label and number, with a thin bar
under them.
"""
from __future__ import annotations

from PIL import Image

from . import bigpet, devices, standfox
from .live import BASE, SMALL, _canvas, _dim, _glyph, _put, _text, _text_width

THEMES = ("arcade", "rpg", "retro", "cyber", "ghost", "purple", "deck", "ps5", "laptop", "desktop")
METRICS = ("cpu", "gpu", "ram", "vram", "gputemp", "cputemp", "bat")
TEMPS = ("gputemp", "cputemp")
DEFAULT = {"theme": "arcade", "rows": ["cpu", "gpu", "gputemp"], "auto": True, "every": 3, "games": [],
           "mascot": False, "pet": False, "petSeconds": 10, "gamerSeconds": 20,
           "device": "auto", "badge": False, "intro": True, "scene": False, "extras": [], "alert": True,
           "skip": True,  # skip: no turn in the playlist while no game runs
           "sweatBelow": None, "fireAbove": None, "partyAbove": None}  # None: what is usual on the machine
PET_SECONDS = (5, 10, 15, 20, 30)
GAMER_SECONDS = (10, 20, 30, 60)
MASCOT = 16  # the user's own picture takes the fox's 16x16 corner
# when the fox reacts, the user's pick on the Gamer page (0: never). Fire is °C, GPU or CPU: laptop GPUs throttle at
# 83-84, so above 80 is already "on fire"; the other two are FPS
LIMITS = {"sweatBelow": (0, 25, 30, 35, 40, 50, 60, 90), "fireAbove": (0, 70, 75, 80, 85, 90, 95),
          "partyAbove": (0, 50, 60, 75, 90, 100, 120, 144)}
USUAL = {"sweatBelow": 60, "fireAbove": 80, "partyAbove": 100}
ON_DEVICE = {"deck": {"sweatBelow": 30, "partyAbove": 60}}  # many games are held at 40 there, and its screen stops at 90
EVERY = (2, 3, 5, 10)
EXTRAS = ("monitor", "clock", "weather", "pet", "scene")  # what can take turns with the FPS during a game

LETTERS = {
    "A": ["010", "101", "111", "101", "101"], "C": ["011", "100", "100", "100", "011"],
    "F": ["111", "100", "110", "100", "100"], "G": ["011", "100", "101", "101", "011"],
    "M": ["101", "111", "111", "101", "101"], "P": ["110", "101", "110", "100", "100"],
    "R": ["110", "101", "110", "101", "101"], "S": ["011", "100", "010", "001", "110"],
    "T": ["111", "010", "010", "010", "010"], "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "101", "010"], "-": ["000", "000", "111", "000", "000"],
    "E": ["111", "100", "110", "100", "111"], "°": ["111", "101", "111", "000", "000"],
    "B": ["110", "101", "110", "101", "110"],
}
FONT = {**SMALL, **LETTERS}
TALL = {
    "0": ["1111", "1001", "1001", "1001", "1001", "1001", "1111"],
    "1": ["0010", "0110", "0010", "0010", "0010", "0010", "0111"],
    "2": ["1111", "0001", "0001", "1111", "1000", "1000", "1111"],
    "3": ["1111", "0001", "0001", "1111", "0001", "0001", "1111"],
    "4": ["1001", "1001", "1001", "1111", "0001", "0001", "0001"],
    "5": ["1111", "1000", "1000", "1111", "0001", "0001", "1111"],
    "6": ["1111", "1000", "1000", "1111", "1001", "1001", "1111"],
    "7": ["1111", "0001", "0001", "0010", "0100", "0100", "0100"],
    "8": ["1111", "1001", "1001", "1111", "1001", "1001", "1111"],
    "9": ["1111", "1001", "1001", "1111", "0001", "0001", "1111"],
    "-": ["0000", "0000", "0000", "1111", "0000", "0000", "0000"],
}
BOLT = ["..##", ".##.", "####", ".##.", "##.."]  # charging
LABELS = {"cpu": "CPU", "gpu": "GPU", "ram": "RAM", "vram": "VRAM", "gputemp": "GPU°", "cputemp": "CPU°", "bat": "BAT"}

PALETTES = {
    "arcade": {
        "label": (255, 60, 200), "bars": [(0, 230, 255), (255, 60, 200), (255, 220, 0)], "empty": (18, 18, 40),
        "frame": None, "underline": (0, 230, 255),
    },
    "rpg": {
        "label": (255, 196, 60), "bars": [(235, 45, 55), (60, 110, 255), (60, 210, 90)], "empty": (45, 28, 18),
        "frame": (170, 110, 40), "underline": None,
    },
    # drawn in color, then folded into four shades of green like an old handheld screen
    "retro": {
        "label": (200, 200, 200), "bars": [(230, 230, 230), (230, 230, 230), (230, 230, 230)], "empty": (60, 60, 60),
        "frame": (120, 120, 120), "underline": None,
    },
    "cyber": {
        "label": (0, 255, 240), "bars": [(255, 0, 170), (0, 255, 240), (170, 90, 255)], "empty": (30, 0, 45),
        "frame": None, "underline": (255, 0, 170),
    },
}
RETRO_GREENS = [(8, 24, 8), (48, 98, 48), (139, 172, 15), (175, 210, 40)]
PALETTES["ghost"] = {
    "label": (235, 190, 255), "bars": [(200, 120, 255), (255, 110, 210), (140, 170, 255)], "empty": (40, 8, 64),
    "frame": None, "underline": (255, 110, 210),
}
PALETTES["purple"] = PALETTES["ghost"]
# the machine themes: picked by hand, never switched on their own
PALETTES["deck"] = {
    "label": (200, 205, 220), "bars": [(90, 160, 255), (200, 200, 215), (255, 160, 60)], "empty": (28, 28, 36),
    "frame": None, "underline": (90, 160, 255),
}
PALETTES["ps5"] = {
    "label": (235, 240, 255), "bars": [(40, 120, 255), (235, 240, 255), (90, 180, 255)], "empty": (10, 20, 50),
    "frame": None, "underline": (40, 120, 255),
}
PALETTES["laptop"] = {
    "label": (255, 50, 40), "bars": [(255, 40, 40), (255, 130, 60), (200, 200, 210)], "empty": (40, 6, 6),
    "frame": None, "underline": (255, 40, 40),
}
PALETTES["desktop"] = {  # RGB: its colors run through the rainbow every frame
    "label": (255, 255, 255), "bars": [(255, 0, 0), (0, 255, 0), (0, 0, 255)], "empty": (20, 20, 28),
    "frame": None, "underline": (255, 255, 255),
}


def _rgb_palette(step: int) -> dict:
    base = step * 0.12
    return {**PALETTES["desktop"], "label": devices.rainbow(base), "underline": devices.rainbow(base + 0.5),
            "bars": [devices.rainbow(base + i * 0.33) for i in range(3)]}


GHOST_TOP, GHOST_BOTTOM =(22, 0, 40), (75, 12, 105)  # the purple gradient behind everything

# an original little ghost that floats where the fox would be; its hem waves
GHOST = [
    "................",
    ".....GGGGGG.....",
    "...GGGGGGGGGG...",
    "..GHHGGGGGGGGG..",
    "..GHGGGGGGGGGG..",
    ".GGGGGGGGGGGGGG.",
    ".GGWWGGGGGGWWGG.",
    ".GGWKGGGGGGWKGG.",
    ".GGGGGGGGGGGGGG.",
    ".GGPPGGKKGGPPGG.",
    ".GGGGGGGGGGGGGG.",
    ".GGGGGGGGGGGGGG.",
    ".DGGGGGGGGGGGGD.",
]
GHOST_HEMS = [".DD.DDD.DDD.DD..", "..DD.DDD.DDD.DD."]
GHOST_COLORS = {"G": (160, 90, 240), "H": (215, 175, 255), "W": (255, 255, 255), "K": (35, 10, 60),
                "P": (255, 120, 200), "D": (115, 55, 190)}
HEADSET = (70, 70, 90)

# the fox in the corner of the FPS and monitor screens: the pet's own head (the standing fox's, 16 x 14), not the
# round first fox that read as a cat. Its gaming headset is the pet's, fitted to the corner's 16 columns.
PURPLE_COAT = {"O": (165, 85, 250), "D": (125, 60, 205), "d": (70, 30, 120), "L": (240, 225, 255),
               "W": (240, 225, 255), "G": (200, 180, 235), "K": (30, 8, 50), "N": (30, 8, 50), "H": (255, 255, 255),
               "Y": (255, 200, 90), "P": (255, 120, 210)}
EYES_FOR = {"sweat": "wide", "fire": "half", "party": "happy"}  # as the pet looks when a game goes so
CORNER_FOX = {
    "band": [(x, 2) for x in range(4, 12)] + [(3, 3), (2, 4), (1, 5), (12, 3), (13, 4), (14, 5)],
    "cups": [(x, y) for x in (0, 15) for y in range(5, 10)],  # thin, so the white cheeks still show
    "glow": [(0, 7), (15, 7)],
    "mic": [(0, 10), (1, 11), (2, 12)], "tip": (3, 12),
    "visor": (2, 13, 7), "sweat": (13, 2), "fire": (5, 10, 1), "party": [(15, 0), (0, 13), (15, 13), (0, 0)],
}


def _gamer_fox(img: Image.Image, eyes: str = "open", coat: dict | None = None) -> None:
    """The pet's fox head in the corner (x 0 to 15, y 0 to 13). eyes: the pet's eye modes (open, blink, wide...)."""
    g: dict = {}
    standfox._head(g, 0, eyes, False)
    colors = coat or standfox.palette(bigpet.spec_for("fox")["palette"])
    for (x, y), ch in g.items():
        _put(img, x - 1, y - 1, colors[ch])


def _gamer_headset(img: Image.Image, step: int, glow=None) -> None:
    """The gaming headset made for the corner fox: band, cups with a light, and a mic to its mouth."""
    fox = CORNER_FOX
    for x, y in fox["band"] + fox["cups"] + fox["mic"]:
        _put(img, x, y, HEADSET)
    glow = glow or [(255, 60, 200), (0, 230, 255), (255, 220, 0), (70, 255, 110)][step % 4]
    for x, y in fox["glow"]:
        _put(img, x, y, glow)
    _put(img, *fox["tip"], (255, 60, 50) if step % 2 == 0 else (90, 20, 20))


def _fox_reaction(img: Image.Image, kind: str, step: int) -> None:
    """Sweat, fire and party for the corner fox, placed for its drawing."""
    fox = CORNER_FOX
    if kind == "sweat":
        x, y = fox["sweat"]
        y += step % 3
        _put(img, x, y, (120, 200, 255))
        _put(img, x, y + 1, (60, 140, 255))
    elif kind == "fire":
        left, right, top = fox["fire"]
        flames = [(255, 60, 20), (255, 140, 20), (255, 220, 60)]
        for i, x in enumerate(range(left, right + 1)):
            for dy in range(2 + (i + step) % 2):  # licking up two or three pixels
                _put(img, x, top - dy, flames[(i + step + dy) % 3])
    elif kind == "party":
        for i, (x, y) in enumerate(fox["party"]):
            if (i + step) % 2 == 0:
                _put(img, x, y, (255, 240, 120) if i % 2 else (255, 255, 255))


def _picked(options: dict | None, name: str) -> int | None:
    value = (options or {}).get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) and value in LIMITS[name] else None


def limits(options: dict | None, device: str | None) -> dict:
    """The three limits: the user's, and for those not picked what is usual on the machine."""
    usual = {**USUAL, **ON_DEVICE.get(device or "", {})}
    return {name: usual[name] if (picked := _picked(options, name)) is None else picked for name in LIMITS}


def limit(options: dict | None, name: str) -> int:
    picked = _picked(options, name)
    return USUAL[name] if picked is None else picked


def fps_color(fps: int | None, slow: int = 0):
    """slow: below this the number is yellow, and red below half of it (0: the usual 60)."""
    slow = slow or USUAL["sweatBelow"]
    if fps is None:
        return (90, 90, 110)
    if fps < slow / 2:
        return (255, 60, 50)
    if fps < slow:
        return (255, 200, 40)
    if fps < 120:
        return (70, 255, 110)
    return (60, 220, 255)


def hottest(snap: dict) -> int | None:
    temps = [t for t in (snap.get("gpuTemp"), snap.get("cpuTemp")) if t is not None]
    return round(max(temps)) if temps else None


def heat_color(value: int, hot: int, color):
    """A temperature's color: orange close to the limit and red above it (0: the usual 80)."""
    hot = hot or USUAL["fireAbove"]
    return (255, 60, 50) if value > hot else (255, 160, 40) if value >= hot - 5 else color


def mood(snap: dict, options: dict | None = None) -> str:
    temp = hottest(snap)
    fps = snap.get("fps")
    sweat, fire, party = (limit(options, name) for name in ("sweatBelow", "fireAbove", "partyAbove"))
    if fire and temp is not None and temp > fire:
        return "fire"
    if fps is not None and fps < sweat:
        return "sweat"
    if party and fps is not None and fps > party:
        return "party"
    return "play"


def metric(snap: dict, name: str) -> tuple[int | None, float]:
    """(the number to write, how full the bar is 0..1)."""
    if name == "bat":
        level = (snap.get("battery") or {}).get("percent")
        return (None, 0.0) if level is None else (round(level), max(0.0, min(1.0, level / 100)))
    if name in TEMPS:
        t = snap.get("gpuTemp" if name == "gputemp" else "cpuTemp")
        return (None, 0.0) if t is None else (round(t), max(0.0, min(1.0, (t - 30) / 65)))
    value = snap.get(name)
    if value is None:
        return None, 0.0
    return round(value), max(0.0, min(1.0, value / 100))


# ---------- pieces ----------

def _headset(img: Image.Image, step: int, ox: int = 0, oy: int = 0, glow=None) -> None:
    """A headband over the head and ear cups with a light that changes color, fox drawn at (ox, oy - 1).
    glow: the cups' color (by default it changes every frame)."""
    def put(x, y, color):
        _put(img, ox + x, oy + y, color)

    for x in range(4, 12):
        put(x, 2, HEADSET)
    for y in range(3, 9):
        put(0, y, HEADSET)
        put(15, y, HEADSET)
    for y in range(5, 9):
        put(1, y, HEADSET)
        put(14, y, HEADSET)
    glow = glow or [(255, 60, 200), (0, 230, 255), (255, 220, 0), (70, 255, 110)][step % 4]
    put(0, 6, glow)
    put(15, 6, glow)
    # the microphone comes down from the left cup along the cheek and ends just under the mouth, its tip blinking
    for x, y in ((1, 9), (2, 10), (2, 11), (3, 12), (4, 12), (5, 12)):
        put(x, y, HEADSET)
    put(6, 12, (255, 60, 50) if step % 2 == 0 else (90, 20, 20))


def _reaction(img: Image.Image, kind: str, step: int) -> None:
    if kind == "sweat":
        y = 3 + step % 4
        _put(img, 13, y, (120, 200, 255))
        _put(img, 13, y + 1, (60, 140, 255))
    elif kind == "fire":
        flames = [(255, 60, 20), (255, 140, 20), (255, 220, 60)]
        for i, x in enumerate(range(4, 12)):
            h = 1 + (i + step) % 2
            for dy in range(h):
                _put(img, x, 1 - dy, flames[(i + step + dy) % 3])
    elif kind == "party":
        spots = [(14, 0), (1, 12), (15, 11), (2, 0)]
        for i, (x, y) in enumerate(spots):
            if (i + step) % 2 == 0:
                _put(img, x, y, (255, 240, 120) if i % 2 else (255, 255, 255))


def _fps(img: Image.Image, fps: int | None, pal: dict, step: int, device: str | None = None,
         slow: int = 0) -> None:
    if pal["frame"]:
        for x in range(16, 32):
            _put(img, x, 0, pal["frame"])
            _put(img, x, 13, pal["frame"])
        for y in range(0, 14):
            _put(img, 16, y, pal["frame"])
            _put(img, 31, y, pal["frame"])
    if device:  # the machine's badge takes the place of the word FPS
        devices.badge(img, device, 24, 1 if pal["frame"] else 0, step)
    else:
        _text(img, "FPS", FONT, 24 - _text_width("FPS", FONT) // 2, 1 if pal["frame"] else 0, pal["label"])
    text = "--" if fps is None else str(max(0, min(999, fps)))
    width = len(text) * 5 - 1
    x = 24 - width // 2
    for ch in text:
        _glyph(img, TALL[ch], x, 6, fps_color(fps, slow))
        x += 5
    if pal["underline"] and fps is not None:
        on = step % 2 == 0
        for ux in range(24 - width // 2, 24 - width // 2 + width):
            _put(img, ux, 13, pal["underline"] if on else _dim(pal["underline"], 0.4))


def _row(img: Image.Image, y: int, name: str, snap: dict, color, pal: dict, segmented: bool, step: int,
         hot: int = 0) -> None:
    """Label and number on one line, and a 1 px bar under them like an XP bar (temperatures fill from 30 to 95 C)."""
    value, fill = metric(snap, name)
    if name in TEMPS and value is not None:
        color = heat_color(value, hot, color)
    charging = name == "bat" and value is not None and (snap.get("battery") or {}).get("charging")
    if name == "bat" and value is not None:
        color = (255, 60, 50) if value <= 15 else (255, 200, 40) if value <= 35 else color
    _text(img, LABELS[name], FONT, 0, y, color)
    if charging:  # a lightning bolt after the label, slowly going white and almost dark
        bolt = (235, 235, 245) if step < 2 else (45, 45, 55)
        bx = _text_width(LABELS[name], FONT) + 2
        for dy, row in enumerate(BOLT):
            for dx, ch in enumerate(row):
                if ch == "#":
                    _put(img, bx + dx, y + dy, bolt)
    text = "--" if value is None else str(value)
    _text(img, text, FONT, BASE - _text_width(text, FONT), y, (235, 235, 245) if value is not None else (90, 90, 110))
    filled = round(BASE * fill)
    for x in range(BASE):
        on = x < filled
        c = color if on else pal["empty"]
        if on and segmented and (x + step) % 4 == 0:
            c = _dim(color, 0.5)
        _put(img, x, y + 5, c)


def _gradient(img: Image.Image) -> None:
    for y in range(BASE):
        f = y / (BASE - 1)
        color = tuple(round(a + (b - a) * f) for a, b in zip(GHOST_TOP, GHOST_BOTTOM))
        for x in range(BASE):
            _put(img, x, y, color)


def _ghost(img: Image.Image, step: int) -> None:
    """Floats up and down one pixel; blinks on the last frame."""
    bob = 1 if step in (1, 2) else 0
    rows = GHOST + [GHOST_HEMS[step % 2]]
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if step == 3 and ch in "WK" and y in (6, 7):
                ch = "G" if y == 6 else "K"
            if ch in GHOST_COLORS:
                _put(img, x, y - 1 + bob, GHOST_COLORS[ch])


def _purple_fox(img: Image.Image, eyes: str = "open") -> None:
    _gamer_fox(img, eyes, PURPLE_COAT)


def _visor(img: Image.Image, step: int) -> None:
    """Cyber: a glowing visor over the eyes."""
    left, right, y = CORNER_FOX["visor"]
    for x in range(left, right + 1):
        _put(img, x, y, (0, 255, 240) if (x + step) % 6 else (255, 255, 255))
        _put(img, x, y + 1, (0, 110, 150))


def _cyber_finish(img: Image.Image, step: int) -> None:
    """Scanlines in the dark and, on one frame, a glitch that slides a band sideways."""
    px = img.load()
    for y in range(1, BASE, 2):
        for x in range(BASE):
            if px[x, y] == (0, 0, 0):
                px[x, y] = (14, 0, 26)
    if step == 1:
        for y in (9, 10):
            row = [px[x, y] for x in range(BASE)]
            for x in range(BASE):
                px[x, y] = row[(x - 1) % BASE]


def _retro_finish(img: Image.Image) -> None:
    """Every pixel becomes one of four greens, by how bright it is."""
    px = img.load()
    for y in range(BASE):
        for x in range(BASE):
            r, g, b = px[x, y]
            lum = 0.3 * r + 0.59 * g + 0.11 * b
            shade = 0 if lum < 12 else 1 if lum < 95 else 2 if lum < 175 else 3
            px[x, y] = RETRO_GREENS[shade]


# ---------- frames ----------

def make_mascot(picture: Image.Image) -> Image.Image:
    """
    Turns any picture into a 16x16 sprite: the background (transparent, or the plain color around the edges) is
    removed, the rest is cropped and fitted. The edge color is only removed where it touches the border, so dark
    parts inside the drawing stay.
    """
    src = picture.convert("RGBA")
    src.thumbnail((128, 128), Image.LANCZOS)
    w, h = src.size
    px = src.load()
    alpha = [px[x, y][3] for y in range(h) for x in range(w)]
    if min(alpha) > 200:  # no transparency: flood the background in from the border
        edge = [px[x, y][:3] for x in range(w) for y in (0, h - 1)] + [px[x, y][:3] for y in range(h) for x in (0, w - 1)]
        base = tuple(sorted(c[i] for c in edge)[len(edge) // 2] for i in range(3))

        def near(c):
            return sum((a - b) ** 2 for a, b in zip(c[:3], base)) < 45 ** 2

        todo = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
        seen = set()
        while todo:
            x, y = todo.pop()
            if (x, y) in seen or not (0 <= x < w and 0 <= y < h):
                continue
            seen.add((x, y))
            if near(px[x, y]):
                px[x, y] = (0, 0, 0, 0)
                todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    box = src.getchannel("A").point(lambda a: 255 if a > 100 else 0).getbbox()
    if box:
        src = src.crop(box)
    src.thumbnail((MASCOT, MASCOT), Image.LANCZOS)
    out = Image.new("RGBA", (MASCOT, MASCOT), (0, 0, 0, 0))
    out.paste(src, ((MASCOT - src.width) // 2, (MASCOT - src.height) // 2))
    pixels = out.load()
    for y in range(MASCOT):
        for x in range(MASCOT):
            r, g, b, a = pixels[x, y]
            if a < 110:
                pixels[x, y] = (0, 0, 0, 0)
            else:  # pure black would be an unlit LED: keep it a very dark gray so the shape stays
                pixels[x, y] = (max(r, 14), max(g, 12), max(b, 20), 255)
    return out


def _mascot(img: Image.Image, mascot: Image.Image, step: int) -> None:
    bob = 1 if step in (1, 2) else 0  # floats like the ghost
    src = mascot.load()
    for y in range(MASCOT):
        for x in range(MASCOT):
            r, g, b, a = src[x, y]
            if a:
                _put(img, x, y - 1 + bob, (r, g, b))


def frames(snap: dict, options: dict | None = None, mascot: Image.Image | None = None,
           device: str | None = None, music: bool = False) -> tuple[list[Image.Image], list[int]]:
    """device: the machine, for its badge (drawn only when the badge option is on). music: a song plays too, so the
    headset's lights beat in its green."""
    opts = {**DEFAULT, **(options or {})}
    theme = opts["theme"] if opts["theme"] in THEMES else "arcade"
    badge = device if opts.get("badge") and device in devices.KINDS else None
    rows = clean_rows(opts.get("rows"))
    react = mood(snap, opts)
    slow, hot = limit(opts, "sweatBelow"), limit(opts, "fireAbove")
    own = mascot if opts.get("mascot") else None
    out, durations = [], []
    for step in range(4):
        pal = _rgb_palette(step) if theme == "desktop" else PALETTES[theme]
        glow = devices.MUSIC_GLOW[step % 2] if music else None
        img = _canvas()
        if own is not None:
            if theme in ("ghost", "purple"):
                _gradient(img)
            _mascot(img, own, step)
        elif theme == "ghost":
            _gradient(img)
            _ghost(img, step)
        elif theme == "purple":
            _gradient(img)
            _purple_fox(img, "blink" if step == 3 else EYES_FOR.get(react, "open"))
            _gamer_headset(img, step, glow=glow)
        else:
            _gamer_fox(img, "blink" if step == 3 else EYES_FOR.get(react, "open"))
            _gamer_headset(img, step, glow=glow)
        if theme == "cyber" and step != 3 and own is None:
            _visor(img, step)
        if own is None and theme != "ghost":
            _fox_reaction(img, react, step)
        else:
            _reaction(img, react, step)
        _fps(img, snap.get("fps"), pal, step, badge, slow)
        for i, name in enumerate(rows):
            _row(img, 14 + i * 6, name, snap, pal["bars"][i % 3], pal, theme in ("arcade", "cyber"), step, hot)
        if theme == "cyber":
            _cyber_finish(img, step)
        elif theme == "retro":
            _retro_finish(img)
        out.append(img)
        durations.append(150 if step == 3 else 350)
    return out, durations


def key(snap: dict, options: dict | None = None, device: str | None = None,
        music: bool = False) -> str:
    """Changes when the picture would change."""
    opts = {**DEFAULT, **(options or {})}
    rows = clean_rows(opts.get("rows"))
    values = [metric(snap, r)[0] for r in rows]
    charging = "bat" in rows and (snap.get("battery") or {}).get("charging")
    badge = device if opts.get("badge") else None
    return f"{opts['theme']}:{opts.get('mascot')}:{rows}:{snap.get('fps')}:{values}:{mood(snap, opts)}:{badge}:{charging}:{music}" \
        f":{limit(opts, 'sweatBelow')}:{limit(opts, 'fireAbove')}"


def clean_rows(rows) -> list[str]:
    """Up to 3 known meters, no repeats; the old single "temp" meter is the GPU's."""
    rows = ["gputemp" if r == "temp" else r for r in (rows or [])]
    rows = [r for r in dict.fromkeys(rows) if r in METRICS][:3]
    return rows or list(DEFAULT["rows"])


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options or {})}
    rows = clean_rows(o.get("rows"))
    every = int(o.get("every", 3))
    games = [str(g).strip()[:60] for g in (o.get("games") or []) if str(g).strip()][:30]
    pet_seconds = int(o.get("petSeconds") or 10)
    if isinstance((options or {}).get("extras"), list):
        extras = [k for k in dict.fromkeys(o["extras"]) if k in EXTRAS]
    else:  # before the list: two switches, the fox on the machine and the pet
        extras = [k for k in ("scene", "pet") if o.get(k)]
    gamer_seconds = int(o.get("gamerSeconds") or 20)
    return {"theme": o["theme"] if o.get("theme") in THEMES else "arcade", "rows": rows, "auto": bool(o.get("auto")),
            "every": every if every in EVERY else 3, "games": games, "mascot": bool(o.get("mascot")),
            "pet": "pet" in extras, "petSeconds": pet_seconds if pet_seconds in PET_SECONDS else 10,
            "gamerSeconds": gamer_seconds if gamer_seconds in GAMER_SECONDS else 20,
            "device": o.get("device") if o.get("device") in devices.CHOICES else "auto",
            "badge": bool(o.get("badge")), "intro": bool(o.get("intro", True)), "scene": "scene" in extras,
            "extras": extras, "alert": bool(o.get("alert", True)),
            "skip": bool(o.get("skip", True)), **{name: _picked(o, name) for name in LIMITS}}


assert BASE == 32
