"""
The virtual pet screen: only the character, moving and reacting, no text at all.

What it does comes from one of four sources: the time of day (wakes up in the morning, plays in the afternoon, calms
down in the evening, sleeps late at night), the weather (dresses for it, with the rain or the snow falling around),
a mood the user picks, or all of them together (automatic). While a game runs it can put on a headset and play
along, reacting to the FPS and the PC's heat like the gamer screen does.

Everything is drawn at the real 32x32: the character is 16x16 and moves around the screen.
"""
from __future__ import annotations

import datetime as dt
import math
import random

from PIL import Image

from . import characters, live

SOURCES = ("auto", "time", "weather", "mood")
PERIODS = ("now", "morning", "afternoon", "evening", "night")
WEATHERS = ("now", "clear", "hot", "cloudy", "rain", "storm", "snow", "cold")
MOODS = ("happy", "play", "calm", "sleepy", "sleep", "love", "angry", "sad", "surprised", "party", "gaming")
BACKGROUNDS = ("none", "ground", "scene")
DEFAULT = {"character": "fox", "source": "auto", "period": "now", "weather": "now", "mood": "happy",
           "background": "none", "game": True}
FAKE_WEATHER = {
    "clear": {"temp": 25, "kind": "clear"}, "hot": {"temp": 34, "feels": 37, "kind": "clear"},
    "cloudy": {"temp": 20, "kind": "cloudy"}, "rain": {"temp": 19, "kind": "rain"},
    "storm": {"temp": 21, "kind": "storm"}, "snow": {"temp": -2, "kind": "snow"},
    "cold": {"temp": 5, "kind": "cloudy"},
}
FRAMES = 16


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options or {})}
    return {"character": characters.clean(o.get("character")),
            "source": o["source"] if o.get("source") in SOURCES else "auto",
            "period": o["period"] if o.get("period") in PERIODS else "now",
            "weather": o["weather"] if o.get("weather") in WEATHERS else "now",
            "mood": o["mood"] if o.get("mood") in MOODS else "happy",
            "background": o["background"] if o.get("background") in BACKGROUNDS else "none",
            "game": bool(o.get("game", True))}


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


def resolve(options: dict, now: dt.datetime, real_weather: dict | None, game_mood: str | None) -> dict:
    """
    What the pet does right now: {"mood", "period", "weather" (dict or None), "game" (gamer mood or None)}.
    game_mood is the gamer screen's mood (play, sweat, fire, party) while a game runs, else None.
    """
    o = clean(options)
    period = period_of(now.hour)
    weather_data = None
    if o["source"] == "time":
        period = period if o["period"] == "now" else o["period"]
        mood = PERIOD_MOOD[period]
        if o["period"] == "now" and period == "evening" and now.hour >= 21:
            mood = "sleepy"
    elif o["source"] == "weather":
        if o["weather"] == "now":
            weather_data = real_weather or FAKE_WEATHER["clear"]
        else:
            weather_data = {**FAKE_WEATHER[o["weather"]], "isDay": True}
        mood = WEATHER_MOOD.get(weather_data.get("kind"), "calm")
        if o["weather"] == "cold" or weather_data.get("temp", 20) <= 8:
            mood = "calm"
    elif o["source"] == "mood":
        mood = o["mood"]
    else:  # automatic: the hour sets the mood, the real weather dresses it
        mood = PERIOD_MOOD[period]
        if period == "evening" and now.hour >= 21:
            mood = "sleepy"
        weather_data = real_weather
        if weather_data and weather_data.get("kind") == "storm" and mood != "sleep":
            mood = "surprised"
    game = None
    if game_mood and (o["game"] or mood == "gaming"):
        mood, game = "gaming", game_mood
    elif mood == "gaming":
        game = "play"
    if weather_data and "isDay" not in weather_data:
        weather_data = {**weather_data, "isDay": period not in ("night",) and not (period == "evening" and now.hour >= 19)}
    return {"mood": mood, "period": period, "weather": weather_data, "game": game}


def key(options: dict, state: dict) -> str:
    w = state["weather"] or {}
    return f"{sorted(clean(options).items())}:{state['mood']}:{state['period']}:{state['game']}:" \
           f"{w.get('kind')}:{w.get('temp')}:{w.get('isDay')}"


# ---------- little drawing helpers ----------

_put = live._put


