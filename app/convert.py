"""
Turns a source animation (GIF, animated WebP/PNG, still image) into the exact GIF the display gets.

The pipeline is: decode once (cached) -> crop window from fit/zoom/pan -> resample to the panel size ->
composite on the background -> rotate/flip -> color adjustments -> timing (trim, speed, boomerang, reverse)
-> palette reduction -> GIF bytes. The preview shows the frames after palette reduction, so what the user sees is
what the device plays.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from PIL import Image, ImageEnhance, ImageOps, ImageSequence

from idotmatrix.modules.gif import GifModule

# the device plays frames with less than this as if they had this, like browsers do
MIN_FRAME_MS = 20
DEFAULT_FRAME_MS = 100
MAX_SOURCE_FRAMES = 600
# decoded frames are kept downscaled, so a long HD GIF does not eat gigabytes
CACHE_MAX_SIDE = 512
CACHE_PIXEL_BUDGET = 48_000_000
# measured on Windows with a 32x32 (1.1 KB in 0.25 s), with headroom for weaker links
UPLOAD_SECONDS_PER_KB = 0.15
UPLOAD_SECONDS_BASE = 0.4

FIT_MODES = ("fill", "fit", "stretch")
RESAMPLES = {"pixel": Image.Resampling.NEAREST, "smooth": Image.Resampling.BOX, "sharp": Image.Resampling.LANCZOS}
COLOR_CHOICES = ("auto", 256, 128, 64, 32, 16, 8)

DEFAULT_PARAMS = {
    "fit": "fill",
    "zoom": 1.0,
    "pan_x": 0.0,
    "pan_y": 0.0,
    "resample": "smooth",
    "rotate": 0,
    "flip": False,
    "background": "#000000",
    "brightness": 1.0,
    "contrast": 1.0,
    "saturation": 1.0,
    "colors": "auto",
    "gamma": 2.2,
    "speed": 1.0,
    "trim_start": 0,
    "trim_end": None,
    "boomerang": False,
    "reverse": False,
}


def normalize_params(params: dict | None) -> dict:
    """Fills in defaults and clamps every value, so stored or UI params can never break the pipeline."""
    p = dict(DEFAULT_PARAMS)
    for key, value in (params or {}).items():
        if key in p:
            p[key] = value

    def num(key, lo, hi):
        try:
            value = float(p[key])
        except (TypeError, ValueError):
            value = float(DEFAULT_PARAMS[key])
        if value != value:  # NaN
            value = float(DEFAULT_PARAMS[key])
        p[key] = min(hi, max(lo, value))

    if p["fit"] not in FIT_MODES:
        p["fit"] = DEFAULT_PARAMS["fit"]
    if p["resample"] not in RESAMPLES:
        p["resample"] = DEFAULT_PARAMS["resample"]
    num("zoom", 1.0, 8.0)
    num("pan_x", -1.0, 1.0)
    num("pan_y", -1.0, 1.0)
    num("brightness", 0.0, 2.0)
    num("contrast", 0.0, 2.0)
    num("saturation", 0.0, 2.0)
    num("speed", 0.1, 8.0)
    num("gamma", 1.0, 3.0)
    try:
        p["rotate"] = int(p["rotate"]) % 360 // 90 * 90
    except (TypeError, ValueError):
        p["rotate"] = 0
    p["flip"] = bool(p["flip"])
    p["boomerang"] = bool(p["boomerang"])
    p["reverse"] = bool(p["reverse"])
    if p["colors"] != "auto":
        try:
            p["colors"] = int(p["colors"])
        except (TypeError, ValueError):
            p["colors"] = "auto"
        if p["colors"] not in COLOR_CHOICES:
            p["colors"] = "auto"
    p["background"] = _hex_color(p["background"])
    try:
        p["trim_start"] = max(0, int(p["trim_start"]))
    except (TypeError, ValueError):
        p["trim_start"] = 0
    if p["trim_end"] is not None:
        try:
            p["trim_end"] = max(0, int(p["trim_end"]))
        except (TypeError, ValueError):
            p["trim_end"] = None
    return p


def _hex_color(value) -> str:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    try:
        int(text, 16)
    except ValueError:
        return "#000000"
    return "#" + text.lower() if len(text) == 6 else "#000000"


def _rgb(hex_color: str) -> tuple[int, int, int]:
    text = hex_color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


@dataclass
class Source:
    """A decoded animation: RGBA frames (possibly downscaled) and their delays."""
    frames: list[Image.Image]
    durations: list[int]
    width: int  # size of the original file, before the cache downscale
    height: int
    truncated: bool = False

    @property
    def size(self) -> tuple[int, int]:
        return self.frames[0].size


def decode(path: str) -> Source:
    """Reads every frame of a GIF/WebP/APNG (or one frame of a still image) as full RGBA frames."""
    from PIL import GifImagePlugin
    GifImagePlugin.LOADING_STRATEGY = GifImagePlugin.LoadingStrategy.RGB_AFTER_DIFFERENT_PALETTE_ONLY
    with Image.open(path) as img:
        width, height = img.size
        frame_count = getattr(img, "n_frames", 1)
        kept = min(frame_count, MAX_SOURCE_FRAMES)
        scale = min(1.0, CACHE_MAX_SIDE / max(width, height))
        if kept * width * height * scale * scale > CACHE_PIXEL_BUDGET:
            scale = (CACHE_PIXEL_BUDGET / (kept * width * height)) ** 0.5
        target = (max(1, round(width * scale)), max(1, round(height * scale)))
        frames, durations = [], []
        for index, frame in enumerate(ImageSequence.Iterator(img)):
            if index >= kept:
                break
            rgba = frame.convert("RGBA")
            if rgba.size != target:
                rgba = rgba.resize(target, Image.Resampling.BOX)
            frames.append(rgba)
            duration = frame.info.get("duration", img.info.get("duration"))
            durations.append(int(duration) if isinstance(duration, (int, float)) and duration > 10 else DEFAULT_FRAME_MS)
        if not frames:
            raise ValueError("the file has no frames")
    return Source(frames=frames, durations=durations, width=width, height=height, truncated=frame_count > kept)


class SourceCache:
    """Keeps the last few decoded sources, since decoding a long GIF is the slow part of a preview."""

    def __init__(self, size: int = 4):
        self._size = size
        self._items: OrderedDict[str, Source] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, path: str) -> Source:
        with self._lock:
            if path in self._items:
                self._items.move_to_end(path)
                return self._items[path]
        source = decode(path)
        with self._lock:
            self._items[path] = source
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return source

    def drop(self, path: str) -> None:
        with self._lock:
            self._items.pop(path, None)


def crop_box(src_w: int, src_h: int, p: dict) -> tuple[float, float, float, float]:
    """The part of the source that ends up on the panel, in source pixels."""
    if p["fit"] == "fill":
        side = min(src_w, src_h) / p["zoom"]
        win_w = win_h = side
    else:
        win_w, win_h = src_w / p["zoom"], src_h / p["zoom"]
    cx = src_w / 2 + p["pan_x"] * (src_w - win_w) / 2
    cy = src_h / 2 + p["pan_y"] * (src_h - win_h) / 2
    return cx - win_w / 2, cy - win_h / 2, cx + win_w / 2, cy + win_h / 2


def _place(frame: Image.Image, panel: tuple[int, int], p: dict, background: tuple[int, int, int]) -> Image.Image:
    box = crop_box(frame.width, frame.height, p)
    resample = RESAMPLES[p["resample"]]
    pw, ph = panel
    if p["fit"] == "fit":
        win_w, win_h = box[2] - box[0], box[3] - box[1]
        scale = min(pw / win_w, ph / win_h)
        tw, th = max(1, round(win_w * scale)), max(1, round(win_h * scale))
    else:
        tw, th = pw, ph
    scaled = frame.resize((tw, th), resample, box=box)
    canvas = Image.new("RGBA", panel, background + (255,))
    canvas.alpha_composite(scaled, ((pw - tw) // 2, (ph - th) // 2))
    out = canvas.convert("RGB")
    if p["rotate"]:
        out = out.rotate(-p["rotate"], expand=True)
    if p["flip"]:
        out = ImageOps.mirror(out)
    if p["brightness"] != 1.0:
        out = ImageEnhance.Brightness(out).enhance(p["brightness"])
    if p["contrast"] != 1.0:
        out = ImageEnhance.Contrast(out).enhance(p["contrast"])
    if p["saturation"] != 1.0:
        out = ImageEnhance.Color(out).enhance(p["saturation"])
    return out


def _timing(count: int, durations: list[int], p: dict) -> tuple[list[int], list[int]]:
    """Which source frames are played in which order, and for how long (ms)."""
    start = min(p["trim_start"], count - 1)
    end = count if p["trim_end"] is None else min(max(p["trim_end"], start + 1), count)
    order = list(range(start, end))
    if p["reverse"]:
        order.reverse()
    if p["boomerang"] and len(order) > 2:
        order = order + order[-2:0:-1]
    times = [durations[i] / p["speed"] for i in order]
    # frames shorter than the device can show are merged into the next one, so the speed stays right
    merged_order, merged_times, carry = [], [], 0.0
    for index, ms in zip(order, times):
        carry += ms
        if carry >= MIN_FRAME_MS or not merged_order:
            merged_order.append(index)
            merged_times.append(carry)
            carry = 0.0
    if carry and merged_times:
        merged_times[-1] += carry
    return merged_order, [max(MIN_FRAME_MS, round(ms)) for ms in merged_times]


def _led_palette(frames: list[Image.Image], gamma: float) -> list[Image.Image]:
    """
    The LEDs are driven linearly, so mid tones look far too bright on the panel (an orange turns straw yellow).
    Mapping every palette entry through a gamma curve makes the panel look like the picture on a monitor
    (confirmed on the 32x32 by eye, 2.2 against none). Only the palette changes, the pixels keep their indices.
    """
    if abs(gamma - 1.0) < 0.01:
        return frames
    lut = [round(255 * (i / 255) ** gamma) for i in range(256)]
    out = []
    for frame in frames:
        frame = frame.copy()
        frame.putpalette([lut[v] for v in frame.getpalette()])
        out.append(frame)
    return out


def _encode(frames: list[Image.Image], durations: list[int], colors, gamma: float = 1.0
            ) -> tuple[bytes, list[Image.Image], int]:
    """
    Palette-reduces and writes the GIF the way the device needs it (equal color tables, no optimization).
    Returns the GIF with the LED correction, and the reduced frames without it (what the panel will look like).
    """
    shared = True
    if colors == "auto":
        encoder = GifModule.__new__(GifModule)
        _, colors, shared = encoder._encode_gif_auto(frames, durations, max_color_error=4.0)
    reduced = GifModule._reduce_colors(frames, colors, True, shared)
    return GifModule._save_gif(_led_palette(reduced, gamma), durations, colors), reduced, colors


@dataclass
class Rendered:
    width: int
    height: int
    frames: list[Image.Image]  # RGB, after palette reduction
    durations: list[int]
    gif: bytes
    colors: int
    gamma: float
    source_frames: int
    truncated: bool
    fingerprint: str = field(default="")

    def to_preview(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "frames": [base64.b64encode(frame.convert("RGB").tobytes()).decode("ascii") for frame in self.frames],
            "durations": self.durations,
            "bytes": len(self.gif),
            "colors": self.colors,
            "sourceFrames": self.source_frames,
            "truncated": self.truncated,
            "uploadSeconds": round(UPLOAD_SECONDS_BASE + len(self.gif) / 1024 * UPLOAD_SECONDS_PER_KB, 1),
            "fingerprint": self.fingerprint,
        }


def render(source: Source, panel: tuple[int, int], params: dict) -> Rendered:
    p = normalize_params(params)
    background = _rgb(p["background"])
    order, durations = _timing(len(source.frames), source.durations, p)
    placed: dict[int, Image.Image] = {}
    frames = []
    for index in order:
        if index not in placed:
            placed[index] = _place(source.frames[index], panel, p, background)
        frames.append(placed[index])
    gif, reduced, colors = _encode(frames, durations, p["colors"], p["gamma"])
    return Rendered(
        width=panel[0],
        height=panel[1],
        frames=[frame.convert("RGB") for frame in reduced],
        durations=durations,
        gif=gif,
        colors=colors,
        gamma=p["gamma"],
        source_frames=len(source.frames),
        truncated=source.truncated,
        fingerprint=hashlib.sha1(gif).hexdigest(),
    )


def params_key(params: dict) -> str:
    return json.dumps(normalize_params(params), sort_keys=True)


def source_thumbnail(source: Source, max_side: int = 360) -> dict:
    """The first frame as a PNG data URL for the crop editor, plus the sizes the editor needs."""
    frame = source.frames[0]
    scale = min(1.0, max_side / max(frame.size))
    thumb = frame.resize((max(1, round(frame.width * scale)), max(1, round(frame.height * scale))),
                         Image.Resampling.BOX) if scale < 1 else frame
    buffer = io.BytesIO()
    thumb.save(buffer, format="PNG")
    return {
        "dataUrl": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"),
        "width": source.width,
        "height": source.height,
        "frames": len(source.frames),
        "duration": sum(source.durations),
        "truncated": source.truncated,
    }


def upscale_gif(rendered: Rendered, scale: int) -> bytes:
    """The rendered animation scaled up with hard pixel edges, for sharing outside the display."""
    frames = [frame.resize((rendered.width * scale, rendered.height * scale), Image.Resampling.NEAREST)
              for frame in rendered.frames]
    colors = 256 if rendered.colors == "auto" else rendered.colors
    reduced = GifModule._reduce_colors(frames, colors, True, True)
    return GifModule._save_gif(reduced, rendered.durations, colors)
