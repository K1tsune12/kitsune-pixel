"""
The virtual pet screen: only the animal, big and calm, reacting with no text at all.

It barely moves (a slow breath, a blink, a tail that sways once a loop); what changes is its face and what it holds.
Its mood comes from one of five sources: the time of day, a weekly routine (days and hours, each with a mood: coffee
in the morning, work on weekdays, games at the weekend...), the weather, a mood the user picks, or all of it together
(automatic). On top of any of them it can dress for the real weather, play along while a game runs (a headset and a
controller, reacting to the FPS and the PC's heat) and have a few surprises (a party on the user's birthday).

The animal is drawn by bigpet on the mold of the approved fox: the whole body sitting, or only the face.
"""
from __future__ import annotations

import datetime as dt
import math
import random
import re

from PIL import Image

from . import bigpet, characters, devices, live, moon, night

SOURCES = ("auto", "routine", "time", "weather", "mood")
PERIODS = ("now", "morning", "afternoon", "evening", "night")
WEATHERS = ("now", "clear", "hot", "cloudy", "rain", "storm", "snow", "cold")
MOODS = ("happy", "play", "calm", "sleepy", "sleep", "love", "angry", "sad", "surprised", "party", "gaming", "work",
         "coffee", "study", "chill", "workout")
LOOKS = ("body", "face")
BACKGROUNDS = ("none", "ground", "scene")
MAX_RULES = 16
DEFAULT_ROUTINE = [
    {"days": [1, 1, 1, 1, 1, 0, 0], "from": "08:00", "to": "10:00", "mood": "coffee"},
    {"days": [1, 1, 1, 1, 1, 0, 0], "from": "10:00", "to": "22:00", "mood": "work"},
    {"days": [0, 0, 0, 0, 0, 1, 1], "from": "10:00", "to": "00:00", "mood": "gaming"},
    {"days": [1, 1, 1, 1, 1, 1, 1], "from": "00:00", "to": "07:00", "mood": "sleep"},
]
DEFAULT = {"character": "fox", "look": "body", "source": "auto", "period": "now", "weather": "now", "mood": "happy",
           "background": "none", "game": True, "dress": True, "surprises": False, "birthday": "",
           "routine": DEFAULT_ROUTINE}
FAKE_WEATHER = {
    "clear": {"temp": 25, "kind": "clear"}, "hot": {"temp": 34, "feels": 37, "kind": "clear"},
    "cloudy": {"temp": 20, "kind": "cloudy"}, "rain": {"temp": 19, "kind": "rain"},
    "storm": {"temp": 21, "kind": "storm"}, "snow": {"temp": -2, "kind": "snow"},
    "cold": {"temp": 5, "kind": "cloudy"},
}
FRAMES, FRAME_MS = 16, 250
BREATH, BLINK = {6, 7, 8, 9}, {13}
TIME = re.compile(r"^(\d{1,2}):(\d{2})$")


# ---------- options ----------

def _minutes(value, default: int) -> int:
    m = TIME.match(str(value or ""))
    if not m:
        return default
    hours, minutes = int(m.group(1)), int(m.group(2))
    if hours == 24 and minutes == 0:
        return 24 * 60
    if hours > 23 or minutes > 59:
        return default
    return hours * 60 + minutes


def _hhmm(minutes: int) -> str:
    minutes %= 24 * 60  # the end of the day is written 00:00, like a clock does
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def clean_routine(rules) -> list[dict]:
    out = []
    for rule in rules if isinstance(rules, list) else []:
        if not isinstance(rule, dict):
            continue
        raw = rule.get("days")
        raw = raw if isinstance(raw, list) else []
        days = [1 if d in (1, True, "1") else 0 for d in (raw + [0] * 7)[:7]]
        if not any(days):
            continue
        start, end = _minutes(rule.get("from"), 0), _minutes(rule.get("to"), 24 * 60)
        out.append({"days": days, "from": _hhmm(start), "to": _hhmm(end),
                    "mood": rule.get("mood") if rule.get("mood") in MOODS else "happy"})
        if len(out) == MAX_RULES:
            break
    return out


def _birthday(value) -> str:
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})\s*$", str(value or ""))
    if not m:
        return ""
    day, month = int(m.group(1)), int(m.group(2))
    try:
        dt.date(2024, month, day)  # a leap year, so 29/02 is fine
    except ValueError:
        return ""
    return f"{day:02d}/{month:02d}"


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options or {})}
    return {"character": characters.clean(o.get("character")),
            "look": o["look"] if o.get("look") in LOOKS else "body",
            "source": o["source"] if o.get("source") in SOURCES else "auto",
            "period": o["period"] if o.get("period") in PERIODS else "now",
            "weather": o["weather"] if o.get("weather") in WEATHERS else "now",
            "mood": o["mood"] if o.get("mood") in MOODS else "happy",
            "background": o["background"] if o.get("background") in BACKGROUNDS else "none",
            "game": bool(o.get("game", True)), "dress": bool(o.get("dress", True)),
            "surprises": bool(o.get("surprises")), "birthday": _birthday(o.get("birthday")),
            "routine": clean_routine(o.get("routine"))}


# ---------- what it does now ----------

