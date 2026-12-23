"""
The machine the games run on (a Steam Deck, a PS5 running Linux, a notebook or a desktop) and the pixel art for it:
the fox playing on it, a short opening when a game starts, a tiny badge for the gamer screen and the thing the pet
holds while it plays along. Also the real battery: the machine's own, or the controller's on a PS5.

Only generic shapes are drawn: no logos, no brand marks.
"""
from __future__ import annotations

import colorsys
import ctypes
import sys
from pathlib import Path

from PIL import Image

from .live import _canvas, _fox, _put

KINDS = ("deck", "ps5", "laptop", "desktop", "phone")
CHOICES = ("auto",) + KINDS
NAMES = {"deck": "Steam Deck", "ps5": "PS5", "laptop": "Notebook", "desktop": "Desktop", "phone": "Celular"}
DECK_BOARDS = ("Jupiter", "Galileo")  # the LCD and the OLED Steam Deck
LAPTOP_CHASSIS = {8, 9, 10, 11, 14, 30, 31, 32}  # SMBIOS: portable, laptop, notebook, hand held, sub notebook, tablets
DMI = Path("/sys/class/dmi/id")
POWER = Path("/sys/class/power_supply")
INTRO_FRAMES = 12
INTRO_MS = 250  # 3 s in all
SCENE_FRAMES = 8
SCENE_MS = 220
MUSIC_GLOW = ((30, 215, 96), (12, 90, 40))  # the headset's lights while a song plays

FOX_WHITE = (255, 240, 225)


# ---------- which machine ----------

def _read(path: Path) -> str:
    try:
        return path.read_text(errors="ignore").strip()
    except OSError:
        return ""


def detect(dmi: Path = DMI, power: Path = POWER) -> str:
    """Deck and PS5 by their hardware names, then notebook or desktop by the chassis or a built-in battery."""
    if hasattr(sys, "getandroidapilevel"):
        return "phone"
    if sys.platform == "win32":
        return "laptop" if _windows_battery() is not None else "desktop"
    vendor, product, board = _read(dmi / "sys_vendor"), _read(dmi / "product_name"), _read(dmi / "board_name")
    if product in DECK_BOARDS or board in DECK_BOARDS:
        return "deck"
    if "sony interactive" in vendor.lower() or "playstation" in product.lower():
        return "ps5"
    chassis = _read(dmi / "chassis_type")
    if chassis.isdigit() and int(chassis) in LAPTOP_CHASSIS:
        return "laptop"
    return "laptop" if _linux_batteries(power, system=True) else "desktop"


_detected: str | None = None


def resolve(choice: str | None) -> str:
    """The user's choice, or what this machine is when the choice is automatic (looked up once)."""
    global _detected
    if choice in KINDS:
        return choice
    if _detected is None:
        try:
            _detected = detect()
        except Exception:  # noqa: BLE001 - an odd system is just a desktop
            _detected = "desktop"
    return _detected


# ---------- the real battery ----------

class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def _windows_battery() -> dict | None:
    if sys.platform != "win32":
        return None
    status = _PowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return None
    except (AttributeError, OSError):
        return None
    if status.BatteryFlag & 128 or status.BatteryLifePercent > 100:  # no system battery, or unknown
        return None
    return {"percent": int(status.BatteryLifePercent), "charging": status.ACLineStatus == 1, "source": "system"}


def _linux_batteries(power: Path = POWER, system: bool = True) -> list[dict]:
    """The machine's own batteries (system=True) or the ones in controllers and other devices."""
    found = []
    try:
        entries = sorted(power.iterdir())
    except OSError:
        return found
    for entry in entries:
        if _read(entry / "type") != "Battery":
            continue
        device = _read(entry / "scope") == "Device"
        if device == system:
            continue
        level = _read(entry / "capacity")
        if not level.isdigit():
            continue
        found.append({"percent": max(0, min(100, int(level))), "charging": _read(entry / "status") in ("Charging", "Full"),
                      "source": "controller" if device else "system", "name": entry.name})
    return found


def battery(kind: str, power: Path = POWER) -> dict | None:
    """{percent, charging, source}: on a PS5 the controller's, elsewhere the machine's (or a controller's)."""
    if sys.platform == "win32":
        return _windows_battery()
    own = _linux_batteries(power, system=True)
    pads = _linux_batteries(power, system=False)
    order = (pads, own) if kind == "ps5" else (own, pads)
    for group in order:
        if group:
            best = dict(group[0])
            best.pop("name", None)
            return best
    return None


