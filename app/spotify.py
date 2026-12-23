"""
The Spotify screen: what plays now, with the cover, and the fox listening along.

Scenes on 32x32, all with the song scrolling at the bottom (title in white, artist in the cover's color, album in gray,
green dots between) over a green bar of how far into the song it is:
- duo: the cover in a frame and the fox in headphones side by side, nodding along, over an equalizer in the cover's color,
- cover: the cover on the whole panel, a little green note pulsing in the corner,
- vinyl: the fox in headphones nodding beside a record that spins, the cover on its label, notes floating up.

Paused, everything stops and a pause sign takes the note's place. With nothing playing, the fox naps.
The other screens can react too: while a song plays, the fox puts headphones on (see characters.headphones).

The screen is streamed, a frame at a time (like the live sound screen), not sent as a GIF: a song's line scrolling by
would take a GIF of 100 KB or more, half a minute over Bluetooth, while a streamed frame is about 1 KB. So the bar moves
on as the song plays and a new song shows at once. The animations are drawn for a moment in time; the line moves two
pixels a frame, so it always scrolls in even steps.
"""
from __future__ import annotations

import math
import re
import unicodedata

from PIL import Image, ImageEnhance

from . import birthday, characters

SCENES = ("duo", "cover", "vinyl")
DEFAULT = {"scene": "duo", "react": True, "skip": False}  # skip: no turn in the playlist while Spotify is closed
GREEN = (30, 215, 96)
PINK = (255, 110, 200)
WHITE = (255, 255, 255)
GRAY = (150, 150, 165)
TRACK = (40, 40, 48)
STEP_SECONDS = 0.09  # the animations' beat: the fox nods, the record spins, the equalizer jumps
SCROLL_STEP = 5  # pixels the line moves on each frame sent: 2.2 pictures a second, about 11 px a second
PREVIEW_SECONDS_A_FRAME = 1 / 2.2  # the page shows it at the panel's pace
PREVIEW_FRAMES = 30
FONT = {**birthday.FONT,
        "(": [".X", "X.", "X.", "X.", ".X"], ")": ["X.", ".X", ".X", ".X", "X."],
        ".": [".", ".", ".", ".", "X"], ",": ["..", "..", "..", ".X", "X."], "'": ["X", "X", ".", ".", "."],
        ":": [".", "X", ".", "X", "."], "/": ["..X", "..X", ".X.", "X..", "X.."], "?": ["XX.", "..X", ".X.", "...", ".X."],
        "+": ["...", ".X.", "XXX", ".X.", "..."], "#": ["X.X", "XXX", "X.X", "XXX", "X.X"],
        "$": [".XX", "XX.", ".X.", ".XX", "XX."], "%": ["X.X", "..X", ".X.", "X..", "X.X"],
        "=": ["...", "XXX", "...", "XXX", "..."], "\"": ["X.X", "X.X", "...", "...", "..."]}
DOT = ["..", "..", "X.", "..", ".."]  # between title, artist and album, in green
NOTE = ["0011", "0010", "0010", "1110", "1100"]
PAUSE = ["11011", "11011", "11011", "11011", "11011"]  # two bars of the same width
ZZ = ["111", "001", "010", "100", "111"]


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options if isinstance(options, dict) else {})}
    return {"scene": o["scene"] if o.get("scene") in SCENES else "duo", "react": bool(o.get("react", True)),
            "skip": bool(o.get("skip"))}


def short_title(title: str) -> str:
    """The title without the guests and the version notes, so it scrolls by in a few seconds."""
    title = re.sub(r"\s*[\(\[](feat|ft|with|com|part)\.?\s[^\)\]]*[\)\]]", "", title, flags=re.I)
    title = re.sub(r"\s+-\s+.*(remaster|version|vers[aã]o|live|ao vivo|edit|mix).*$", "", title, flags=re.I)
    return title.strip()


