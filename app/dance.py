"""
The sound screen: animals with gamer headsets dancing to what plays on the machine or what the microphone hears.

Two ways to follow the music:
- rhythm: a GIF loop of two beats at the song's tempo, with the bounce and the lights sized by how loud it is. The
  display plays it on its own; a new one is sent when the tempo or the loudness changes.
- live (experimental): frames drawn from the sound right now (the equalizer is the real one) and streamed to the
  display as fast as it takes them.

Scenes: solo (one big animal), band (two little ones taking turns over a big equalizer) and dj (one at the decks).
"""
from __future__ import annotations

import math

from PIL import Image

from . import bigpet, characters, devices, pet

SOURCES = ("system", "mic")
MODES = ("rhythm",)  # the live mode was taken out: the panel garbles frames that come faster than ~2.5 a second
SCENES = ("solo", "band", "dj")
THEMES = ("rgb", "neon", "fire", "ice")
DEFAULT = {"source": "system", "mode": "rhythm", "scene": "solo", "character": "fox", "friend": "wolf",
           "theme": "rgb", "sensitivity": 60, "skip": False}  # skip: no turn in the playlist while nothing plays
FRAMES = 8  # two beats, four frames each
DEFAULT_BPM = 120.0


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options or {})}
    out = dict(DEFAULT)
    for key, allowed in (("source", SOURCES), ("mode", MODES), ("scene", SCENES), ("theme", THEMES)):
        out[key] = o[key] if o[key] in allowed else DEFAULT[key]
    out["skip"] = bool(o["skip"])
    out["character"] = characters.clean(o.get("character"))
    out["friend"] = characters.clean(o.get("friend") or DEFAULT["friend"])
    try:
        out["sensitivity"] = max(0, min(100, int(o.get("sensitivity", DEFAULT["sensitivity"]))))
    except (TypeError, ValueError):
        pass
    return out


def energy(level: float, quiet: bool) -> int:
    """0 quiet (it naps), 1 soft, 2 groovy, 3 loud."""
    if quiet:
        return 0
    return 1 if level < 0.25 else 2 if level < 0.55 else 3


def tempo(bpm: float) -> float:
    return bpm if 60 <= bpm <= 200 else DEFAULT_BPM


def frame_ms(bpm: float) -> int:
    """Four frames a beat, in the 10 ms steps a GIF keeps."""
    return max(60, int(round(60000 / tempo(bpm) / 4 / 10)) * 10)


# ---------- colors ----------

THEME_STOPS = {
    "neon": [(0, 230, 255), (255, 40, 200), (140, 60, 255)],
    "fire": [(255, 40, 20), (255, 130, 0), (255, 220, 40)],
    "ice": [(120, 220, 255), (60, 120, 255), (210, 240, 255)],
}


def light(theme: str, t: float, bright: float = 1.0) -> tuple[int, int, int]:
    if theme not in THEME_STOPS:
        return devices.rainbow(t, bright)
    stops = THEME_STOPS[theme]
    t = (t % 1.0) * len(stops)
    a, b = stops[int(t) % len(stops)], stops[(int(t) + 1) % len(stops)]
    f = t - int(t)
    return tuple(round((x + (y - x) * f) * bright) for x, y in zip(a, b))


def _put(img, x, y, color) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), tuple(int(c) for c in color[:3]))


# ---------- pieces ----------

NOTE = ["0011", "0010", "0010", "1110", "1100"]
ZZ = ["111", "001", "010", "100", "111"]


def _glyph(img, rows, x, y, color) -> None:
    for dy, row in enumerate(rows):
        for dx, ch in enumerate(row):
            if ch == "1":
                _put(img, x + dx, y + dy, color)


def _equalizer(img, heights: list[float], top: int, bottom: int, theme: str, shift: float, bars: int = 8) -> None:
    """Bars of 3 columns with a gap, from bottom up to top at full height; the tip is brighter."""
    tall = bottom - top + 1
    width = 32 // bars
    for i in range(bars):
        h = max(1, min(tall, round(heights[i % len(heights)] * tall)))
        for k in range(h):
            y = bottom - k
            bright = 1.0 if k == h - 1 else 0.55 + 0.35 * k / max(1, tall)
            color = light(theme, shift + i / bars * 0.6 + k / tall * 0.25, bright)
            for dx in range(width - 1):
                _put(img, i * width + dx, y, color)


def _small_headset(img, name: str, x: int, y: int, theme: str, t: float, mic: bool = False) -> None:
    """The headset on a 16x16 character at (x, y), lit in the theme's color. Only the DJ has a microphone."""
    glow = light(theme, t)
    characters.headset(img, x, y, glow, mic=glow if mic else None, name=name)


