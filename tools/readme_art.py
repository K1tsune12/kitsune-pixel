"""
Draws the README's pictures: the display's screens rendered as round, glowing LEDs, the way the app previews them.
Run from the project root: .venv\\Scripts\\python.exe tools\\readme_art.py  (writes docs/*.gif and docs/*.png)
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import gamer, live, models, pet  # noqa: E402

OUT = ROOT / "docs"
CELL = 9  # pixels per LED
PAD = 14  # the panel's bezel
BG = (6, 5, 9)
BEZEL = (24, 21, 30)
OFF = (23, 20, 29)


def leds(img: Image.Image) -> Image.Image:
    """One 32x32 frame as a lit panel: a soft glow behind round LEDs, in a dark rounded bezel."""
    img = img.convert("RGB")
    w, h = img.size
    size = (w * CELL, h * CELL)
    glow = img.resize(size, Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(CELL * 0.9))
    face = Image.blend(Image.new("RGB", size, BG), glow, 0.55)
    draw = ImageDraw.Draw(face)
    r = CELL * 0.4
    px = img.load()
    for y in range(h):
        for x in range(w):
            cr, cg, cb = px[x, y]
            lum = max(cr, cg, cb)
            if lum < 10:
                fill = OFF
            else:
                k = 0.55 + lum / 140 if lum < 60 else 1  # dim colors still light the LED a little
                fill = tuple(min(255, int(c * k + 14)) for c in (cr, cg, cb))
            cx, cy = x * CELL + CELL / 2, y * CELL + CELL / 2
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
    panel = Image.new("RGB", (size[0] + PAD * 2, size[1] + PAD * 2), BG)
    ImageDraw.Draw(panel).rounded_rectangle((0, 0, panel.width - 1, panel.height - 1), radius=18, fill=BEZEL)
    panel.paste(face, (PAD, PAD))
    return panel


def strip(clips, gap=18, total_ms=None):
    """Several animations side by side in one GIF, each looping at its own pace on a shared timeline."""
    timelines = []
    for frames, durations in clips:
        ends, t = [], 0
        for d in durations:
            t += d
            ends.append(t)
        timelines.append((frames, ends, t))
    total = total_ms or max(t for _, _, t in timelines)
    tick = 100
    panels = None
    out = []
    for now in range(0, total, tick):
        row = []
        for frames, ends, length in timelines:
            local = now % length
            index = next(i for i, e in enumerate(ends) if local < e)
            row.append(leds(frames[index]))
        if panels is None:
            panels = row
        width = sum(p.width for p in row) + gap * (len(row) - 1)
        canvas = Image.new("RGB", (width, row[0].height), BG)
        x = 0
        for p in row:
            canvas.paste(p, (x, 0))
            x += p.width + gap
        out.append(canvas)
    return out, tick


def save_gif(frames, tick, name):
    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(OUT / name, save_all=True, append_images=pal[1:], duration=tick, loop=0, optimize=True,
                disposal=1)
    print(name, round((OUT / name).stat().st_size / 1024), "KB")


def pet_clip(mood, character="fox", look="body", weather=None, hour=14, game=None):
    weather_data = {**pet.FAKE_WEATHER[weather], "isDay": 6 <= hour < 18} if weather else None
    state = pet.resolve({"source": "mood", "mood": mood, "dress": True}, dt.datetime(2026, 1, 1, hour),
                        weather_data, game)
    return pet.frames({"character": character, "look": look}, state)


def main():
    OUT.mkdir(exist_ok=True)
    storm = {**pet.FAKE_WEATHER["storm"], "isDay": True, "temp": 19}
    clock = live.fox_clock_frames(dt.datetime(2026, 12, 9, 21, 30), weather_data=storm, scene="classic")
    snap = {"fps": 144, "cpu": 38, "gpu": 71, "gpuTemp": 64, "cpuTemp": 58, "ram": 52, "vram": 61}
    gamer_clip = gamer.frames(snap, {"theme": "arcade", "rows": ["cpu", "gpu", "gputemp"]})

    # the hero: the pet, the fox clock in a storm, the gamer fox and the fox's face
    frames, tick = strip([pet_clip("coffee"), clock, gamer_clip, pet_clip("love", look="face")], total_ms=4000)
    save_gif(frames, tick, "hero.gif")

    # the pet's moods and weather
    frames, tick = strip([pet_clip("calm", weather="rain"), pet_clip("gaming", look="face", game="play"),
                          pet_clip("sleep", hour=23), pet_clip("calm", character="cat", weather="snow")],
                         total_ms=4000)
    save_gif(frames, tick, "pet.gif")

    # a few of the ready-made models
    frames, tick = strip([models.build(k) for k in ("campfire", "aquarium", "sea", "lava")], total_ms=4800)
    save_gif(frames, tick, "models.gif")


if __name__ == "__main__":
    main()