def plain(text: str) -> str:
    """Capitals without accents, anything the font lacks as a space."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).upper()
    text = "".join(c if c in FONT else " " for c in text)
    return re.sub(r" {2,}", " ", text).strip()


def _put(img, x, y, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), tuple(int(c) for c in color))


def _glyph(img, rows, x, y, color) -> None:
    for dy, row in enumerate(rows):
        for dx, ch in enumerate(row):
            if ch in "1X":
                _put(img, x + dx, y + dy, color)


def _pause(img, x: int, y: int) -> None:
    """The pause sign on a dark square, so it stands out over a light cover too."""
    for dy in range(-1, 6):
        for dx in range(-1, 6):
            _put(img, x + dx, y + dy, (0, 0, 0))
    _glyph(img, PAUSE, x, y, WHITE)


def accent(cover: Image.Image | None):
    """The cover's most telling color, made bright enough for the LEDs (green without a cover)."""
    if cover is None:
        return GREEN
    small = cover.convert("RGB").resize((24, 24)).quantize(8).convert("RGB")
    counts: dict = {}
    for y in range(24):
        for x in range(24):
            c = small.getpixel((x, y))
            counts[c] = counts.get(c, 0) + 1

    def score(item):
        (r, g, b), n = item
        hi, lo = max(r, g, b), min(r, g, b)
        sat = (hi - lo) / hi if hi else 0
        return n * (0.2 + sat) * (0.3 + hi / 255)

    r, g, b = max(counts.items(), key=score)[0]
    hi = max(r, g, b)
    if hi < 40 or (hi - min(r, g, b)) < 25:
        return GREEN  # a black, white or gray cover: Spotify's own green
    k = 230 / hi
    return (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))


def _same_name(album: str, title: str) -> bool:
    """The album is the song's own name, give or take " - Single", " - EP" or a version note."""
    album = re.sub(r"\s*-?\s*(SINGLE|EP)$", "", plain(short_title(album))).strip()
    return bool(album) and album == title


def columns(info: dict, color) -> list:
    """The scrolling line as columns of 5 pixels (None is dark)."""
    title = plain(short_title(info.get("title", "")))
    album = plain(info.get("album", ""))
    if _same_name(album, title):
        album = ""  # a single: the album has the song's name, said once is enough
    parts = [(title, WHITE), (plain(info.get("artist", "")), color), (album, GRAY)]
    parts = [p for p in parts if p[0]]
    cols = []
    for i, (word, tint) in enumerate(parts):
        if i:
            for rows, c in ((FONT[" "], None), (DOT, GREEN), (FONT[" "], None)):
                for k in range(len(rows[0])):
                    cols.append([c if rows[j][k] == "X" else None for j in range(5)])
                cols.append([None] * 5)
        for ch in word:
            rows = FONT[ch]
            for k in range(len(rows[0])):
                cols.append([tint if rows[j][k] == "X" else None for j in range(5)])
            cols.append([None] * 5)
    return cols


EMPTY = {"playing": False, "empty": True}
EMPTY_TRACK = (14, 60, 30)


OPEN_WORDS = {"en": "OPEN ", "es": "ABRE "}  # anything else is Portuguese


def _empty_columns(lang: str | None = None) -> list:
    """ABRA O / OPEN / ABRE in white (the app's language), SPOTIFY in green, and a gap before it comes round."""
    cols = []
    for word, tint in ((OPEN_WORDS.get(lang or "", "ABRA O "), WHITE), ("SPOTIFY", GREEN)):
        for ch in word:
            rows = FONT[ch]
            for k in range(len(rows[0])):
                cols.append([tint if rows[j][k] == "X" else None for j in range(5)])
            cols.append([None] * 5)
    return cols + [[None] * 5] * 8


def _line(img, cols: list, offset: int, y: int) -> None:
    if len(cols) <= 32:  # it fits: centered and still
        x0 = (32 - len(cols) + 1) // 2
        for i, col in enumerate(cols):
            for j, c in enumerate(col):
                if c:
                    _put(img, x0 + i, y + j, c)
        return
    for x in range(32):
        for j, c in enumerate(cols[(offset + x) % len(cols)]):
            if c:
                _put(img, x, y + j, c)


def _progress(img, info: dict, y: int) -> None:
    if info.get("empty"):  # the green bar with nothing in it
        for x in range(32):
            _put(img, x, y, EMPTY_TRACK)
        return
    duration = info.get("duration") or 0
    if duration <= 0:
        return
    filled = round(min(1.0, info.get("position", 0) / duration) * 32)
    for x in range(32):
        _put(img, x, y, GREEN if x < filled else TRACK)


