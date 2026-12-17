"""
Ready-made animations for the library's Models gallery: the fox's face as emoji (drawn by the pet screen) and
little looping scenes, all original and drawn here at 32x32. Each model is a list of RGB frames and their durations;
add_model turns one into a GIF in the library.
"""
from __future__ import annotations

import base64
import datetime as dt
import functools
import math
import random

from PIL import Image

from . import couple, live, samples

S = 32


def _canvas(color=(0, 0, 0)) -> Image.Image:
    return Image.new("RGB", (S, S), color)


def _put(img, x, y, color) -> None:
    if 0 <= x < S and 0 <= y < S:
        img.putpixel((int(x), int(y)), tuple(int(max(0, min(255, c))) for c in color))


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _gradient(img, top, bottom, y0=0, y1=S) -> None:
    for y in range(y0, y1):
        c = _mix(top, bottom, (y - y0) / max(1, y1 - y0 - 1))
        for x in range(S):
            _put(img, x, y, c)


def _hsv(h, s, v):
    import colorsys
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h % 1.0, s, v))


# ---------- the fox's face as emoji ----------

EMOJI = (
    ("happy", None, "Raposa feliz"), ("love", None, "Raposa apaixonada"), ("sleep", None, "Raposa dormindo"),
    ("angry", None, "Raposa brava"), ("sad", None, "Raposa triste"), ("surprised", None, "Raposa surpresa"),
    ("party", None, "Raposa em festa"), ("gaming", None, "Raposa gamer"), ("coffee", None, "Raposa com café"),
    ("chill", None, "Raposa relaxando"), ("calm", "snow", "Raposa no frio"), ("calm", "rain", "Raposa na chuva"),
)


def _fox(mood: str, weather_kind: str | None, character: str = "fox", look: str = "face"):
    from . import pet
    weather = {**pet.FAKE_WEATHER[weather_kind], "isDay": True} if weather_kind else None
    state = pet.resolve({"source": "mood", "mood": mood, "dress": True}, dt.datetime(2026, 1, 1, 14), weather,
                        "play" if mood == "gaming" else None)
    return pet.frames({"character": character, "look": look}, state)


# ---------- the gray wolf standing, and with the fox ----------

WOLF = (
    ("happy", None, "Lobo feliz"), ("love", None, "Lobo apaixonado"), ("party", None, "Lobo em festa"),
    ("gaming", None, "Lobo gamer"), ("coffee", None, "Lobo com café"), ("work", None, "Lobo trabalhando"),
    ("sleep", None, "Lobo dormindo"), ("calm", "snow", "Lobo no frio"), ("calm", "rain", "Lobo na chuva"),
)


def _wolf_head():
    """The 16x16 head in the middle, blinking now and then."""
    from . import characters
    frames = []
    for blink in (False, False, False, True):
        img = _canvas()
        characters.place(img, "wolf", 8, 8, blink=blink)
        frames.append(img)
    return frames, [700, 700, 700, 160]


def _wolf_dance(scene: str):
    from . import dance
    options = {"scene": scene, "character": "fox" if scene == "band" else "wolf", "friend": "wolf",
               "theme": "neon" if scene == "band" else "ice"}
    return dance.rhythm_frames(options, 120, 3)


WOLF_EXTRAS = (
    ("wolf-head", "Lobinho", _wolf_head), ("wolf-duo", "Lobo e raposa dançando", lambda: _wolf_dance("band")),
    ("wolf-dj", "Lobo DJ", lambda: _wolf_dance("dj")),
)


# ---------- scenes ----------