# ---------- drawing helpers ----------

def rainbow(t: float, light: float = 1.0) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(t % 1.0, 0.85, light)
    return round(r * 255), round(g * 255), round(b * 255)


def _mix(a, b, t: float):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _sprite(img: Image.Image, rows: list[str], x: int, y: int, colors: dict) -> None:
    for ry, row in enumerate(rows):
        for rx, ch in enumerate(row):
            color = colors.get(ch)
            if color is not None:
                _put(img, x + rx, y + ry, color(rx, ry) if callable(color) else color)


def _headset(img: Image.Image, fx: int, fy: int, step: int, music: bool = False) -> None:
    """A gaming headset on the fox head drawn at (fx, fy): a band between the ears and cups with a light strip
    glowing in turns. music: a song plays too, so the lights beat in its green, like on the other characters."""
    band, shine, cup = (62, 62, 80), (120, 120, 145), (34, 34, 46)
    for x in range(fx + 4, fx + 12):
        _put(img, x, fy + 2, shine if fx + 6 <= x <= fx + 9 else band)
        _put(img, x, fy + 3, band)
    glow = [(255, 60, 200), (0, 230, 255), (255, 220, 0), (70, 255, 110)][(step // 2) % 4]
    if music:
        glow = MUSIC_GLOW[step % 2]
    for side, outer in ((fx, fx - 1), (fx + 15, fx + 16)):
        for y in range(fy + 5, fy + 10):
            _put(img, side, y, band)
            _put(img, outer, y, glow if fy + 6 <= y <= fy + 8 else cup)


def _screen_light(img: Image.Image, fx: int, fy: int, color, amount: float, rows: int = 6) -> None:
    """The light of a screen on the fox's white chin and cheeks (rows: how far down from the cheeks it reaches)."""
    px = img.load()
    for y in range(fy + 9, fy + 9 + rows):
        for x in range(fx, fx + 16):
            if 0 <= x < 32 and 0 <= y < 32 and px[x, y] == FOX_WHITE:
                px[x, y] = _mix(FOX_WHITE, color, amount)


def _sparkles(img: Image.Image, step: int) -> None:
    spots = [(2, 3), (29, 2), (3, 13), (28, 12)]
    for i, (x, y) in enumerate(spots):
        if (i + step) % 2 == 0:
            color = (255, 240, 120) if i % 2 else (255, 255, 255)
            _put(img, x, y, color)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                _put(img, x + dx, y + dy, _mix((0, 0, 0), color, 0.45))


# ---------- the badge on the gamer screen (5 rows tall) ----------

GREY, LIGHT, DARK = (95, 95, 110), (190, 190, 200), (25, 25, 35)
SCREEN_BLUE = (90, 170, 255)
WHITE = (235, 238, 245)
PS_BLUE = (40, 120, 255)

BADGES = {
    "deck": [
        ".GGGGGGGGGGG.",
        "GLGSSSSSSSGDG",
        "LLLSSSSSSSDGD",
        "GLGSSSSSSSGDG",
        ".GG.......GG.",
    ],
    "ps5": [
        "..WBBBBBBW..",
        ".WWWKKKKWWW.",
        "WWWWWKKWWWWW",
        "WWWW....WWWW",
        ".WW......WW.",
    ],
    "laptop": [
        ".GGGGGGGGG.",
        ".GSSSSSSSG.",
        ".GSSSSSSSG.",
        "LLLLLLLLLLL",
        ".LLLLLLLLL.",
    ],
    "phone": [
        "RRRRRRRRRRR",
        "RSSSSSSSSKR",
        "RSSSSSSSSSR",
        "RSSSSSSSSKR",
        "RRRRRRRRRRR",
    ],
    "desktop": [
        "GGGGGGG.TTT",
        "GSSSSSG.TRT",
        "GSSSSSG.TTT",
        "GGGGGGG.TRT",
        "..GGG...TTT",
    ],
}


def badge_width(kind: str) -> int:
    return len(BADGES[kind][0]) if kind in BADGES else 0


def badge(img: Image.Image, kind: str, cx: int, y: int, step: int) -> None:
    """The machine's little icon, centered on column cx."""
    rows = BADGES.get(kind)
    if not rows:
        return
    colors = {"G": GREY, "L": LIGHT, "D": LIGHT, "K": DARK, "W": WHITE, "B": PS_BLUE, "T": (60, 60, 72),
              "S": SCREEN_BLUE if kind != "laptop" else (110, 200, 255),
              "R": lambda rx, ry: rainbow(step * 0.12 + (rx * 0.09 if kind == "phone" else 0) + ry * 0.2)}
    _sprite(img, rows, cx - len(rows[0]) // 2, y, colors)


# ---------- what the pet holds while it plays ----------

PROPS = {
    "phone": ([
        ".RR........RR.",
        "RRRRRRRRRRRRRR",
        "RSSSSSSSSSSSSR",
        "RSSSSSSSSSSSKR",
        "RSSSSSSSSSSSSR",
        "RRRRRRRRRRRRRR",
    ], BADGES["phone"]),
    "deck": ([
        ".GGGGGGGGGGGG.",
        "GLGGSSSSSSGGDG",
        "LLLGSSSSSSGDGD",
        "GLGGSSSSSSGGDG",
        ".GGGGGGGGGGGG.",
    ], BADGES["deck"]),  # on the ground it looks like the gamer screen's badge
    "ps5": ([
        "..WBBBBBBW..",
        ".WWWKKKKWWW.",
        "WWWWWKKWWWWW",
        "WWW......WWW",
    ], [
        ".WWBBBBWW.",
        "WWWWKKWWWW",
        "WW......WW",
    ]),
    "desktop": ([
        "KKKKKKKKKKKKKK",
        "KRRRRRRRRRRRRK",
        "KKKKKKKKKKKKKK",
    ], [  # on the ground: a tower standing up, an RGB strip down its front and two fans behind the glass
        "TTTTTTT",
        "TRGGGGT",
        "TRGFFGT",
        "TRFGGFT",
        "TRGFFGT",
        "TRGGGGT",
        "TRGFFGT",
        "TRFGGFT",
        "TRGFFGT",
        "TRGGGGT",
        "TTTTTTT",
    ]),
}


def prop(img: Image.Image, kind: str, cx: int, top: int, step: int, small: bool = False) -> bool:
    """Draws the device centered on column cx; False when the pet should keep its own prop (the laptop)."""
    if kind not in PROPS:
        return False
    rows = PROPS[kind][1 if small else 0]
    shimmer = (110, 200, 255) if step % 4 < 2 else SCREEN_BLUE
    tower = kind == "desktop" and small
    colors = {"G": (18, 18, 26) if tower else (70, 70, 84), "L": LIGHT, "D": LIGHT, "S": shimmer, "W": WHITE,
              "K": (30, 30, 38), "T": (80, 80, 98), "B": PS_BLUE,
              "F": lambda rx, ry: rainbow(step * 0.06 + ry * 0.1 + 0.5),
              "R": (lambda rx, ry: rainbow(step * 0.06 + ry * 0.1)) if tower
              else (lambda rx, ry: rainbow(step * 0.06 + rx * 0.08))}
    _sprite(img, rows, cx - len(rows[0]) // 2, top, colors)
    return True


# ---------- the fox playing on it: a full screen scene and its opening ----------

# the tiny platformer on the Deck's screen, 14 x 9: 8 frames, the world scrolls 1 px a frame
DECK_SCREEN = (9, 18)  # its top left corner on the panel
DECK_JUMP = {4: 1, 5: 2, 6: 2, 7: 1}  # the runner's height while it jumps for the coin
DECK_HILLS = {0: 6, 1: 5, 2: 5, 3: 6, 6: 6, 7: 5, 8: 4, 9: 4, 10: 5, 11: 6}  # top row of each column


def _deck_game(step: int) -> Image.Image:
    img = Image.new("RGB", (14, 9))
    for y in range(7):  # night sky
        for x in range(14):
            _put(img, x, y, _mix((14, 18, 60), (60, 95, 175), y / 6))
    for i, (x, y) in enumerate(((2, 1), (8, 0), (12, 2))):  # stars, twinkling in turns
        if (step + i * 3) % 8 < 5:
            _put(img, x, y, (230, 235, 255) if (step + i) % 2 else (150, 160, 210))
    for x, top in DECK_HILLS.items():  # far hills, still
        for y in range(top, 7):
            _put(img, x, y, (34, 70, 96) if y == top else (26, 54, 78))
    for x in range(14):  # grass and dirt scroll under the runner
        _put(img, x, 7, (150, 240, 120) if (x + step) % 4 == 3 else (70, 200, 90))
        _put(img, x, 8, (110, 62, 36) if (x + step) % 4 == 1 else (150, 92, 52))
    lift = DECK_JUMP.get(step, 0)
    if step < 7:  # the coin comes in from the right, spinning; the runner grabs it at the top of the jump
        cx = 12 - step
        _put(img, cx, 2, (255, 215, 60) if step % 2 == 0 else (255, 245, 150))
        _put(img, cx, 3, (220, 150, 30) if step % 2 == 0 else (255, 215, 60))
    else:  # a little sparkle where it was
        for x, y in ((6, 1), (5, 2), (7, 2), (6, 3)):
            _put(img, x, y, (255, 230, 120))
        _put(img, 6, 2, (255, 255, 255))
    hx, hy = 3, 4 - lift  # a little fox runner, 2 x 3
    _put(img, hx, hy, (255, 120, 30))
    _put(img, hx + 1, hy, (255, 150, 60))
    _put(img, hx, hy + 1, (255, 120, 30))
    _put(img, hx + 1, hy + 1, FOX_WHITE)
    legs = (60, 30, 20)
    if lift:
        _put(img, hx, hy + 2, legs)
        _put(img, hx + 1, hy + 2, legs)
    else:
        _put(img, hx + step % 2, hy + 2, legs)
    return img


def _deck(img: Image.Image, step: int, power: float, music: bool = False) -> None:
    on = power >= 0.6
    fx = 8
    fy = 1 if on and step in (5, 6) else 0  # leans into the jump with the runner
    _fox(img, fx, fy, blink=power < 0.2 or step % 8 == 7)
    _headset(img, fx, fy, step, music)
    body, edge, bezel = (62, 62, 74), (40, 40, 50), (14, 14, 18)
    cut = {(1, 16), (2, 16), (1, 17), (30, 16), (29, 16), (30, 17),
           (1, 28), (2, 28), (1, 27), (30, 28), (29, 28), (30, 27)}  # the wide, round ends
    for y in range(16, 29):  # the body: one long slab, no tabs under it
        for x in range(1, 31):
            if (x, y) in cut:
                continue
            rim = y in (16, 28) or x in (1, 30) or (x, y) in ((2, 17), (29, 17), (2, 27), (29, 27))
            _put(img, x, y, edge if rim else body)
    for y in range(17, 28):  # the black frame around the screen
        for x in range(8, 24):
            _put(img, x, y, bezel)
    ring, dip, pad, small = (110, 110, 126), (36, 36, 46), (48, 48, 60), (92, 92, 106)
    for sx, cx in ((6, 3), (25, 28)):  # like the real one: sticks up by the screen, d-pad and ABXY outside, square trackpads under them
        for x, y in ((sx, 17), (sx - 1, 18), (sx + 1, 18), (sx, 19)):
            _put(img, x, y, ring)
        _put(img, sx, 18, dip)
        _put(img, cx, 17, small)  # the view and menu buttons
        for x, y in ((cx, 19), (cx - 1, 20), (cx + 1, 20), (cx, 21)):
            _put(img, x, y, LIGHT)
        if cx == 3:
            _put(img, 3, 20, LIGHT)
        px = 3 if cx == 3 else 25
        for x in range(px, px + 4):
            for y in range(23, 27):
                if (x in (px, px + 3)) and y in (23, 26):
                    continue
                _put(img, x, y, pad)
    # the screen: off, a flash as it wakes, then a tiny platformer where a fox runner jumps for a coin
    sx, sy = DECK_SCREEN
    if on:
        img.paste(_deck_game(step), (sx, sy))
        _screen_light(img, fx, fy, (150, 190, 255), 0.35 if step % 2 == 0 else 0.2, rows=7)
    else:
        fill = (8, 8, 12) if power < 0.35 else (200, 220, 255)
        for y in range(sy, sy + 9):
            for x in range(sx, sx + 14):
                _put(img, x, y, fill)
    orange, toe = (255, 120, 30), FOX_WHITE
    for x0, thumb, sign in ((0, 3, 1), (30, 28, -1)):  # the paws hold the sides, thumbs on the sticks
        press = 1 if on and sign < 0 and step in (3, 4) else 0  # the right thumb presses jump
        for y in range(21, 28):
            _put(img, x0, y, orange)
            _put(img, x0 + sign, y, orange if y not in (23, 25) else toe)
        _put(img, thumb - sign, 21 + press, orange)
        _put(img, thumb, 21 + press, orange)
        _put(img, thumb, 22 + press, toe)


# the space shooter on the phone's screen, 18 x 8: 8 frames, the enemies fly in from the right
PHONE_SCREEN = (7, 19)
PHONE_STARS = ((1, 1, 1), (5, 6, 2), (8, 0, 1), (11, 4, 2), (14, 7, 1), (16, 2, 2))
PHONE_SHIP = (4, 3, 2, 2, 3, 4, 5, 5)  # its row, up for one enemy and down for the other


def _phone_game(step: int) -> Image.Image:
    step %= 8  # the opening has more frames than the loop
    img = Image.new("RGB", (18, 8))
    for y in range(8):  # deep space with a violet haze
        for x in range(18):
            _put(img, x, y, _mix((10, 6, 34), (44, 14, 74), y / 7))
    for x, y, laps in PHONE_STARS:  # near stars pass faster: whole laps in a loop, so it closes
        _put(img, (x - round(step * 18 * laps / 8)) % 18, y, (120, 130, 190) if laps == 1 else (225, 230, 255))
    for row, hit, color in ((2, 3, (255, 60, 140)), (5, 7, (110, 255, 120))):  # each is shot down on its own frame
        age = (step - hit) % 8
        ex = 12 if age < 2 else 12 + (8 - age) * 2
        if age == 0:
            for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                _put(img, ex + dx, row + dy, (255, 255, 230) if dx == dy == 0 else (255, 190, 60))
        elif age == 1:
            for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2), (1, 1), (-1, -1), (1, -1), (-1, 1)):
                _put(img, ex + dx, row + dy, (255, 110, 40))
        elif ex < 18:
            _put(img, ex, row, (255, 255, 255))
            for dy in (-1, 0, 1):
                _put(img, ex + 1, row + dy, color)
        if age == 7:  # the shot that gets it, one frame earlier
            for x in range(6, 11):
                _put(img, x, row, (90, 245, 255) if x > 7 else (30, 130, 170))
    y = PHONE_SHIP[step]  # the fox's ship: orange, white nose, a flame that flickers
    for dx, dy, color in ((2, y - 1, (255, 120, 30)), (2, y + 1, (255, 120, 30)), (2, y, (255, 120, 30)),
                          (3, y, (255, 150, 60)), (4, y, FOX_WHITE)):
        _put(img, dx, dy, color)
    _put(img, 1, y, (90, 200, 255))
    if step % 2 == 0:
        _put(img, 0, y, (40, 110, 220))
    return img


def _phone(img: Image.Image, step: int, power: float, music: bool = False) -> None:
    """A gaming phone held sideways: colors run around its frame and the triggers on its top edge light up."""
    on = power >= 0.6
    fx, fy = 8, 1 if on and step in (3, 7) else 0  # a nod with each hit
    _fox(img, fx, fy, blink=power < 0.2 or step % 8 == 5)
    _headset(img, fx, fy, step, music)
    left, top, right, bottom = 6, 18, 25, 27
    around = 2 * (right - left + bottom - top)
    corners = {(left, top), (right, top), (left, bottom), (right, bottom)}
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            if (x, y) in corners or not (x in (left, right) or y in (top, bottom)):
                continue
            # the lit frame: two bright runs chase each other around it
            at = x - left if y == top else (right - left) + y - top if x == right else \
                2 * (right - left) + (bottom - top) - (x - left) if y == bottom else around - (y - top)
            turn = at / around
            lit = 1.0 if (turn * 2 - step / 8) % 1.0 < 0.55 else 0.55
            _put(img, x, y, rainbow(turn - step / 8, lit) if turn <= power else (30, 30, 38))
    for x0, hit in ((8, 3), (21, 7)):  # the triggers flash with the shots
        for x in range(x0, x0 + 3):
            _put(img, x, top - 1, (90, 245, 255) if on and step in (hit, (hit - 1) % 8) else (70, 70, 88))
    sx, sy = PHONE_SCREEN
    if on:
        img.paste(_phone_game(step), (sx, sy))
        _screen_light(img, fx, fy, (190, 120, 255), 0.34 if step % 2 == 0 else 0.2, rows=7)
    else:
        fill = (8, 8, 12) if power < 0.35 else (215, 190, 255)
        for y in range(sy, sy + 8):
            for x in range(sx, sx + 18):
                _put(img, x, y, fill)
    orange = (255, 120, 30)
    for x0, sign in ((4, 1), (27, -1)):  # the paws just hold its ends
        for y in range(21, 26):
            if 21 < y < 25:
                _put(img, x0, y, orange)
            _put(img, x0 + sign, y, orange)
            _put(img, x0 + 2 * sign, y, FOX_WHITE if y in (22, 24) else orange)


def _ps5(img: Image.Image, step: int, power: float, music: bool = False) -> None:
    # the console stands at the right: white wings around a black core with a blue light
    core, stand = (22, 22, 30), (45, 45, 55)
    for y in range(3, 30):
        for x in range(26, 29):
            _put(img, x, y, core)
    for y in range(6, 29):
        _put(img, 24, y, WHITE)
        _put(img, 25, y, (210, 214, 225))
    for y in range(4, 28):
        _put(img, 29, y, (210, 214, 225))
        _put(img, 30, y, WHITE)
    lit_from = 29 - round(power * 25)
    for y in range(4, 29):
        if y >= lit_from:
            pulse = 0.65 + 0.35 * ((step + y) % 6 < 3)
            _put(img, 27, y, tuple(round(c * pulse) for c in PS_BLUE))
    for x in range(23, 32):
        _put(img, x, 30, stand)
    fx, fy = 3, 2
    _fox(img, fx, fy, blink=power < 0.2 or step % 8 == 7)
    _headset(img, fx, fy, step, music)
    for y in range(17, 21):
        for x in range(6, 18):
            _put(img, x, y, FOX_WHITE if 8 <= x <= 15 else (255, 120, 30))
    pad = [
        "..WWWWWWWWWWWW..",
        ".WWLWWKKKKWWDWW.",
        "WWLLLWKKKKWDWDWW",
        "WWWLWWWWWWWWDWWW",
        "WWWW........WWWW",
        ".WW..........WW.",
    ]
    _sprite(img, pad, 2, 21, {"W": WHITE, "K": DARK, "L": (120, 120, 135), "D": (120, 120, 135)})
    if power >= 1:
        for x in range(8, 12):
            _put(img, x, 21, PS_BLUE if step % 4 < 3 else (120, 180, 255))
    for x0 in (2, 16):  # the paws on the grips
        for x in range(x0, x0 + 2):
            for y in range(23, 25):
                _put(img, x, y, (255, 120, 30))


def _laptop(img: Image.Image, step: int, power: float, music: bool = False) -> None:
    fx, fy = 8, 0
    _fox(img, fx, fy, blink=power < 0.2 or step % 8 == 7)
    _headset(img, fx, fy, step, music)
    for y in range(15, 26):
        for x in range(10, 22):
            _put(img, x, y, FOX_WHITE if 12 <= x <= 19 else (255, 120, 30))
    height = max(1, round(11 * power))
    lid, rim = (55, 55, 66), (95, 95, 110)
    for y in range(27 - height, 27):
        for x in range(5, 27):
            _put(img, x, y, rim if y == 27 - height or x in (5, 26) else lid)
    if height >= 5:  # a light strip across the lid (no logo)
        cy = 27 - height // 2 - 1
        bright = step % 4 < 2
        for x in range(12, 21):
            edge = x in (12, 20)
            _put(img, x, cy, (200, 40, 35) if edge else (255, 70, 55) if bright else (220, 50, 40))
    for x in range(3, 29):
        _put(img, x, 27, (160, 165, 180))
        _put(img, x, 28, (110, 115, 130))
    if power >= 0.6:
        _screen_light(img, fx, fy, (150, 190, 255), 0.3 if step % 2 == 0 else 0.18)
        for x in (4, 27):  # the keyboard light leaks at the sides
            _put(img, x, 26, (255, 60, 50))


def _desktop(img: Image.Image, step: int, power: float, music: bool = False) -> None:
    chair, stripe = (40, 40, 52), (200, 30, 50)
    for y in range(0, 22):
        for x in range(5, 27):
            if y == 0 and x in (5, 26):
                continue
            _put(img, x, y, stripe if x in (7, 8, 23, 24) else chair)
    fx, fy = 8, 1
    _fox(img, fx, fy, blink=power < 0.2 or step % 8 == 7)
    _headset(img, fx, fy, step, music)
    for y in range(16, 22):
        for x in range(10, 22):
            _put(img, x, y, FOX_WHITE if 13 <= x <= 18 else (255, 120, 30))
    reach = power * 34  # the RGB wakes up from left to right

    def rgb(x: int, shift: float = 0.0):
        return rainbow(step * 0.06 + x * 0.04 + shift) if x <= reach else (25, 25, 32)

    for x in range(4, 22):  # the keyboard in front of the fox
        _put(img, x, 21, (30, 30, 38))
        _put(img, x, 22, rgb(x) if x not in (4, 21) else (30, 30, 38))
    for x, y in ((24, 21), (25, 21), (24, 22), (25, 22)):  # the mouse
        _put(img, x, y, rgb(x, 0.5) if y == 21 else (30, 30, 38))
    for x0 in (7, 16):
        for x in range(x0, x0 + 2):
            _put(img, x, 20, (255, 120, 30))
    for x in range(32):  # the desk and its glow under the edge
        _put(img, x, 23, (95, 64, 42))
        _put(img, x, 24, (62, 42, 28))
        _put(img, x, 25, rgb(x, 0.25))
    for y in range(26, 32):
        for x in (2, 3):
            _put(img, x, y, (40, 40, 50))
        for x in range(21, 29):  # the tower under the desk, with a fan that spins colors
            _put(img, x, y, (35, 35, 45) if x in (21, 28) or y in (26, 31) else (18, 18, 24))
    ring = [(24, 28), (25, 28), (26, 29), (26, 30), (25, 30), (24, 30), (23, 29), (23, 28)]
    for i, (x, y) in enumerate(ring):
        _put(img, x, y - 1, rgb(x, i / 8))
    _put(img, 24, 28, (200, 200, 220) if power >= 1 else (40, 40, 50))


def _scene_notes(img: Image.Image, kind: str, step: int) -> None:
    """A note rising on each side of the fox in turns (with the PS5, both in the gap between the two)."""
    t = step % 4
    left, right = ((21, 20), (20, 21)) if kind == "ps5" else ((1, 0), (28, 29))
    x, color = (left[t // 2], (30, 215, 96)) if step < 4 else (right[t // 2], (255, 110, 200))
    for ry, row in enumerate(("011", "010", "110", "110")):
        for rx, bit in enumerate(row):
            if bit == "1":
                _put(img, x + rx, 9 - t * 2 + ry, color)


SCENES = {"deck": _deck, "ps5": _ps5, "laptop": _laptop, "desktop": _desktop, "phone": _phone}


def scene_frames(kind: str, music: bool = False) -> tuple[list[Image.Image], list[int]]:
    """The fox playing on the machine, as a loop. music: a song plays meanwhile, so it listens along."""
    draw = SCENES.get(kind, _desktop)
    frames = []
    for step in range(SCENE_FRAMES):
        img = _canvas()
        draw(img, step, 1.0, music)
        if music:
            _scene_notes(img, kind, step)
        frames.append(img)
    return frames, [SCENE_MS] * SCENE_FRAMES


def intro_frames(kind: str) -> tuple[list[Image.Image], list[int]]:
    """About 3 s: the machine wakes up (screen, light, lid or RGB), then a few sparkles."""
    draw = SCENES.get(kind, _desktop)
    frames = []
    for step in range(INTRO_FRAMES):
        img = _canvas()
        draw(img, step, min(1.0, step / 6))
        if step >= 8:
            _sparkles(img, step)
        frames.append(img)
    return frames, [INTRO_MS] * INTRO_FRAMES