def _logo(size: int) -> Image.Image:
    """Spotify's sign: a green disc with three curved bars, drawn for the size (supersampled, then blended)."""
    k = 8
    art = Image.new("RGB", (size, size), (0, 0, 0))
    c = size / 2
    r = size * 0.47
    bars = ((0.58, 0.10, 0.62), (0.47, 0.08, 0.50), (0.37, 0.065, 0.38))  # (height in the disc, thickness, half length)
    for y in range(size):
        for x in range(size):
            disc = bar = 0
            for sy in range(k):
                for sx in range(k):
                    px, py = x + (sx + 0.5) / k, y + (sy + 0.5) / k
                    if math.hypot(px - c, py - c) > r:
                        continue
                    disc += 1
                    for i, (h, w, half) in enumerate(bars):
                        cy = c - r + (2 * r) * (0.30 + 0.21 * i)  # where the bar crosses the middle
                        bend = (px - c) ** 2 / (size * 0.75)  # the bar dips at its ends
                        if abs(py - (cy + bend)) < w * size / 2 and abs(px - c) < half * r:
                            bar += 1
                            break
            n = k * k
            g = tuple(round(v * (disc - bar) / n) for v in GREEN)
            art.putpixel((x, y), tuple(max(0, min(255, int(v))) for v in g))
    return art


def _cover_art(cover: Image.Image | None, size: int, color) -> Image.Image:
    if isinstance(cover, str) and cover == "logo":  # nothing plays: Spotify's sign in the cover's place
        return _logo(size)
    if cover is None:  # a dark square with a note
        art = Image.new("RGB", (size, size), (18, 18, 24))
        _glyph(art, NOTE, size // 2 - 2, size // 2 - 3, color)
        return art
    return ImageEnhance.Color(cover.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)).enhance(1.25)


def _fox(img, x: int, y: int, step: int, asleep: bool = False) -> None:
    """The fox in headphones (no microphone), the same ones it wears on the other screens while a song plays."""
    characters.place(img, "fox", x, y, blink=asleep or step % 24 == 23)
    characters.headphones(img, x, y, 0 if asleep else step)