def campfire():
    frames = []
    logs = (95, 55, 30)
    for t in range(16):
        img = _canvas((8, 6, 14))
        rnd = random.Random(t)
        heat = [[0.0] * S for _ in range(S)]
        for x in range(10, 22):  # the fire's base, flickering
            heat[26][x] = 0.75 + 0.25 * rnd.random()
        for y in range(25, 5, -1):
            for x in range(S):
                below = heat[y + 1][x - 1:x + 2] if 0 < x < S - 1 else [heat[y + 1][x]]
                drift = rnd.choice((-1, 0, 0, 1))
                src = heat[y + 1][min(S - 1, max(0, x + drift))]
                heat[y][x] = max(0.0, (src * 0.6 + sum(below) / len(below) * 0.4) - rnd.random() * 0.09)
        for y in range(S):
            for x in range(S):
                h = heat[y][x]
                if h > 0.12:
                    c = (255, 240, 170) if h > 0.75 else (255, 190, 50) if h > 0.5 else (240, 100, 25) if h > 0.3 \
                        else (150, 35, 20)
                    _put(img, x, y, c)
        for i in range(12):  # two crossed logs
            _put(img, 9 + i, 27 + i // 6, logs)
            _put(img, 9 + i, 28 + i // 6, (70, 40, 22))
            _put(img, 22 - i, 27 + i // 6, logs)
            _put(img, 22 - i, 28 + i // 6, (70, 40, 22))
        if t % 4 < 2:  # a spark
            _put(img, 14 + t % 5, 6 - t % 3, (255, 210, 120))
        frames.append(img)
    return frames, [90] * len(frames)


def rain():
    frames = []
    rnd = random.Random(5)
    drops = [(rnd.randrange(S), rnd.randrange(S)) for _ in range(26)]
    for t in range(16):
        img = _canvas()
        _gradient(img, (30, 40, 70), (60, 70, 100))
        sway = 1 if 4 <= t < 12 else 0
        for x in (-8, 3, 14, 25):  # clouds from side to side, a farther row behind the near one
            live.cloud(img, "small", x - sway, 0, live.CLOUD_TONES["wet night"], 0.8)
        for x, y in ((-5, 2), (19, 1)):
            live.cloud(img, "big", x + sway, y, live.CLOUD_TONES["rain"])
        for x0, y0 in drops:
            y = (y0 + t * 2) % 32 + 6  # one full track per loop; rows past the ground are not drawn
            x = (x0 - (y - 6) // 6) % S
            _put(img, x, y, (140, 190, 255))
            _put(img, x, y - 1, (90, 130, 200))
        for x in range(S):  # the ground and a puddle
            _put(img, x, 31, (40, 60, 50))
        for i, x0 in enumerate((6, 20)):
            r = (t + i * 8) % 16 // 4
            if r:
                _put(img, x0 - r, 30, (150, 200, 255))
                _put(img, x0 + r, 30, (150, 200, 255))
        frames.append(img)
    return frames, [90] * len(frames)


def stars():
    frames = []
    rnd = random.Random(2)
    points = [(rnd.randrange(S), rnd.randrange(26), rnd.random() * 6.28) for _ in range(30)]
    for t in range(24):
        img = _canvas()
        _gradient(img, (5, 6, 25), (30, 25, 70))
        for x, y, phase in points:
            v = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * math.pi / 6 + phase))
            _put(img, x, y, (255 * v, 250 * v, 220 * v))
        for y in range(4, 11):  # a crescent moon
            for x in range(21, 28):
                if (x - 24) ** 2 + (y - 7) ** 2 <= 10 and (x - 26) ** 2 + (y - 6) ** 2 > 7:
                    _put(img, x, y, (255, 240, 190))
        if 8 <= t < 16:  # a shooting star
            k = t - 8
            for i in range(4):
                _put(img, 2 + k * 3 - i, 3 + k - i // 2, _mix((255, 255, 255), (40, 40, 90), i / 4))
        for x in range(S):  # hills
            h = 28 + round(2 * math.sin(x / 5))
            for y in range(h, S):
                _put(img, x, y, (15, 25, 30))
        frames.append(img)
    return frames, [110] * len(frames)


def fireworks():
    frames = []
    shows = ((9, 9, 0, 0.0), (23, 7, 8, 0.33), (16, 13, 16, 0.62))
    for t in range(24):
        img = _canvas((4, 4, 16))
        for cx, cy, start, hue in shows:
            k = (t - start) % 24
            if k < 5:  # the rocket going up
                _put(img, cx, 31 - (31 - cy) * k / 5, (255, 220, 160))
            elif k < 14:
                r = (k - 5) * 1.3
                fade = 1 - (k - 5) / 9
                for i in range(12):
                    a = i * math.pi / 6
                    color = _hsv(hue + (i % 2) * 0.08, 0.7, 1.0)
                    _put(img, cx + math.cos(a) * r, cy + math.sin(a) * r + (k - 5) * 0.2,
                         tuple(c * fade for c in color))
                    if r > 2:
                        _put(img, cx + math.cos(a) * (r - 1.5), cy + math.sin(a) * (r - 1.5),
                             tuple(c * fade * 0.5 for c in color))
        for x in range(S):
            _put(img, x, 31, (20, 20, 30))
        frames.append(img)
    return frames, [90] * len(frames)


def sea():
    frames = []
    for t in range(16):
        img = _canvas()
        _gradient(img, (255, 150, 90), (255, 210, 150), 0, 16)
        for y in range(6, 11):  # the sun on the horizon
            for x in range(11, 21):
                if (x - 15.5) ** 2 + (y - 13) ** 2 <= 22:
                    _put(img, x, y, (255, 240, 170))
        for y in range(16, S):
            for x in range(S):
                wave = math.sin(x / 3 + t * math.pi / 8 + y * 0.6)
                c = _mix((40, 110, 190), (20, 60, 130), (y - 16) / 16)
                if wave > 0.82:
                    c = (210, 235, 255)
                elif abs(x - 15.5) < 4 - (y - 16) / 5 and (x + y + t) % 3 == 0:
                    c = (255, 200, 120)  # the sun's glitter on the water
                _put(img, x, y, c)
        frames.append(img)
    return frames, [110] * len(frames)


def aquarium():
    frames = []
    for t in range(48):
        img = _canvas()
        _gradient(img, (30, 120, 190), (10, 50, 110), 0, 28)
        for x in range(S):
            for y in range(28, S):
                _put(img, x, y, (220, 190, 120) if (x + y) % 3 else (195, 165, 100))
        for x0 in (4, 26):  # seaweed swaying
            for y in range(14, 29):
                sway = round(math.sin(t * math.pi / 8 + y / 3) * (28 - y) / 10)
                _put(img, x0 + sway, y, (50, 170, 80))
        fx = t - 8  # the fish swimming across, one track per loop
        fy = 14 + round(math.sin(t * math.pi / 8) * 2)
        for dx in range(6):
            for dy in range(-2, 3):
                if abs(dy) <= 2 - abs(dx - 2.5) / 2:
                    _put(img, fx + dx, fy + dy, (255, 140, 40))
        for dy in (-2, -1, 0, 1, 2):
            if abs(dy) >= 1:
                _put(img, fx - 1, fy + dy, (255, 110, 30))
        _put(img, fx + 4, fy - 1, (20, 20, 30))
        for i, (bx, by) in enumerate(((10, 0), (20, 6), (15, 12))):  # bubbles
            y = 27 - (t + by) % 24
            _put(img, bx + (y // 4) % 2, y, (190, 230, 255))
        frames.append(img)
    return frames, [100] * len(frames)


def equalizer():
    frames = []
    for t in range(16):
        img = _canvas((6, 6, 12))
        for i in range(8):
            level = 0.5 + 0.25 * math.sin(t * math.pi / 4 + i * 1.3) + 0.2 * math.sin(t * math.pi / 2 + i * 2.1)
            height = max(2, round(level * 28))
            x0 = 1 + i * 4
            for k in range(height):
                y = 30 - k
                c = (60, 220, 120) if k < 14 else (255, 210, 60) if k < 22 else (255, 70, 70)
                for x in (x0, x0 + 1, x0 + 2):
                    _put(img, x, y, c if k % 2 == 0 else _mix(c, (0, 0, 0), 0.25))
        frames.append(img)
    return frames, [100] * len(frames)


def lava_lamp():
    frames = []
    for t in range(24):
        img = _canvas((10, 4, 20))
        a = t * math.pi * 2 / 24
        blobs = ((16 + 3 * math.sin(a), 20 - 9 * math.sin(a), 4.0), (15 - 2 * math.cos(a), 12 + 8 * math.cos(a), 3.5),
                 (17, 26 + math.sin(2 * a), 5.0))
        for y in range(3, 30):
            half = 6 + (y - 3) / 9
            for x in range(S):
                if abs(x - 15.5) > half:
                    continue
                field = sum(r * r / ((x - bx) ** 2 + (y - by) ** 2 + 0.1) for bx, by, r in blobs)
                c = (255, 90, 60) if field > 1.6 else (255, 150, 90) if field > 1.1 else (70, 20, 90)
                _put(img, x, y, c)
        for y in (0, 1, 2, 30, 31):
            for x in range(9, 23):
                _put(img, x, y, (170, 170, 185))
        frames.append(img)
    return frames, [110] * len(frames)


def rainbow():
    frames = []
    colors = ((255, 70, 70), (255, 150, 50), (255, 230, 70), (90, 210, 90), (70, 150, 255), (150, 90, 230))
    for t in range(12):
        img = _canvas()
        _gradient(img, (110, 190, 255), (190, 230, 255))
        for y in range(S):
            for x in range(S):
                d = math.hypot(x - 15.5, y - 27)
                band = int(19 - d)
                if 0 <= band < 6:
                    c = colors[band]
                    if (x + t) % 12 == 0:
                        c = _mix(c, (255, 255, 255), 0.6)  # a shine running along it
                    _put(img, x, y, c)
        sway = 1 if 3 <= t < 9 else 0
        for x in (-1 + sway, 21 - sway):  # clouds at its feet
            live.cloud(img, "small", x, 25, live.CLOUD_TONES["day"])
        sx, sy = ((8, 6), (24, 4), (16, 2))[t // 4]
        for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            _put(img, sx + dx, sy + dy, (255, 255, 230))
        frames.append(img)
    return frames, [120] * len(frames)


def code_rain():
    frames = []
    rnd = random.Random(9)
    loop = 48  # frames, and the length of every stream's track (the screen plus room for the longest tail)
    streams = [(x, rnd.randrange(loop), rnd.choice((1, 2)), rnd.randrange(6, 14)) for x in range(0, S, 2)]
    for t in range(loop):
        img = _canvas()
        for x, start, speed, length in streams:
            head = (start + t * speed) % loop
            for k in range(length):
                y = head - k
                glyph = random.Random(x * 97 + y * 13 + t // 4).random() > 0.3
                if glyph:
                    c = (210, 255, 210) if k == 0 else _mix((60, 230, 100), (0, 40, 10), k / length)
                    _put(img, x, y, c)
        frames.append(img)
    return frames, [80] * len(frames)


def snow():
    frames = []
    rnd = random.Random(4)
    flakes = [(rnd.randrange(S), rnd.randrange(S), rnd.random() * 6.28) for _ in range(30)]
    for t in range(16):
        img = _canvas()
        _gradient(img, (20, 30, 60), (60, 80, 120))
        for x in range(S):  # snowy hills
            h = 25 + round(2 * math.sin(x / 6 + 1))
            for y in range(h, S):
                _put(img, x, y, (235, 240, 255) if y < h + 2 else (200, 210, 235))
        for y in range(12, 26):  # a pine tree
            half = (y - 11) // 2
            for x in range(22 - half, 23 + half):
                _put(img, x, y, (30, 110, 60) if (x + y) % 4 else (235, 240, 255))
        for y in range(26, 28):
            _put(img, 22, y, (110, 70, 40))
        for x0, y0, phase in flakes:
            y = (y0 + t * 2) % S
            x = x0 + round(math.sin(t * math.pi / 8 + phase))
            _put(img, x, y, (255, 255, 255))
        frames.append(img)
    return frames, [110] * len(frames)


def _decode(gif_builder):
    """The frames and durations of one of the original starters (a GIF built by samples)."""
    import io
    gif = Image.open(io.BytesIO(gif_builder()))
    frames, durations = [], []
    for index in range(getattr(gif, "n_frames", 1)):
        gif.seek(index)
        frames.append(gif.convert("RGB"))
        durations.append(gif.info.get("duration", 100))
    return frames, durations


SCENES = (
    ("love-hug", "Kitsune & Fodyum: juntinhos", couple.hug),
    ("love-kiss", "Kitsune & Fodyum: beijinho", couple.kiss),
    ("love-names", "Kitsune & Fodyum: nomes", couple.names),
    ("campfire", "Fogueira", campfire), ("rain", "Chuva", rain), ("stars", "Céu estrelado", stars),
    ("fireworks", "Fogos de artifício", fireworks), ("sea", "Pôr do sol no mar", sea),
    ("aquarium", "Aquário", aquarium), ("equalizer", "Equalizador", equalizer), ("lava", "Lâmpada de lava", lava_lamp),
    ("rainbow", "Arco-íris", rainbow), ("code", "Chuva de código", code_rain), ("snow", "Neve", snow),
    ("plasma", "Plasma", lambda: _decode(samples.plasma_gif)), ("heart", "Coração", lambda: _decode(samples.heart_gif)),
    ("littlefox", "Raposinha", lambda: _decode(samples.fox_gif)),
)


def catalog() -> list[dict]:
    """Every model: {"id", "name", "group"}; groups "fox" (the fox as emoji), "wolf" and "scene"."""
    out = [{"id": f"fox-{mood}-{weather or 'none'}", "name": name, "group": "fox"} for mood, weather, name in EMOJI]
    out += [{"id": f"wolf-{mood}-{weather or 'none'}", "name": name, "group": "wolf"} for mood, weather, name in WOLF]
    out += [{"id": key, "name": name, "group": "wolf"} for key, name, _ in WOLF_EXTRAS]
    out += [{"id": key, "name": name, "group": "scene"} for key, name, _ in SCENES]
    return out


@functools.lru_cache(maxsize=64)
def build(model_id: str) -> tuple[tuple[Image.Image, ...], tuple[int, ...]]:
    if model_id.startswith("fox-"):
        parts = model_id.split("-", 2)
        if len(parts) != 3 or not any(m == parts[1] and (w or "none") == parts[2] for m, w, _ in EMOJI):
            raise KeyError(model_id)
        frames, durations = _fox(parts[1], None if parts[2] == "none" else parts[2])
    elif model_id.startswith("wolf-") and model_id.count("-") == 2:
        parts = model_id.split("-", 2)
        if not any(m == parts[1] and (w or "none") == parts[2] for m, w, _ in WOLF):
            raise KeyError(model_id)
        frames, durations = _fox(parts[1], None if parts[2] == "none" else parts[2], "wolf", "body")
    else:
        found = next((fn for key, _, fn in SCENES + WOLF_EXTRAS if key == model_id), None)
        if found is None:
            raise KeyError(model_id)
        frames, durations = found()
    return tuple(frames), tuple(durations)


def name_of(model_id: str) -> str:
    return next(m["name"] for m in catalog() if m["id"] == model_id)


def preview(model_id: str) -> dict:
    """At most 32 frames at 32x32 for the gallery's little screens."""
    frames, durations = build(model_id)
    step = max(1, len(frames) // 32)
    picked = list(range(0, len(frames), step))[:32]
    out = []
    for index in picked:
        frame = frames[index]
        if frame.size != (S, S):
            frame = frame.resize((S, S), Image.Resampling.BOX if frame.width > S else Image.Resampling.NEAREST)
        out.append(base64.b64encode(frame.convert("RGB").tobytes()).decode("ascii"))
    return {"width": S, "height": S, "frames": out,
            "durations": [sum(durations[i:i + step]) for i in picked]}


def gif(model_id: str) -> bytes:
    frames, durations = build(model_id)
    return samples._gif(list(frames), list(durations))
