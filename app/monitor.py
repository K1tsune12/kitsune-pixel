"""
The Monitor screen: the machine's meters without a game (no FPS), for any time, on the desktop too.

Layout on 32x32, the same family as the gamer screen: the classic fox top-left (it sweats when the CPU is flat out and
burns when the machine runs hot), the last minute of the first meter as a little graph top-right, and three meter rows
at the bottom: label and number, with a thin bar under them.
"""
from __future__ import annotations

from PIL import Image

from . import gamer
from .live import _canvas, _dim, _put, _text, _text_width

THEMES = ("arcade", "rpg", "retro", "cyber", "deck", "ps5", "laptop", "desktop")
DEFAULT = {"theme": "arcade", "rows": ["cpu", "cputemp", "gputemp"], "every": 3}
EVERY = gamer.EVERY
SAMPLE_SECONDS = 4  # one graph column every 4 s: 14 columns are about the last minute
GRAPH_WIDTH = 14
GRAPH_TOP, GRAPH_BOTTOM = 6, 12
BUSY_ABOVE = 90  # CPU %: the fox sweats
KEPT = ("cpu", "gpu", "ram", "vram", "gpuTemp", "cpuTemp", "battery")


def clean(options: dict | None) -> dict:
    o = {**DEFAULT, **(options if isinstance(options, dict) else {})}
    every = int(o.get("every") or 3)
    return {"theme": o["theme"] if o.get("theme") in THEMES else "arcade",
            "rows": gamer.clean_rows(o.get("rows") or DEFAULT["rows"]),
            "every": every if every in EVERY else 3}


def sample(snap: dict) -> dict:
    """What the graph keeps of a reading."""
    return {k: snap.get(k) for k in KEPT}


def mood(snap: dict, hot: int = gamer.USUAL["fireAbove"]) -> str:
    """hot: the gamer fox's limit for the fire, in °C (0: it never burns)."""
    temp = gamer.hottest(snap)
    if hot and temp is not None and temp > hot:
        return "fire"
    cpu = snap.get("cpu")
    if cpu is not None and cpu >= BUSY_ABOVE:
        return "sweat"
    return "calm"


def _graph(img: Image.Image, name: str, history: list[dict], snap: dict, pal: dict, step: int,
           hot: int) -> None:
    """The first meter's last minute, newest column on the right, under its label."""
    framed = pal["frame"] is not None
    if framed:
        for x in range(16, 32):
            _put(img, x, 0, pal["frame"])
            _put(img, x, 13, pal["frame"])
        for y in range(0, 14):
            _put(img, 16, y, pal["frame"])
            _put(img, 31, y, pal["frame"])
    label = gamer.LABELS[name]
    _text(img, label, gamer.FONT, 24 - _text_width(label, gamer.FONT) // 2, 1 if framed else 0, pal["label"])
    color = pal["bars"][0]
    columns = [gamer.metric(s, name) for s in history[-GRAPH_WIDTH:]]
    if not columns or all(v is None for v, _ in columns):
        value = gamer.metric(snap, name)[0]
        if value is None:
            _text(img, "--", gamer.FONT, 24 - _text_width("--", gamer.FONT) // 2, 8, (90, 90, 110))
            return
        columns = [gamer.metric(snap, name)]
    height = GRAPH_BOTTOM - GRAPH_TOP + 1
    left = 17 + GRAPH_WIDTH - len(columns)
    for i, (value, fill) in enumerate(columns):
        if value is None:
            continue
        tint = color
        if name in gamer.TEMPS:
            tint = gamer.heat_color(value, hot, color)
        bar = max(1, round(fill * height))
        newest = i == len(columns) - 1
        for dy in range(bar):
            y = GRAPH_BOTTOM - dy
            top = dy == bar - 1
            _put(img, left + i, y, tint if top or newest else _dim(tint, 0.45))
        if newest and step % 2 == 0:
            _put(img, left + i, GRAPH_BOTTOM - bar + 1, (255, 255, 255))  # the reading of now blinks
    if pal["underline"] and not framed:
        for x in range(17, 31):
            _put(img, x, 13, _dim(pal["underline"], 0.35))


def frames(snap: dict, history: list[dict], options: dict | None = None,
           hot: int = gamer.USUAL["fireAbove"]) -> tuple[list[Image.Image], list[int]]:
    opts = clean(options)
    rows = opts["rows"]
    react = mood(snap, hot)
    out, durations = [], []
    for step in range(4):
        pal = gamer._rgb_palette(step) if opts["theme"] == "desktop" else gamer.PALETTES[opts["theme"]]
        img = _canvas()
        if react == "fire":  # the graph starts right beside it
            gamer._burning_fox(img, step, room=15, top=15)
        else:
            gamer._gamer_fox(img, "blink" if step == 3 else gamer.EYES_FOR.get(react, "open"))
            if react != "calm":
                gamer._fox_reaction(img, react, step)
        _graph(img, rows[0], history, snap, pal, step, hot)
        for i, name in enumerate(rows):
            gamer._row(img, 14 + i * 6, name, snap, pal["bars"][i % 3], pal, opts["theme"] in ("arcade", "cyber"),
                       step, hot)
        if opts["theme"] == "cyber":
            gamer._cyber_finish(img, step)
        elif opts["theme"] == "retro":
            gamer._retro_finish(img)
        out.append(img)
        durations.append(150 if step == 3 else 350)
    return out, durations


def key(snap: dict, history: list[dict], options: dict | None = None,
        hot: int = gamer.USUAL["fireAbove"]) -> str:
    """Changes when the picture would change."""
    opts = clean(options)
    rows = opts["rows"]
    values = [gamer.metric(snap, r)[0] for r in rows]
    graph = [gamer.metric(s, rows[0])[0] for s in history[-GRAPH_WIDTH:]]
    return f"monitor:{opts['theme']}:{rows}:{values}:{graph}:{mood(snap, hot)}:{hot}"