def _glyph(img, rows, x, y, color) -> None:
    for ry, row in enumerate(rows):
        for rx, bit in enumerate(row):
            if bit == "1":
                _put(img, x + rx, y + ry, color)


HEART = ["01010", "11111", "11111", "01110", "00100"]
SMALL_HEART = ["101", "111", "010"]
BANG = ["1", "1", "1", "0", "1"]
ANGER = ["1001", "0110", "0110", "1001"]
NOTE = ["0011", "0010", "0010", "1110", "1100"]


def _eyes(img, name: str, x: int, y: int, mode: str) -> None:
    """Redraws the character's eyes: open, closed, happy (^ ^), half, angry, heart, wide (with a shine)."""
    info = characters.info(name)
    if not info["eyes"] or mode == "open":
        return
    spec = characters.spec_of(name)
    skin = spec["colors"][spec["skin"]]
    eye = spec["colors"][spec["eye"]]
    row, left, right = info["eyes"]
    for side, x0 in ((-1, left), (1, right)):
        ex, ey = x + x0, y + row

        def skin_at(px, py):
            if not (0 <= px < 32 and 0 <= py < 32):
                return False
            return img.getpixel((px, py))[:3] == tuple(skin)

        if mode == "wide":
            _put(img, ex, ey, (255, 255, 255))
            continue
        if mode == "heart":
            for dx in (0, 1):
                for dy in (0, 1):
                    _put(img, ex + dx, ey + dy, (255, 70, 140))
            _put(img, ex, ey, (255, 190, 220))
            continue
        for dx in (0, 1):
            for dy in (0, 1):
                _put(img, ex + dx, ey + dy, skin)
        if mode == "closed":
            for dx in (-1, 0, 1, 2):
                if dx in (0, 1) or skin_at(ex + dx, ey + 1):
                    _put(img, ex + dx, ey + 1, eye)
        elif mode == "happy":
            _put(img, ex, ey, eye)
            _put(img, ex + 1, ey, eye)
            for dx in (-1, 2):
                if skin_at(ex + dx, ey + 1):
                    _put(img, ex + dx, ey + 1, eye)
        elif mode == "half":
            _put(img, ex, ey + 1, eye)
            _put(img, ex + 1, ey + 1, eye)
        elif mode == "angry":
            _put(img, ex, ey + 1, eye)
            _put(img, ex + 1, ey + 1, eye)
            inner, outer = (ex + 1, ex) if side < 0 else (ex, ex + 1)
            _put(img, inner, ey, eye)  # the brow slants down toward the nose
            if skin_at(outer, ey - 1):
                _put(img, outer, ey - 1, eye)