def _notes(img, step: int, theme: str, lively: bool) -> None:
    if not lively:
        return
    rise = step % 4
    _glyph(img, NOTE, 1, 4 - rise // 2, light(theme, 0.1 + step / FRAMES))
    if step % 8 >= 4:
        _glyph(img, NOTE, 27, 5 - rise // 2, light(theme, 0.6 + step / FRAMES))


def _corner_notes(img, step: int, theme: str) -> None:
    """The solo scene's notes, one in each top corner, clear of the ears and the headphones. Both stay up the whole
    loop and sway a pixel on alternate beats, so nothing blinks."""
    for i, x in enumerate((0, 28)):
        lift = 1 if (step // 2 + i) % 2 == 0 else 0
        _glyph(img, NOTE, x, 1 - lift, light(theme, 0.1 + i * 0.5 + step / FRAMES))


SOLO_SPARKS = ((2, 23), (29, 23), (15, 1))  # the bottom corners and between the ears: never on the face
BAND_SPARKS = ((15, 1), (1, 18), (30, 18))  # between the two heads and under their chins, off the faces
DJ_SPARKS = ((2, 11), (29, 11), (2, 16), (29, 16))  # beside the DJ, under the notes


def _sparks(img, step: int, theme: str, spots=((3, 12), (28, 14), (5, 22), (26, 3))) -> None:
    for i, (x, y) in enumerate(spots):
        if (step + i) % 4 == 0:
            color = light(theme, i / 4 + step / FRAMES)
            _put(img, x, y, color)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                _put(img, x + dx, y + dy, tuple(c // 2 for c in color))


def _zz(img, step: int, x: int = 26, y: int = 1) -> None:
    _glyph(img, ZZ, x, y + (step // 2) % 2, (170, 190, 255))


def _face_headset(img, hy: int, step: int, theme: str, t: float) -> None:
    """Over-ear headphones on the canine diamond face, made for listening (no gamer mic across the cheek): a band
    over the head that goes on behind the ears, and dark cups whose middle glows in the theme's color, brighter on
    the beat. hy is the head's origin, as pet._face_headphones takes it."""
    band, cup, rim = (130, 130, 150), (62, 62, 80), (44, 44, 58)
    y0 = hy - 7  # the face's row 0
    for x in range(12, 20):  # between the ears; it runs on behind them
        _put(img, x, y0 + 6, band)
    for x, y in ((2, 8), (29, 8)):  # out from behind the ears, onto the cups
        _put(img, x, y0 + y, band)
    glow = light(theme, t, 1.0 if step % 4 < 2 else 0.55)
    for outer, inner in ((0, 1), (31, 30)):  # beside the face, not over it: 2 wide and 7 tall
        for y in range(9, 16):
            _put(img, outer, y0 + y, rim if y in (9, 15) else cup)
            _put(img, inner, y0 + y, rim if y in (9, 15) else cup)
        for y in (11, 12, 13):
            _put(img, outer, y0 + y, glow)


# ---------- scenes ----------

def _bob(step: int, level: int, offbeat: bool = False) -> int:
    """Down on the beat, back up: a 4-frame bounce, deeper when it is loud."""
    phase = (step + (2 if offbeat else 0)) % 4
    if level <= 0:
        return 0
    depth = 1 if level == 1 else 2
    return (depth, depth // 2 + (1 if depth == 2 else 0), 0, 0)[phase] if depth == 2 else (1, 0, 0, 0)[phase]


def _solo(img, o: dict, step: int, level: int, heights: list[float], shift: float, mascot) -> None:
    name = o["character"]
    dy = _bob(step, level)
    _equalizer(img, heights, 26, 31, o["theme"], shift)  # behind: the big face covers the middle when it dips
    spec = bigpet.spec_for(name) or bigpet.spec_for("fox")
    foxface = name != characters.MASCOT and spec.get("kind") in ("fox", "wolf")  # the canine diamond face
    if name == characters.MASCOT and mascot is not None:
        art = mascot.convert("RGBA").resize((20, 20), Image.Resampling.NEAREST)
        img.paste(art.convert("RGB"), (6, 4 + dy), art)
        hx, hy = 4, 2 + dy
    else:
        eyes = "sleep" if level == 0 else ("happy" if step % 4 in (0, 1) and level >= 2 else "open")
        hx, hy = bigpet.draw(img, name if bigpet.spec_for(name) else "fox", "face", eyes, 0, 0, dy - 3)
    if level:
        if foxface:
            _face_headset(img, hy, step, o["theme"], shift)
        else:
            pet._headphones(img, hx, hy, step, True)
            glow = light(o["theme"], shift)
            _put(img, hx + 0, hy + 10, glow)
            _put(img, hx + 23, hy + 10, glow)
    else:
        _zz(img, step, 29)  # in the corner, off the ear
    if level:
        _corner_notes(img, step, o["theme"])
    if level == 3:
        _sparks(img, step, o["theme"], SOLO_SPARKS)


def _band(img, o: dict, step: int, level: int, heights: list[float], shift: float, mascot) -> None:
    # the friend first: the headsets need the room, so the lead stands a little in front
    for i, name, x in ((1, o["friend"], 15), (0, o["character"], 1)):
        dy = _bob(step, level, offbeat=i == 1)
        blink = level == 0 or (level >= 2 and (step + i * 2) % 8 == 6)
        characters.place(img, name, x, 2 + dy, blink=blink, mascot=mascot)
        if level:
            _small_headset(img, name, x, 2 + dy, o["theme"], shift + i * 0.5)
    if level == 0:
        _zz(img, step, 14, 20)  # under the two heads, where the quiet equalizer leaves room
    if level == 3:
        _sparks(img, step, o["theme"], BAND_SPARKS)
    _equalizer(img, heights, 20, 31, o["theme"], shift)


def _dj(img, o: dict, step: int, level: int, heights: list[float], shift: float, mascot) -> None:
    dy = _bob(step, level)
    characters.place(img, o["character"], 8, 1 + dy, blink=level == 0, mascot=mascot)
    if level:
        _small_headset(img, o["character"], 8, 1 + dy, o["theme"], shift, mic=True)
    else:
        _zz(img, step)
    if level:
        _corner_notes(img, step, o["theme"])
    # the table: a light strip, two records spinning and the mixer's sliders in the middle
    for x in range(32):
        _put(img, x, 19, light(o["theme"], shift + x / 32))
        for y in range(20, 32):
            _put(img, x, y, (52, 52, 68))
    angle = (step / FRAMES) * 2 * math.pi * (2 if level >= 2 else 1) * (1 if level else 0)
    for cx in (6, 25):
        for y in range(21, 30):
            for x in range(cx - 4, cx + 5):
                d = (x - cx) ** 2 + (y - 25) ** 2
                if d <= 17:
                    color = light(o["theme"], shift + cx / 32) if d <= 2 else (40, 40, 50) if d in (8, 9, 10) else (8, 8, 12)
                    _put(img, x, y, color)
        hx = cx + round(3 * math.cos(angle + cx))
        hy = 25 + round(3 * math.sin(angle + cx))
        _put(img, hx, hy, (200, 200, 220))
    for i in range(4):
        x = 13 + i * 2
        h = max(1, round(heights[i * 2] * 8))
        for k in range(8):
            _put(img, x, 30 - k, light(o["theme"], shift + i / 4, 1.0) if k < h else (50, 50, 64))
    if level == 3:
        _sparks(img, step, o["theme"], DJ_SPARKS)


SCENE_DRAW = {"solo": _solo, "band": _band, "dj": _dj}


def _fake_heights(step: int, level: int) -> list[float]:
    """An equalizer for the rhythm loop: the bass kicks on the beat, the rest ripples."""
    if level == 0:
        return [0.08] * 8
    top = (0.45, 0.7, 1.0)[level - 1]
    out = []
    for i in range(8):
        wave = 0.5 + 0.5 * abs(math.sin(step * 0.9 + i * 1.7))
        kick = 1.0 if step % 4 == 0 and i < 3 else 0.75 if step % 4 == 1 and i < 3 else 0.0
        out.append(max(0.15, min(1.0, top * max(wave * (0.6 if i < 3 else 0.85), kick))))
    return out


def rhythm_frames(options: dict, bpm: float, level: int, mascot=None) -> tuple[list[Image.Image], list[int]]:
    """A loop of two beats at the song's tempo."""
    o = clean(options)
    draw = SCENE_DRAW[o["scene"]]
    ms = frame_ms(bpm) if level else 250
    frames = []
    for step in range(FRAMES):
        img = Image.new("RGB", (32, 32), (0, 0, 0))
        draw(img, o, step, level, _fake_heights(step, level), step / FRAMES, mascot)
        frames.append(img)
    return frames, [ms] * FRAMES


def live_frame(options: dict, snap: dict, now: float, mascot=None) -> Image.Image:
    """One frame from the sound right now: the real equalizer, a bounce on each beat."""
    o = clean(options)
    level = energy(snap.get("level", 0.0), snap.get("quiet", True))
    age = snap.get("beatAge", 9.0)
    beat_len = 60 / tempo(snap.get("bpm", 0.0))
    step = 0 if age < beat_len * 0.25 else 1 if age < beat_len * 0.5 else 2  # where in the bounce we are
    if level == 0:
        step = int(now * 2) % FRAMES
    img = Image.new("RGB", (32, 32), (0, 0, 0))
    heights = [max(0.06, b) for b in snap.get("bands") or [0.0] * 8]
    SCENE_DRAW[o["scene"]](img, o, step, level, heights, (now / 4) % 1.0, mascot)
    return img