def period_of(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 23:
        return "evening"
    return "night"


PERIOD_MOOD = {"morning": "happy", "afternoon": "play", "evening": "calm", "night": "sleep"}
WEATHER_MOOD = {"clear": "happy", "partly": "happy", "cloudy": "calm", "fog": "calm", "rain": "calm",
                "storm": "surprised", "snow": "happy"}


def routine_mood(rules: list[dict], now: dt.datetime) -> str | None:
    """The mood of the last rule that covers this moment, or None. A rule that ends before it starts (22:00 to
    06:00, or 10:00 to 00:00) runs up to or past midnight; one that starts and ends at the same time takes the whole
    day."""
    minute, day = now.hour * 60 + now.minute, now.weekday()
    found = None
    for rule in rules:
        start, end = _minutes(rule["from"], 0), _minutes(rule["to"], 24 * 60)
        days = rule["days"]
        if start < end:
            hit = days[day] and start <= minute < end
        elif start > end:
            hit = (days[day] and minute >= start) or (days[(day - 1) % 7] and minute < end)
        else:
            hit = bool(days[day])
        if hit:
            found = rule["mood"]
    return found


def _auto_mood(now: dt.datetime) -> str:
    """By the hour: awake and calm through the evening, with fireflies around, until it lies down at 23:00."""
    return PERIOD_MOOD[period_of(now.hour)]


def resolve(options: dict, now: dt.datetime, real_weather: dict | None, game_mood: str | None) -> dict:
    """
    What the pet does right now: {"mood", "period", "weather" (dict or None), "game" (gamer mood or None)}.
    game_mood is the gamer screen's mood (play, sweat, fire, party) while a game runs, else None.
    """
    o = clean(options)
    period = period_of(now.hour)
    weather_data = real_weather if o["dress"] else None
    if o["source"] == "time":
        period = period if o["period"] == "now" else o["period"]
        mood = _auto_mood(now) if o["period"] == "now" else PERIOD_MOOD[period]
    elif o["source"] == "routine":
        mood = routine_mood(o["routine"], now) or _auto_mood(now)
    elif o["source"] == "weather":
        weather_data = (real_weather or FAKE_WEATHER["clear"]) if o["weather"] == "now" \
            else {**FAKE_WEATHER[o["weather"]], "isDay": True}
        mood = WEATHER_MOOD.get(weather_data.get("kind"), "calm")
        if o["weather"] == "cold" or weather_data.get("temp", 20) <= 8:
            mood = "calm"
    elif o["source"] == "mood":
        mood = o["mood"]
    else:
        mood = _auto_mood(now)
        if real_weather and real_weather.get("kind") == "storm" and mood != "sleep":
            mood = "surprised"
    if o["surprises"]:
        if o["birthday"] == now.strftime("%d/%m"):
            mood = "party"
        elif now.weekday() == 4 and 18 <= now.hour < 23 and mood not in ("sleep", "gaming"):
            mood = "party"  # Friday night
        elif now.minute == 0 and mood not in ("sleep",):
            mood = "happy"  # every full hour, a little joy
    game = None
    if game_mood and (o["game"] or mood == "gaming"):
        mood, game = "gaming", game_mood
    elif mood == "gaming":
        game = "play"
    if weather_data and "isDay" not in weather_data:
        weather_data = {**weather_data, "isDay": not (period == "night" or now.hour >= 19)}
    return {"mood": mood, "period": period, "weather": weather_data, "game": game}


def key(options: dict, state: dict) -> str:
    w = state["weather"] or {}
    o = clean(options)
    o.pop("routine")  # the rules only matter through the mood they give
    return f"{sorted(o.items())}:{state['mood']}:{state['period']}:{state['game']}:" \
           f"{w.get('kind')}:{w.get('temp')}:{w.get('isDay')}:{state.get('device')}:{bool(state.get('music'))}:" \
           f"{moon.key(state.get('moon'))}:{bool(state.get('wet'))}"


# ---------- drawing helpers ----------

_put = live._put


def _glyph(img, rows, x, y, color) -> None:
    for ry, row in enumerate(rows):
        for rx, bit in enumerate(row):
            if bit == "1":
                _put(img, x + rx, y + ry, color)


SLEEPY_BLUE = (40, 75, 255)  # deeper than the night sky's clouds, so the sleepy z stands out in front of one


def _sleepy_z(img, start, end, step) -> None:
    """A little z that comes out by the head and floats up and away, fading in and out, once a loop."""
    t = step % FRAMES
    x = start[0] + (end[0] - start[0]) * t // (FRAMES - 1)
    y = start[1] + (end[1] - start[1]) * t // (FRAMES - 1)
    glow = min(1.0, (t + 1) / 3, (FRAMES - t) / 4)
    _glyph(img, ["11", "01", "10", "11"], x, y, _fade(SLEEPY_BLUE, glow))


def _fade(color, amount):
    return tuple(round(c * amount) for c in color)


def _pulse(step, phase=0.0):
    return 0.3 + 0.7 * (0.5 + 0.5 * math.sin(step * math.pi / 8 + phase))


ZZ = ["111", "001", "010", "100", "111"]
HEART4 = ["1001", "1111", "0110"]
NOTE = ["0011", "0010", "0010", "1110", "1100"]
BANG = ["11", "11", "11", "00", "11"]
ANGER = ["1001", "0110", "0110", "1001"]


def _background(img, kind: str, period: str, weather_data: dict | None, step: int) -> None:
    w = weather_data or {}
    sky_kind = w.get("kind")
    hours = {"morning": 9.0, "afternoon": 14.0, "evening": 19.5, "night": 1.0}[period]
    if kind == "scene":
        top, bottom = live._sky_colors(hours, sky_kind, 6.0, 18.5)
        live._gradient(img, 0, 0, 32, 28, top, bottom)
    if kind in ("ground", "scene"):
        ground = (190, 200, 225) if sky_kind == "snow" else (26, 110, 46)
        for x in range(32):
            for y in range(28, 32):
                tone = 1.0 if y == 28 else 0.7 if y < 31 else 0.5
                _put(img, x, y, live._dim(ground, tone if (x + y) % 5 else tone * 0.85))
        if period == "night" and sky_kind in (None, "clear", "partly"):
            live._stars(img, step, 0, 32, 12)


def _fireflies(img, step: int) -> None:
    """Nine fireflies drifting in slow little loops all around the pet (it covers the ones behind it), each
    glowing up and down on its own beat, with a faint halo while it is brightest."""
    rnd = random.Random(3)
    spots = ((2, 8), (5, 20), (1, 27), (9, 3), (22, 2), (29, 9), (27, 18), (30, 25), (15, 29))
    for i, (bx, by) in enumerate(spots):
        turn = (step + rnd.randrange(16)) * math.pi / 8
        x = bx + round(1.4 * math.cos(turn) * (1 if i % 2 else -1))
        y = by + round(1.4 * math.sin(turn))
        glow = _pulse(step, rnd.random() * 6.28)
        _put(img, x, y, _fade((215, 255, 100), glow))
        if glow > 0.85:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                _put(img, x + dx, y + dy, _fade((120, 170, 40), 0.45))


def _confetti(img, step: int) -> None:
    rnd = random.Random(7)
    colors = ((255, 90, 120), (255, 220, 70), (90, 220, 255), (150, 255, 120), (200, 120, 255))
    for i in range(8):
        x = rnd.choice((rnd.randrange(0, 5), rnd.randrange(27, 32)))
        y = (rnd.randrange(32) + step // 2) % 32
        _put(img, x, y, colors[i % len(colors)])


# --- what floats between the ears (cols 8-15 of the head, rows 0-5) ---

def _between(img, hx, hy, mood, step, game, hat=True, music=False) -> None:
    cx = hx + 10
    top = max(0, hy - 2) if hy > 2 else 0
    if mood == "sleep":
        _glyph(img, ZZ, cx + 0, top, _fade((150, 175, 255), _pulse(step)))
    elif mood == "sleepy":
        if hat:  # over the head: it comes out of the top, between the ears
            _sleepy_z(img, (cx + 1, top + 2), (cx + 2, top - 3), step)
        else:  # the standing pet: out by the side of its head
            _sleepy_z(img, (cx - 3, top + 5), (cx + 1, top), step)
    elif mood == "love":
        t = step % 16
        _glyph(img, HEART4, cx, top + 2 - t // 5, _fade((255, 80, 140), max(0.0, 1 - t / 15)))
    elif mood == "happy" and step % 8 in (2, 3):
        for x, y in ((cx - 2, top + 2), (cx + 5, top + 2), (cx + 1, top), (cx + 2, top)):
            _put(img, x, y, (255, 225, 110))
    elif mood == "surprised":
        _glyph(img, BANG, cx + 1, top, (255, 220, 70))
    elif mood == "angry":
        if step % 8 < 6:
            _glyph(img, ANGER, cx, top + 1, (255, 70, 60))
    elif mood == "sad":
        live.cloud(img, "far", cx - 2, top, live.CLOUD_TONES["rain"])  # its own little cloud
        for i, x in enumerate((cx - 1, cx + 2, cx + 4)):
            if (step + i * 3) % 6 < 3:
                _put(img, x, top + 3 + (step + i * 3) % 6, (110, 170, 255))
    elif music and mood not in MUSIC_SKIPS and not (mood == "happy" and step % 8 in (2, 3)):
        t = step % 16
        _glyph(img, NOTE, cx, top + 1 - t // 8, _fade(MUSIC_NOTES[(step // 16) % 2], _pulse(step)))
    elif mood in ("chill",) or (mood == "gaming" and game == "play"):
        t = step % 16
        _glyph(img, NOTE, cx, top + 1 - t // 8, _fade((120, 200, 255), _pulse(step)))
    elif mood == "party" and hat:
        _party_hat(img, hx, hy)
    elif mood == "gaming" and game == "party":
        if step % 8 in (2, 3):
            for x, y in ((cx - 2, top + 2), (cx + 5, top + 2), (cx + 1, top)):
                _put(img, x, y, (255, 225, 110))


def _party_hat(img, hx, hy) -> None:
    colors = ((255, 90, 140), (255, 220, 70))
    base = hy + 6
    for row in range(6):
        half = 2 - row // 2  # wide on the head, the point up
        y = base - 1 - row
        for x in range(hx + 11 - half, hx + 13 + half):
            _put(img, x, y, colors[(row // 2) % 2])
    _put(img, hx + 11, base - 7, (255, 255, 255))
    _put(img, hx + 12, base - 7, (255, 255, 255))


# --- things it wears or holds (head origin hx, hy; body pieces depend on the look) ---

def _sunglasses(img, hx, hy, step: int | None = None) -> None:
    lens, shine = (20, 20, 30), (120, 120, 150)
    for x0 in (4, 15):
        for dx in range(5):
            for dy in range(3):
                if (dx, dy) not in ((0, 2), (4, 2)):
                    _put(img, hx + x0 + dx, hy + 9 + dy, lens)
        _put(img, hx + x0 + 1, hy + 9, shine)
    for x in list(range(9, 15)) + [2, 3, 20, 21]:
        _put(img, hx + x, hy + 9, lens)
    if step is not None:  # half speed, like the standing fox
        characters.glint(lambda px, py, c: _put(img, hx + px, py, c), [range(4, 9), range(15, 20)], hy + 9,
                         (step // 2) % 8, (2, hy + 8))


def _beanie(img, hx, hy, color=(230, 60, 80)) -> None:
    cuff = live._dim(color, 0.75)
    rows = {3: (8, 15), 4: (6, 17), 5: (5, 18), 6: (5, 18)}
    for y, (a, b) in rows.items():
        for x in range(a, b + 1):
            _put(img, hx + x, hy + y, color if (x + y) % 4 else live._dim(color, 0.88))
    for x in range(4, 20):
        _put(img, hx + x, hy + 7, cuff)
    for x, y in ((11, 1), (12, 1), (11, 2), (12, 2)):
        _put(img, hx + x, hy + y, (255, 255, 255))


def _face_beanie(img, hy, color=(230, 60, 80)) -> None:
    """The beanie on the big diamond face: it stands on the head, the ears out on both sides, with a folded rim."""
    top = hy - 7
    for y, (a, b) in {2: (13, 18), 3: (11, 20), 4: (10, 21), 5: (10, 21), 6: (9, 22), 7: (9, 22)}.items():
        for x in range(a, b + 1):
            edge = x in (a, b) and y > 2
            _put(img, x, top + y, live._dim(color, 0.8 if edge else 1.0 if (x + y) % 4 else 0.88))
    for y, (a, b) in {8: (8, 23), 9: (8, 23), 10: (9, 22)}.items():  # the rim, ribbed
        for x in range(a, b + 1):
            _put(img, x, top + y, live._dim(color, (0.72 if x % 2 else 0.6) * (0.85 if y == 10 else 1)))
    for x, y in ((15, 0), (16, 0), (14, 1), (15, 1), (16, 1), (17, 1)):
        _put(img, x, top + y, (255, 255, 255) if y == 0 or x in (15, 16) else (205, 210, 225))


def _scarf(img, look, hx, hy, dy, color=(60, 150, 255), head=None) -> None:
    """head: the picture of the face alone on black, for the scarf to follow its jaw."""
    light = bigpet._mix(color, (255, 255, 255), 0.45)
    if look == "face":
        jaw = {x: max((y for y in range(32) if head.getpixel((x, y)) != (0, 0, 0)), default=None) for x in range(7, 25)}
        for x, low in jaw.items():
            for y in range((low or 99) + 1, min(32, (low or 99) + 4)):
                _put(img, x, y, light if x % 3 == 0 else color)
        for y in range(jaw[21] + 4, min(32, jaw[21] + 7)):  # the loose end
            for x in (21, 22):
                _put(img, x, y, light if y % 3 == 0 else color)
        return
    for y in range(16, 19):
        for x in range(9, 23):
            _put(img, x, y + dy, light if x % 3 == 0 else color)
    for y in range(19, 24):
        for x in (19, 20):
            _put(img, x, y + dy, light if y % 3 == 0 else color)


def _sweat(img, hx, hy, step) -> None:
    y = hy + 6 + (step // 4) % 4
    for dx, dy, c in ((0, 0, (160, 215, 255)), (0, 1, (110, 180, 255)), (-1, 1, (160, 215, 255))):
        _put(img, hx + 22 + dx, y + dy, c)


def _umbrella(img, color=(255, 90, 120)) -> None:
    light = bigpet._mix(color, (255, 255, 255), 0.35)
    rows = {0: (12, 19), 1: (8, 23), 2: (5, 26), 3: (3, 28)}
    for y, (a, b) in rows.items():
        for x in range(a, b + 1):
            _put(img, x, y, light if (x // 4) % 2 else color)
    for x in range(3, 29):
        if x % 4 != 1:
            _put(img, x, 4, color)
    for y in range(4, 22):
        _put(img, 27, y, (170, 170, 185))
    _put(img, 26, 22, (170, 170, 185))
    _put(img, 25, 21, (170, 170, 185))


MUSIC_SET = (70, 70, 90)
MUSIC_LIGHT = ((30, 215, 96), (20, 140, 60))
MUSIC_NOTES = ((30, 215, 96), (255, 110, 200))
MUSIC_SKIPS = ("sleep", "workout", "party")  # moods that keep their own look while a song plays


def _music_light(step):
    return MUSIC_LIGHT[0] if step % 4 < 2 else MUSIC_LIGHT[1]


def _gamer_light(step, music: bool):
    """The gaming headset's blue light; with a song playing too, it beats in the song's green."""
    return _music_light(step) if music else (90, 230, 255) if step % 8 < 4 else (60, 150, 255)


def _headphones(img, hx, hy, step, gamer: bool, music: bool = False) -> None:
    band = (130, 130, 150) if gamer else MUSIC_SET if music else (255, 255, 255)
    cup = (70, 70, 90) if gamer else MUSIC_SET if music else (255, 90, 140)
    for x in range(6, 18):
        _put(img, hx + x, hy + 4, band)
    for x, y in ((4, 5), (5, 5), (18, 5), (19, 5), (3, 6), (20, 6), (2, 7), (21, 7)):
        _put(img, hx + x, hy + y, band)
    for x0 in (0, 22):
        for dx in range(2):
            for y in range(8, 13):
                _put(img, hx + x0 + dx, hy + y, cup)
    if music and not gamer:
        _put(img, hx + 0, hy + 10, _music_light(step))
        _put(img, hx + 23, hy + 10, _music_light(step))
    if gamer:
        light = _gamer_light(step, music)
        _put(img, hx + 0, hy + 10, light)
        _put(img, hx + 23, hy + 10, light)
        for x, y in ((1, 13), (2, 14)):  # short, beside the cheek
            _put(img, hx + x, hy + y, band)
        _put(img, hx + 3, hy + 15, light)


def _prop_box(look, dy, hy):
    """Where something held in the paws goes: (top row) for the body, or under the chin for the face."""
    return 21 + dy if look == "body" else min(31, hy + 17)


def _laptop(img, look, hy, dy, step) -> None:
    top = _prop_box(look, dy, hy)
    shell, edge = (175, 180, 195), (125, 130, 145)
    height = 7 if look == "body" else max(2, 31 - top)
    for y in range(top, min(32, top + height)):
        for x in range(9, 23):
            _put(img, x, y, edge if x in (9, 22) or y == top else shell)
    glow = _fade((110, 210, 255), 0.55 + 0.45 * _pulse(step))
    mid = top + min(3, height // 2)
    for x, y in ((15, mid), (16, mid), (15, mid + 1), (16, mid + 1)):
        if y < 32:
            _put(img, x, y, glow)
    for x in range(7, 25):
        _put(img, x, min(31, top + height), edge)


def _book(img, look, hy, dy) -> None:
    top = _prop_box(look, dy, hy) + (1 if look == "body" else 0)
    cover, page, line = (200, 80, 80), (250, 245, 230), (190, 185, 175)
    height = 6 if look == "body" else max(2, 31 - top)
    for y in range(top, min(32, top + height)):
        for x in range(8, 24):
            if x in (8, 23) or y == top + height - 1:
                _put(img, x, y, cover)
            elif x in (15, 16):
                _put(img, x, y, (150, 60, 60))
            else:
                _put(img, x, y, line if (y - top) % 2 == 1 and x not in (9, 14, 17, 22) else page)


def _mug(img, look, hy, dy, step) -> None:
    if look == "body":
        x0, y0 = 19, 21 + dy
    else:
        x0, y0 = 23, min(26, hy + 15)
    white, red, coffee = (240, 240, 245), (230, 80, 80), (110, 60, 35)
    for y in range(y0, y0 + 5):
        for x in range(x0, x0 + 5):
            _put(img, x, y, coffee if y == y0 else red if y == y0 + 2 else white)
    for y in range(y0 + 1, y0 + 4):
        _put(img, x0 + 5, y, white)
    t = step % 8
    for i, sx in enumerate((x0 + 1, x0 + 3)):
        sy = y0 - 2 - ((t + i * 4) % 8) // 2
        _put(img, sx + (1 if (t + i) % 4 < 2 else 0), sy, _fade((200, 200, 210), 1 - ((t + i * 4) % 8) / 9))


def _controller(img, look, hy, dy, step) -> None:
    top = _prop_box(look, dy, hy) + (2 if look == "body" else 0)
    body = (70, 70, 90)
    for y in range(top, min(32, top + 3)):
        for x in range(10, 22):
            if (x, y - top) not in ((10, 0), (21, 0)):
                _put(img, x, y, body)
    _put(img, 12, top + 1, (200, 200, 210))
    _put(img, 11, top + 1, (200, 200, 210))
    _put(img, 12, top, (200, 200, 210))
    colors = ((255, 80, 80), (80, 200, 255), (120, 255, 120), (255, 220, 80))
    _put(img, 19, top, colors[(step // 2) % 4])
    _put(img, 20, top + 1, colors[(step // 2 + 2) % 4])


def _dumbbell(img, look, hy, dy) -> None:
    y = _prop_box(look, dy, hy) + (3 if look == "body" else 1)
    for x in range(10, 22):
        _put(img, x, y, (170, 170, 185))
    for x0 in (7, 22):
        for x in range(x0, x0 + 3):
            for yy in range(y - 2, y + 3):
                _put(img, x, yy, (60, 60, 75))


def _headband(img, hx, hy) -> None:
    for x in range(3, 21):
        _put(img, hx + x, hy + 7, (235, 60, 70))
    for x, y in ((1, 8), (2, 8), (1, 9), (0, 10)):
        _put(img, hx + x, hy + y, (235, 60, 70))


def _flames(img, step) -> None:
    rnd = random.Random(step // 2)
    for x in (0, 1, 2, 29, 30, 31):
        height = rnd.randint(2, 5)
        for k in range(height):
            color = (255, 220, 60) if k == height - 1 else (255, 120, 30) if k > 0 else (220, 40, 30)
            _put(img, x, 31 - k, color)


def _tear(img, hx, hy, step) -> None:
    _put(img, hx + 6, hy + 12 + (step // 3) % 4, (110, 170, 255))


# ---------- the standing fox (standfox): head box at x 0..17, eyes at rows hy+7..8, ground on the right ----------

def _st_sunglasses(img, hy, step: int | None = None) -> None:
    lens, shine = (20, 20, 30), (120, 120, 150)
    for x0 in (4, 10):
        for dx in range(4):
            for dy in (0, 1):
                if not (dy == 1 and dx in (0, 3)):
                    _put(img, x0 + dx, hy + 7 + dy, lens)
    _put(img, 5, hy + 7, shine)
    _put(img, 11, hy + 7, shine)
    for x in (2, 3, 8, 9, 14, 15):
        _put(img, x, hy + 7, lens)
    if step is not None:  # half speed: the pet runs twice the frames of the clock
        characters.glint(lambda px, py, c: _put(img, px, py, c), [range(4, 8), range(10, 14)], hy + 7,
                         (step // 2) % 8, (3, hy + 6))


def _curled_sky(img, kind: str, is_day: bool, step: int, look=None) -> None:
    """The weather over the fox lying down, on the right: its letters z go up beside it."""
    sway = 1 if step % 8 in (2, 3, 4, 5) else 0
    tones = live.cloud_tones(kind, is_day)
    if kind == "partly":
        if is_day:
            live._sun_disk(img, 27, 4, step // 2, 2)
        else:
            moon.draw(img, 26, 4, 3.5, look)
        live.cloud(img, "small", 20 + sway, 6, tones)
    elif kind == "cloudy":
        live.cloud(img, "far", 25 - sway, 9, tones, 0.5)
        live.cloud(img, "small", 20 + sway, 1, tones)
    elif kind == "fog":
        live.cloud(img, "small", 20 + sway, 0, tones, 0.8)
        live.fog_bands(img, (8, 10, 12), 20, 32, step // 2, is_day)


def _st_symbol(mood: str, game, music: bool) -> bool:
    """Whether the standing pet shows a mood symbol (a heart, an X, a note...) in the gap between its head and tail.
    Not the song's notes, which keep under the cloud on their own, nor the sleepy z, which rises through it."""
    if music and mood not in MUSIC_SKIPS:
        return False
    return mood in ("love", "angry", "surprised", "chill") or (mood == "gaming" and game in ("play", "party"))


def _st_sky(img, kind: str, is_day: bool, step: int, look=None, symbol: bool = False) -> None:
    """The weather in the free corner over the standing fox's back, between its head and its tail. With a mood
    symbol under it, a cloud in front of the sun or the moon sits a pixel higher, off the symbol."""
    sway = 1 if step % 8 in (2, 3, 4, 5) else 0
    if kind in ("clear", "partly"):
        if is_day:
            live._sun_disk(img, 23, 2, step // 2, 2)
        else:
            live._moon_disk(img, 23, 2, look)
    if kind in ("partly", "cloudy", "fog"):
        tones = live.cloud_tones(kind, is_day)
        live.cloud(img, "mini", 16 + sway, (3 if symbol else 4) if kind == "partly" else 2, tones)
        if kind == "fog":
            live.fog_bands(img, (8, 10), 17, 24, step // 2, is_day)


def _st_beanie(img, hy, color=(230, 60, 80), dx: int = 0) -> None:
    cuff = live._dim(color, 0.75)
    for y, (a, b) in {3: (6, 11), 4: (5, 12), 5: (4, 13)}.items():
        for x in range(a, b + 1):
            _put(img, x + dx, hy + y, color if (x + y) % 4 else live._dim(color, 0.88))
    for x in range(3, 15):
        _put(img, x + dx, hy + 6, cuff)
    for x in (8, 9):
        _put(img, x + dx, hy + 2, (255, 255, 255))


def _st_scarf(img, dy, color=(60, 150, 255)) -> None:
    light = bigpet._mix(color, (255, 255, 255), 0.45)
    for y in (14, 15):
        for x in range(4, 14):
            _put(img, x, y + dy, light if x % 3 == 0 else color)
    for y in range(16, 20):
        for x in (11, 12):
            _put(img, x, y + dy, light if y % 3 == 0 else color)


def _st_headphones(img, hy, step, gamer: bool, music: bool = False) -> None:
    band = (130, 130, 150) if gamer else MUSIC_SET if music else (255, 255, 255)
    cup = (70, 70, 90) if gamer else MUSIC_SET if music else (255, 90, 140)
    for x in range(5, 13):
        _put(img, x, hy + 3, band)
    for y in (4, 5, 6):
        _put(img, 2 if y > 4 else 3, hy + y, band)
        _put(img, 15 if y > 4 else 14, hy + y, band)
    for x0 in (0, 16):
        for x in (x0, x0 + 1):
            for y in range(7, 11):
                _put(img, x, hy + y, cup)
    if music and not gamer:
        _put(img, 0, hy + 8, _music_light(step))
        _put(img, 17, hy + 8, _music_light(step))
    if gamer:
        light = _gamer_light(step, music)
        _put(img, 0, hy + 8, light)
        _put(img, 17, hy + 8, light)
        for x, y in ((2, 11), (3, 12), (4, 13)):
            _put(img, x, hy + y, band)
        _put(img, 5, hy + 13, light)


ST_PARTY_HAT = ("...WW...",
                "...WW...",
                "...VV...",
                "...PV...",
                "..VPPD..",
                "..VVPP..",
                ".PVVVPD.",
                ".PPVVVD.",
                "WWWWWWWW")


def _st_party_hat(img, hy) -> None:
    """A tall cone with slanted stripes between the ears; the pet stands lower at a party to make room for it."""
    colors = {"W": (255, 255, 255), "V": (150, 80, 240), "D": (105, 50, 185), "P": (255, 130, 205)}
    for y, row in enumerate(ST_PARTY_HAT):
        for x, ch in enumerate(row):
            if ch in colors:
                _put(img, 5 + x, hy - 3 + y, colors[ch])


def _st_headband(img, hy) -> None:
    for x in range(3, 15):
        _put(img, x, hy + 6, (235, 60, 70))
    for x, y in ((15, 6), (16, 7), (16, 8)):
        _put(img, x, hy + y, (235, 60, 70))


def _st_umbrella_shaft(img) -> None:
    """The shaft, drawn before the fox: it rises from behind its head, between the ears."""
    for y in range(3, 16):
        for x in (8, 9):
            _put(img, x, y, (170, 170, 185) if x == 8 else (130, 130, 145))


def _st_umbrella(img, color=(255, 90, 120)) -> None:
    """The canopy, centered over the head (columns 0-17, mirrored), and the puddle the fox stands in."""
    light = bigpet._mix(color, (255, 255, 255), 0.35)
    for y, (a, b) in {0: (4, 13), 1: (1, 16), 2: (0, 17)}.items():
        for x in range(a, b + 1):
            _put(img, x, y, light if (min(x, 17 - x) // 3) % 2 else color)
    for x in range(0, 18):
        if min(x, 17 - x) % 3 != 1:
            _put(img, x, 3, color)
    _put(img, 8, 0, (230, 230, 240))
    _put(img, 9, 0, (230, 230, 240))
    for x in range(1, 27):
        _put(img, x, 31, (70, 110, 190) if x % 5 else (120, 170, 240))


def _face_umbrella_shaft(img) -> None:
    for y in range(3, 20):  # hidden behind the fox's face, showing between its ears
        _put(img, 15, y, (170, 170, 185))
        _put(img, 16, y, (130, 130, 145))


def _face_umbrella(img, color=(255, 90, 120)) -> None:
    """A canopy centered over the fox's face (mirrored around the middle of the screen)."""
    light = bigpet._mix(color, (255, 255, 255), 0.35)
    for y, (a, b) in {0: (10, 21), 1: (5, 26), 2: (2, 29)}.items():
        for x in range(a, b + 1):
            _put(img, x, y, light if (min(x, 31 - x) // 4) % 2 else color)
    for x in range(1, 31):
        if min(x, 31 - x) % 4 != 1:
            _put(img, x, 3, color)
    _put(img, 15, 0, (230, 230, 240))
    _put(img, 16, 0, (230, 230, 240))


def _face_headphones(img, hy, step, gamer: bool, music: bool = False) -> None:
    """Headphones on the fox's diamond face: a band over the top of its head, behind the ears' bases, down the
    sides to cups beside the head (hy is the head's origin: the eyes are at hy + 9)."""
    band = (130, 130, 150) if gamer else MUSIC_SET if music else (255, 255, 255)
    cup = (70, 70, 90) if gamer else MUSIC_SET if music else (255, 90, 140)
    y0 = hy - 7  # the face's row 0
    for x in range(12, 20):  # over the top of the head, between the ears (it runs behind them)
        _put(img, x, y0 + 6, band)
    for x, y in ((3, 8), (28, 8)):  # out from behind the ears, down to the cups
        _put(img, x, y0 + y, band)
    for x0 in (0, 29):  # big cups, 3 wide and 7 tall, with a darker rim
        for x in range(x0, x0 + 3):
            for y in range(9, 16):
                rim = y in (9, 15) or x == (x0 if x0 == 0 else x0 + 2)
                _put(img, x, y0 + y, live._dim(cup, 0.7) if rim else cup)
    if music and not gamer:
        _put(img, 1, y0 + 12, _music_light(step))
        _put(img, 30, y0 + 12, _music_light(step))
    if gamer:
        light = _gamer_light(step, music)
        _put(img, 1, y0 + 12, light)
        _put(img, 30, y0 + 12, light)
        # the mic: from the left cup a short way down beside the cheek
        for x, y in ((0, 17), (0, 18), (1, 19), (2, 20)):
            _put(img, x, y0 + y, band)
        _put(img, 3, y0 + 21, light)
        _put(img, 4, y0 + 22, light)


def _st_laptop(img, dy, step) -> None:
    frame, screen = (90, 95, 110), (25, 40, 70)
    for y in range(23, 29):
        for x in range(24, 32):
            edge = y in (23, 28) or x in (24, 31)
            _put(img, x, y + dy, frame if edge else screen)
    for i, y in enumerate((24, 25, 26, 27)):  # lines of text, one typed at a time
        length = (3, 5, 2, 4)[i] if (step // 4) % 4 >= i else 0
        for x in range(26, 26 + length):
            _put(img, x, y + dy, (110, 210, 255) if i % 2 == 0 else (255, 200, 110))
    for x in range(23, 32):
        _put(img, x, 29 + dy, (175, 180, 195))
        _put(img, x, 30 + dy, (125, 130, 145))


def _st_mug(img, dy, step) -> None:
    white, red, coffee = (240, 240, 245), (230, 80, 80), (110, 60, 35)
    for y in range(26, 31):
        for x in range(25, 30):
            _put(img, x, y + dy, coffee if y == 26 else red if y == 28 else white)
    for y in (27, 28, 29):
        _put(img, 30, y + dy, white)
    t = step % 8
    for i, sx in enumerate((26, 28)):
        k = (t + i * 4) % 8
        _put(img, sx + (1 if (t + i) % 4 < 2 else 0), 24 - k // 2 + dy, _fade((200, 200, 210), 1 - k / 9))


def _st_book(img, dy) -> None:
    cover, page, line = (200, 80, 80), (250, 245, 230), (190, 185, 175)
    for y in range(26, 31):
        for x in range(22, 32):
            if y == 30 or x in (22, 31):
                _put(img, x, y + dy, cover)
            elif x == 27:
                _put(img, x, y + dy, (150, 60, 60))
            else:
                _put(img, x, y + dy, line if y % 2 == 1 and x not in (23, 26, 28, 30) else page)


def _st_controller(img, dy, step) -> None:
    body = (70, 70, 90)
    for y in range(28, 31):
        for x in range(22, 32):
            if (x, y) not in ((22, 28), (31, 28)):
                _put(img, x, y + dy, body)
    for x, y in ((24, 29), (25, 29), (24, 28)):
        _put(img, x, y + dy, (200, 200, 210))
    colors = ((255, 80, 80), (80, 200, 255), (120, 255, 120), (255, 220, 80))
    _put(img, 29, 28 + dy, colors[(step // 2) % 4])
    _put(img, 30, 29 + dy, colors[(step // 2 + 2) % 4])


def _st_dumbbell(img, dy) -> None:
    for x in range(24, 30):
        _put(img, x, 29 + dy, (170, 170, 185))
    for x0 in (22, 29):
        for x in (x0, x0 + 1):
            for y in range(27, 32):
                _put(img, x, y + dy, (60, 60, 75))


def _st_gaming_prop(img, device, dy, step) -> None:
    """The standing pet plays on the user's own machine when it is known, else on a controller."""
    if device == "laptop":
        _st_laptop(img, dy, step)
    elif device in devices.PROPS:  # on the ground in the right corner, its bottom on the last row
        rows = devices.PROPS[device][1]
        width = len(rows[0])
        devices.prop(img, device, 32 - width + width // 2, 32 - len(rows) + dy, step, small=True)
    else:
        _st_controller(img, dy, step)


def _gaming_prop(img, device, look, hy, dy, step) -> None:
    if device == "laptop":
        _laptop(img, look, hy, dy, step)
        return
    top = _prop_box(look, dy, hy) + (1 if look == "body" else 0)
    if not (device and devices.prop(img, device, 16, top, step)):
        _controller(img, look, hy, dy, step)


def _st_notes(img, hy, step) -> None:
    """Notes rising from the right cup into the gap before the tail, green and pink taking turns; they stop under
    the sky's cloud."""
    t = step % 8
    if t < 5:
        _glyph(img, ["011", "010", "110", "110"], 18 + t // 3, hy + 12 - t, MUSIC_NOTES[(step // 8) % 2])


def _standing_extras(img, mood, flags, game, step, hy, dy, holding, umbrella, eyes, device=None,
                     music=False, sky=False) -> None:
    if flags.get("glasses") and eyes not in ("sleep", "heart") and mood != "sleep" and not holding:
        _st_sunglasses(img, hy, step)
    if flags.get("beanie") and mood not in ("gaming", "chill", "party", "workout"):
        _st_beanie(img, hy)
    if flags.get("scarf"):
        _st_scarf(img, dy)
    if umbrella:
        _st_umbrella(img)
    if mood == "sad":
        _put(img, 5, hy + 9 + (step // 3) % 4, (110, 170, 255))
    if (flags.get("sweat") or mood == "workout" or game in ("sweat", "fire")) and mood != "sleep":
        y = hy + 4 + (step // 4) % 2  # down the side of the face, at the corner over the glasses' arm
        _put(img, 14, y, (200, 235, 255))
        _put(img, 14, y + 1, (120, 200, 255))
    if mood == "workout":
        _st_headband(img, hy)
        _st_dumbbell(img, dy)
    elif mood == "work":
        _st_laptop(img, dy, step)
    elif mood == "study":
        _st_book(img, dy)
    elif mood == "coffee":
        _st_mug(img, dy, step)
    if music and mood not in MUSIC_SKIPS:
        if mood != "gaming":  # playing, it keeps the gaming headset on, with the song's light
            _st_headphones(img, hy, step, gamer=False, music=True)
        _st_notes(img, hy, step)
    elif mood == "chill":
        _st_headphones(img, hy, step, gamer=False)
    if mood == "gaming":
        _st_headphones(img, hy, step, gamer=True, music=music)
        _st_gaming_prop(img, device, dy, step)
        if game == "fire":
            _flames(img, step)
    elif mood == "party":
        _st_party_hat(img, hy)
    if not umbrella:
        if not (music and mood not in MUSIC_SKIPS):  # the song's notes have that space
            # beside the head, in the free space over the back; under a cloud, the sun or the moon, a little lower, so
            # the symbol does not sit on them
            low = sky and _st_symbol(mood, game, music)
            _between(img, 7 if low else 9, 9 if low else 3, mood, step, game, hat=False)


EYES = {"happy": "happy", "play": "happy", "calm": "open", "sleepy": "half", "sleep": "sleep", "love": "heart",
        "angry": "angry", "sad": "sad", "surprised": "wide", "party": "happy", "gaming": "open", "work": "open",
        "coffee": "open", "study": "half", "chill": "sleep", "workout": "open"}
ROSY = {"happy", "play", "love", "party", "sleep", "chill", "coffee"}


def _mascot(img, mascot, look, breath) -> None:
    art = characters.sprite(characters.MASCOT, mascot=mascot).resize((32, 32), Image.Resampling.NEAREST)
    if look == "face":
        art = art.resize((24, 24), Image.Resampling.NEAREST)
        img.paste(art.convert("RGB"), (4, 8 + breath), art)
    else:
        img.paste(art.convert("RGB"), (0, breath), art)


def frames(options: dict, state: dict, mascot=None) -> tuple[list[Image.Image], list[int]]:
    o = clean(options)
    name, look = o["character"], o["look"]
    mood, period, weather_data, game = state["mood"], state["period"], state["weather"], state["game"]
    flags = characters.reaction(weather_data, None, bool((weather_data or {}).get("isDay", True))) \
        if weather_data else {}
    music = bool(state.get("music"))  # a song plays: headphones on and notes, unless the mood has its own look
    kind = (weather_data or {}).get("kind")
    holding = mood in ("work", "study", "coffee", "gaming", "workout")
    umbrella = flags.get("umbrella") and not holding
    own_picture = name == characters.MASCOT and mascot is not None
    stand = not own_picture and bigpet.standing(name if bigpet.spec_for(name) else "fox", look)
    # the fox's diamond face: things float higher (between its tall ears) and props sit under its pointed chin
    foxface = not own_picture and look == "face" and \
        (bigpet.spec_for(name) or bigpet.spec_for("fox")).get("kind") in ("fox", "wolf")
    low = 3 if foxface else 0
    if foxface and umbrella:
        dy = 4  # its ears would poke into the umbrella
    else:
        dy = (3 if stand else 4) if umbrella and look == "body" else 0
    if stand and mood == "party":
        dy = 3  # room for its hat
    sleeping = mood == "sleep"
    curl = sleeping and stand and not umbrella  # it lies down to sleep; under the umbrella it stays on its feet
    if curl:
        flags = {**flags, "scarf": False}  # its tail keeps the neck warm
    wet = kind in night.WET or bool(state.get("wet"))
    dry = sleeping and not wet
    lit = o["background"] == "scene" and period in ("morning", "afternoon")
    clear = dry and kind in (None, "clear") and not lit and not (kind and weather_data.get("isDay"))
    out = []
    for frame in range(night.FRAMES if dry else FRAMES):
        # a night with fireflies has more frames, for their flight; the sleeper breathes as slowly as ever
        late = frame * night.STEPS / night.FRAMES if dry else frame
        step = int(late) % FRAMES
        img = Image.new("RGB", (32, 32), (0, 0, 0))
        _background(img, o["background"], period, weather_data, step)
        if clear:
            night.sky(img, late, (26, 5) if curl else None, stars=o["background"] == "none" or period != "night",
                      look=state.get("moon"))
        if mood in ("calm", "sleepy") and period in ("evening", "night") and not wet:
            _fireflies(img, step)
        if mood == "party":
            _confetti(img, step)
        if kind in ("rain", "storm"):
            live._rain(img, step, kind == "storm", 0, 32, 0, 32)
        elif kind == "snow":
            live._snow(img, step, 0, 32, 0, 32)
        if kind == "storm" and step in (5, 6):
            live._bolt(img, 20 if stand else 2, 6)
        cloudy = curl and kind in ("partly", "cloudy", "fog")
        sky = stand and not (curl and clear) and o["background"] == "none" and \
            kind in ("clear", "partly", "cloudy", "fog") and not (mood == "sad" and kind != "clear")
        if cloudy and o["background"] == "none":
            _curled_sky(img, kind, bool(weather_data.get("isDay", True)), step, state.get("moon"))
        elif sky:
            _st_sky(img, kind, bool(weather_data.get("isDay", True)), step, state.get("moon"),
                    symbol=_st_symbol(mood, game, music))
        breath = 1 if step in BREATH else 0
        sway = (1 if step % 4 < 2 else 0) if mood == "play" or (music and mood == "gaming") \
            else (1 if step in (2, 3, 4, 5) else 0)
        eyes = EYES.get(mood, "open")
        if mood == "gaming":
            eyes = {"fire": "half", "sweat": "wide", "party": "happy"}.get(game, "open")
        if mood == "coffee" and step % 16 in (4, 5, 6, 7):
            eyes = "happy"
        if step in BLINK and eyes in ("open", "half", "wide"):
            eyes = "blink"
        if kind == "storm" and step in (5, 6) and eyes not in ("sleep",):
            eyes = "blink"  # it shuts its eyes while the lightning shows
        if stand and umbrella:
            _st_umbrella_shaft(img)
        if foxface and umbrella:
            _face_umbrella_shaft(img)
        shake = night.SHAKE.get(frame, 0) if dry else 0  # off my nose!
        if curl:
            spec = bigpet.spec_for(name) or bigpet.spec_for("fox")
            if dry:
                night.fireflies(img, frame, front=False)
            night.curled(img, spec.get("kind"), spec["palette"], breath, dry and frame in night.TWITCH,
                         dx=shake)
            if flags.get("beanie"):
                _st_beanie(img, night.CURLED_HEAD, dx=shake)
            night.zeds(img, late, 15 if cloudy else 17, 13)
            if dry:
                night.fireflies(img, frame, front=True)
                night.visitor(img, frame, night.CURLED_NOSE)
            out.append(img)
            continue
        if dry:
            night.fireflies(img, frame, front=False)
        before = img.copy() if shake else None
        if name == characters.MASCOT and mascot is not None:
            _mascot(img, mascot, look, breath)
            hx, hy = 4, (8 if look == "face" else 0) + breath
        else:
            hx, hy = bigpet.draw(img, name if bigpet.spec_for(name) else "fox", look, eyes, breath, sway, dy,
                                 rosy=mood in ROSY)
            if stand:
                _standing_extras(img, mood, flags, game, step, hy, dy, holding, umbrella, eyes, state.get("device"),
                                 music, sky=sky and not cloudy)
                out.append(img)
                continue
            if flags.get("glasses") and eyes not in ("sleep", "heart") and mood != "sleep" and not holding:
                _sunglasses(img, hx, hy, step)
            if flags.get("beanie") and mood not in ("gaming", "chill", "party"):
                _face_beanie(img, hy) if foxface else _beanie(img, hx, hy)
            if flags.get("scarf"):
                head = None
                if look == "face":
                    head = Image.new("RGB", (32, 32), (0, 0, 0))
                    bigpet.draw(head, name if bigpet.spec_for(name) else "fox", look, "open", breath, sway, dy)
                _scarf(img, look, hx, hy, dy, head=head)
        if umbrella:
            _face_umbrella(img) if foxface else _umbrella(img)
        if mood == "sad":
            _tear(img, hx, hy, step)
        if (flags.get("sweat") or mood == "workout" or game in ("sweat", "fire")) and mood != "sleep":
            _sweat(img, hx, hy, step)
        if mood == "workout":
            _headband(img, hx, hy)
            _dumbbell(img, look, hy + low, dy)
        elif mood == "work":
            _laptop(img, look, hy + low, dy, step)
        elif mood == "study":
            _book(img, look, hy + low, dy)
        elif mood == "coffee":
            _mug(img, look, hy + low, dy, step)
        elif mood == "chill" and not music:
            (_face_headphones(img, hy, step, gamer=False) if foxface else _headphones(img, hx, hy, step, gamer=False))
        elif mood == "gaming":
            (_face_headphones(img, hy, step, gamer=True, music=music) if foxface
             else _headphones(img, hx, hy, step, gamer=True, music=music))
            _gaming_prop(img, state.get("device"), look, hy + low, dy, step)
            if game == "fire":
                _flames(img, step)
        if music and mood not in MUSIC_SKIPS and mood != "gaming":  # with whatever it holds, it listens along
            (_face_headphones(img, hy, step, gamer=False, music=True) if foxface
             else _headphones(img, hx, hy, step, gamer=False, music=True))
        if not umbrella:
            hat = flags.get("beanie") and mood not in ("gaming", "chill", "party") and not own_picture
            if hat and look == "face" and not foxface:
                _between(img, hx, hy - 3, mood, step, game, music=music)  # over the pompom
            elif hat:
                if mood not in ("happy", "sad"):  # the hat has the place between the ears: in the corner beside them
                    _between(img, 18, 2 if foxface else 0, mood, step, game, music=music)
            else:
                _between(img, hx, 2 if foxface else hy, mood, step, game, music=music)
        if shake and not own_picture:
            night.nudge(img, before, shake, 32 if look == "face" else hy + 16)
        if dry:
            night.fireflies(img, frame, front=True)
            if not own_picture:
                night.visitor(img, frame, (hx + 11, hy + (17 if foxface else 13)))
        out.append(img)
    return out, [night.FRAME_MS if dry else FRAME_MS] * len(out)