def _corner(img, playing: bool, step: int) -> None:
    if not playing:
        _pause(img, 27, 1)
    elif (step // 6) % 2 == 0:
        _glyph(img, NOTE, 27, 1, GREEN)


def _duo(img, info, cover, cols, color, step, offset) -> None:
    playing = info["playing"]
    empty = info.get("empty")
    img.paste(_cover_art(cover, 15, color), (1, 1))
    for i in range(17):
        for x, y in ((i, 0), (i, 16), (0, i), (16, i)):
            _put(img, x, y, tuple(v // 2 for v in color))
    bob = (step // 4) % 2 if playing else (step // 8) % 2 if empty else 0
    _fox(img, 15, 1 + bob, step if playing else 0, asleep=bool(empty))
    for i in range(8):
        h = abs(math.sin(step * 0.5 + i * 1.3)) * 0.6 + 0.4 * abs(math.sin(step * 0.23 + i)) if playing else 0.0
        tall = max(1, round(h * 5))
        for k in range(tall):
            c = color if k == tall - 1 else tuple(int(v * (0.45 + 0.1 * k)) for v in color)
            for dx in range(3):
                _put(img, i * 4 + dx, 22 - k, c if playing else tuple(v // 3 for v in color))
    if not playing and not empty:
        _pause(img, 6, 6)
    _line(img, cols, offset, 24)
    _progress(img, info, 30)


def _cover(img, info, cover, cols, color, step, offset) -> None:
    if info.get("empty"):
        img.paste(_logo(22), (5, 1))
        _line(img, cols, offset, 25)
        _progress(img, info, 31)
        return
    img.paste(_cover_art(cover, 32, color), (0, 0))
    px = img.load()
    for y in range(24, 32):
        for x in range(32):
            r, g, b = px[x, y]
            px[x, y] = (r // 6, g // 6, b // 6)
    _corner(img, info["playing"], step)
    _line(img, cols, offset, 25)
    _progress(img, info, 31)


def _vinyl(img, info, cover, cols, color, step, offset) -> None:
    playing = info["playing"]
    empty = info.get("empty")
    cx, cy, r = 22.5, 10.5, 10.0
    label = _cover_art(cover, 9, color)
    angle = step * 0.45 if playing else 0.6
    for y in range(21):
        for x in range(12, 32):
            d = math.hypot(x - cx, y - cy)
            if d > r:
                continue
            if d < 4.6:
                c = label.getpixel((max(0, min(8, int(x - cx + 4.5))), max(0, min(8, int(y - cy + 4.5)))))
            else:
                c = (12, 12, 15)
                if round(d) in (6, 8):
                    c = (42, 42, 50)
                if d > r - 1:
                    c = (60, 60, 72)
                a = math.atan2(y - cy, x - cx)
                shine = abs(((a - angle + math.pi) % (2 * math.pi)) - math.pi)
                if (shine < 0.3 or abs(shine - math.pi) < 0.3) and d > 5.2:
                    c = (120, 120, 138)
            _put(img, x, y, c)
    _put(img, round(cx), round(cy), (0, 0, 0))
    arm = ((31, 0), (31, 1), (30, 2), (30, 3), (29, 4), (28, 5)) if playing else \
        ((31, 0), (31, 1), (31, 2), (31, 3), (31, 4), (31, 5))  # paused, the arm is lifted off the record
    for x, y in arm:
        _put(img, x, y, (190, 190, 200))
    _put(img, arm[-1][0] - 1 if playing else 31, arm[-1][1] + 1, (230, 230, 240))
    bob = (step // 4) % 2 if playing else (step // 8) % 2 if empty else 0
    _fox(img, 1, 6 + bob, step if playing else 0, asleep=bool(empty))
    rise = (step // 3) % 6
    if playing and rise < 5:
        _glyph(img, NOTE, 9 + rise // 2, 4 - rise, GREEN if (step // 18) % 2 == 0 else color)
    elif empty:
        _glyph(img, ZZ, 10, 1 + (step // 8) % 2, (150, 175, 255))
    elif not playing:
        _pause(img, 10, 1)
    _line(img, cols, offset, 24)
    _progress(img, info, 30)


DRAW = {"duo": _duo, "cover": _cover, "vinyl": _vinyl}


_cache: dict = {}


def _prepared(info: dict) -> tuple:
    """The cover's color and the line's columns, worked out once per song."""
    cover = info.get("cover")
    song = (info.get("title"), info.get("artist"), info.get("album"), id(cover))
    if _cache.get("song") != song:
        color = accent(cover)
        _cache.update(song=song, cover=cover, color=color, cols=columns(info, color))
    return _cache["color"], _cache["cols"]


def live_frame(info: dict | None, options: dict | None, t: float, frame: int = 0,
               lang: str | None = None) -> Image.Image:
    """The screen at moment t (seconds, any clock) as the stream's frame number frame: what goes to the display
    now. The animations follow the time; the line moves on by frame, so it never jumps when the link is slow."""
    img = Image.new("RGB", (32, 32))
    if not info:  # Spotify is closed or plays nothing: its sign, "OPEN SPOTIFY" and the fox napping
        step = int(t / STEP_SECONDS)
        cols = _empty_columns(lang)
        DRAW[clean(options)["scene"]](img, EMPTY, "logo", cols, GREEN, step, frame * SCROLL_STEP)
        return img
    color, cols = _prepared(info)
    step = int(t / STEP_SECONDS)
    offset = frame * SCROLL_STEP if len(cols) > 32 else 0
    DRAW[clean(options)["scene"]](img, info, info.get("cover"), cols, color, step, offset)
    return img


def frames(info: dict | None, options: dict | None = None, t0: float = 0.0,
           lang: str | None = None) -> tuple[list[Image.Image], list[int]]:
    """A few seconds of the screen, for the page's preview."""
    return [live_frame(info, options, t0 + i * PREVIEW_SECONDS_A_FRAME, i, lang) for i in range(PREVIEW_FRAMES)], \
        [round(PREVIEW_SECONDS_A_FRAME * 1000)] * PREVIEW_FRAMES


def key(options: dict | None = None) -> str:
    """Sent once: the stream does the rest, until the scene changes."""
    return f"spotify-live:{clean(options)['scene']}"