def _headset(img, name: str, x: int, y: int, step: int) -> None:
    info = characters.info(name)
    top = info["hat"]
    row = info["eyes"][0] if info["eyes"] else 7
    band, cup, light = (130, 130, 150), (70, 70, 90), (90, 230, 255) if step % 4 < 2 else (60, 160, 255)
    for bx in range(2, 14):
        _put(img, x + bx, y + top - 2 + (0 if 4 <= bx <= 11 else 1), band)
    for cx in (0, 15):
        for dy in range(-1, 3):
            _put(img, x + cx, y + row + dy, cup)
        _put(img, x + cx, y + row, light)
    for i in range(4):  # the microphone, from the left cup toward the mouth
        _put(img, x + 1 + i, y + row + 3 + i // 2, band)
    _put(img, x + 5, y + row + 5, light)


def _controller(img, x: int, y: int, step: int) -> None:
    body = (70, 70, 90)
    for dx in range(3, 13):
        _put(img, x + dx, y, body)
        _put(img, x + dx, y + 1, body)
    for dx in (2, 13):
        _put(img, x + dx, y + 1, body)
        _put(img, x + dx, y + 2, body)
    _put(img, x + 4, y, (200, 200, 210))  # the d-pad
    colors = ((255, 80, 80), (80, 200, 255), (120, 255, 120), (255, 220, 80))
    _put(img, x + 11, y, colors[step % 4])
    _put(img, x + 10, y + 1, colors[(step + 2) % 4])


def _flames(img, x: int, y: int, step: int) -> None:
    rnd = random.Random(step)
    for fx in (0, 1, 14, 15, 3, 12):
        height = rnd.randint(2, 4)
        for k in range(height):
            color = (255, 220, 60) if k == 0 else (255, 120, 30) if k == 1 else (220, 40, 30)
            _put(img, x + fx, y + 9 - k - (1 if fx in (3, 12) else 0) - (3 if fx in (3, 12) else 0), color)


def _rising(img, glyph, color, x0: int, y0: int, step: int, span: int = 8, phase: int = 0) -> None:
    """A little thing that floats up from (x0, y0) and fades, looping every span frames."""
    t = (step + phase) % span
    fade = 1.0 - t / (span + 2)
    sway = round(math.sin((step + phase) * 0.9))
    _glyph(img, glyph, x0 + sway, y0 - t, tuple(round(c * fade) for c in color))


def _confetti(img, step: int) -> None:
    rnd = random.Random(7)
    colors = ((255, 90, 120), (255, 220, 70), (90, 220, 255), (150, 255, 120), (200, 120, 255))
    for i in range(14):
        x = rnd.randrange(32)
        y = (rnd.randrange(32) + step * 2) % 32
        _put(img, x + (1 if (step + i) % 4 < 2 else 0), y, colors[i % len(colors)])


def _fireflies(img, step: int) -> None:
    rnd = random.Random(3)
    for i in range(6):
        bx, by = rnd.randrange(2, 30), rnd.randrange(2, 22)
        x = bx + round(math.sin((step + i * 3) * math.pi / 8) * 2)
        y = by + round(math.cos((step + i * 5) * math.pi / 8))
        glow = 1.0 if (step + i * 3) % 8 < 4 else 0.35
        _put(img, x, y, tuple(round(c * glow) for c in (200, 255, 90)))


def _ball(img, left: bool, ground: int, step: int) -> None:
    """A ball bouncing on the side the pet is not on."""
    t = (step % 8) / 8
    bx = (1 if left else 25) + round(t * 5)
    by = ground - 2 - round(math.sin(t * math.pi) * 9)
    for dy, row in enumerate(("RWR", "WRW", "RWR")):
        for dx, ch in enumerate(row):
            _put(img, bx + dx, by + dy - 1, (255, 80, 80) if ch == "R" else (255, 255, 255))


def _rain_cloud(img, x: int, y: int, step: int) -> None:
    """The sad pet's own tiny cloud, raining just on it."""
    gray = (120, 125, 145)
    for dx in range(4, 12):
        _put(img, x + dx, y, gray)
    for dx in range(5, 11):
        _put(img, x + dx, y - 1, gray)
    for dx in (6, 7, 9):
        _put(img, x + dx, y - 2, gray)
    for i, dx in enumerate((5, 8, 10)):
        _put(img, x + dx, y + 1 + (step + i * 2) % 4, (110, 170, 255))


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
    if kind in ("ground", "scene") and sky_kind in (None, "clear", "partly") and period != "night":
        if period == "evening":
            live._moon_disk(img, 27, 5)
        else:
            live._sun_disk(img, 27, 5, step, 2)


def frames(options: dict, state: dict, mascot=None) -> tuple[list[Image.Image], list[int]]:
    o = clean(options)
    name = o["character"]
    mood, period, weather_data, game = state["mood"], state["period"], state["weather"], state["game"]
    flags = characters.reaction(weather_data, None, bool((weather_data or {}).get("isDay", True))) if weather_data \
        else characters.reaction(None, None)
    kind = (weather_data or {}).get("kind")
    grounded = o["background"] in ("ground", "scene")
    base_y = 13 if grounded else 9
    ground = 28 if grounded else 25
    out, durations = [], []
    slow = mood in ("sleep", "sleepy", "calm")
    for step in range(FRAMES):
        img = Image.new("RGB", (32, 32), (0, 0, 0))
        _background(img, o["background"], period, weather_data, step)
        if mood == "calm" and period in ("evening", "night"):
            _fireflies(img, step)
        x, y, eyes = 8, base_y, "open"
        blink = step in (11,)
        if mood == "happy":
            hop = (0, 0, 1, 2, 3, 2, 1, 0)[step % 8] if step < 8 else 0
            y -= hop
            eyes = "happy" if hop or step >= 12 else "open"
        elif mood == "play":
            x = 8 + round(math.sin(step * math.pi * 2 / FRAMES) * 5)
            y -= 1 if step % 2 else 0
            eyes = "happy" if step % 8 in (3, 4) else "open"
        elif mood == "calm":
            y += 1 if step % 8 >= 4 else 0
            x += (-1, 0, 1, 0)[step // 4 % 4] if step % 4 == 0 else 0
        elif mood == "sleepy":
            y += 1
            x += round(math.sin(step * math.pi / 8))
            eyes = "closed" if 6 <= step <= 9 else "half"
        elif mood == "sleep":
            y += 2 if step % 8 < 4 else 1
            eyes = "closed"
            flags = {**flags, "sleep": True, "glasses": False, "sweat": False}
        elif mood == "love":
            y -= 1 if step % 4 < 2 else 0
            eyes = "heart"
        elif mood == "angry":
            x += (1, -1)[step % 2] if step % 8 < 4 else 0
            eyes = "angry"
        elif mood == "sad":
            y += 1
            eyes = "half" if step % 8 < 6 else "closed"
        elif mood == "surprised":
            y -= (0, 3, 2, 1)[step] if step < 4 else 0
            eyes = "wide"
        elif mood == "party":
            y -= (0, 2, 3, 2, 0, 0, 1, 0)[step % 8]
            eyes = "happy"
        elif mood == "gaming":
            eyes = {"fire": "half", "sweat": "wide", "party": "happy"}.get(game, "half")
            y -= 1 if step % 4 == 0 else 0
            flags = {**flags, "glasses": False, "umbrella": False}
        if blink and eyes in ("open", "wide", "half"):
            eyes = "closed"
        shiver = flags.get("shiver")
        if shiver and step % 2:
            x += 1
        characters.place(img, name, x, y, False, mascot)
        _eyes(img, name, x, y, eyes)
        if flags.get("glasses") and mood not in ("sleep",):
            characters.sunglasses(img, name, x, y)
        if flags.get("beanie"):
            characters.beanie(img, name, x, y)
        if flags.get("scarf"):
            characters.scarf(img, name, x, y, step)
        if flags.get("sweat") and mood != "sleep":
            characters.sweat(img, x, y, step)
        if flags.get("umbrella"):
            characters.umbrella(img, x, y)
        # what floats around it
        if mood == "sleep" or (mood == "sleepy" and step >= 8):
            characters.sleeping(img, x, y, step)
        if mood == "happy" and period == "morning" and o["background"] == "none":
            live._sun_disk(img, 27, 4, step, 2)
        if mood == "love":
            _rising(img, HEART, (255, 80, 140), 24, 12, step, 10)
            _rising(img, SMALL_HEART, (255, 140, 190), 3, 10, step, 10, phase=5)
        if mood == "angry":
            if step % 4 < 2:
                _glyph(img, ANGER, x + 13, y - 1, (255, 60, 60))
            for i, px in enumerate((x + 3, x + 12)):
                _put(img, px, y - 1 - (step + i) % 3, (170, 170, 180))
        if mood == "sad":
            _rain_cloud(img, x, y - 3, step)
            info = characters.info(name)
            if info["eyes"]:
                row, left, _ = info["eyes"]
                _put(img, x + left, y + row + 2 + step % 4, (110, 170, 255))
        if mood == "surprised":
            _glyph(img, BANG, x + 15, y - 6, (255, 230, 70))
        if mood == "party":
            _confetti(img, step)
            characters.sparkles(img, x, y, step)
        if mood == "play":
            _ball(img, x >= 8, ground, step)
        if mood == "happy" and step % 8 in (3, 4):
            characters.sparkles(img, x, y, step)
        if mood == "gaming":
            _headset(img, name, x, y, step)
            _controller(img, x, y + 15, step)
            if game == "fire":
                _flames(img, x, y, step)
                characters.sweat(img, x, y, step)
            elif game == "sweat":
                characters.sweat(img, x, y, step)
            elif game == "party":
                characters.sparkles(img, x, y, step)
            else:
                _rising(img, NOTE, (120, 200, 255), 26, 10, step, 12)
        # weather in front of it
        if kind in ("rain", "storm"):
            live._rain(img, step, kind == "storm", 0, 32, 0, ground)
        elif kind == "snow":
            live._snow(img, step, 0, 32, 0, ground)
        if kind == "storm" and step in (5, 6):
            live._bolt(img, 25, 3)
        out.append(img)
        durations.append(260 if slow else 160)
    return out, durations
