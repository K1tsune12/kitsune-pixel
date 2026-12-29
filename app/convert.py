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
import logging
import math
import struct
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from PIL import GifImagePlugin, Image, ImageChops, ImageCms, ImageEnhance, ImageOps, ImageSequence, ImageStat

from idotmatrix.modules.gif import AUTO_COLOR_STEPS, GifModule
from idotmatrix.util.quality import _TO_LAB, color_score

from .pictures import open_picture

log = logging.getLogger(__name__)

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

LIGHT_ABOVE = 8192  # bytes: a live screen bigger than two of the display's chunks is sent as changes only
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
    "cutout": False,  # remove a plain or soft background, so only the drawing lights up
    "follow": False,  # the window follows the drawing around, so it stays big
}
ANALYSIS_SIDE = 80  # background masks are worked out at this size: 2.5x a 32 px panel is plenty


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
    p["cutout"] = bool(p["cutout"])
    p["follow"] = bool(p["follow"])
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
    analysis: dict | None = field(default=None, repr=False)  # masks and drawing boxes, made on first use

    @property
    def size(self) -> tuple[int, int]:
        return self.frames[0].size


def _extent_size(box) -> tuple[int, int]:
    return box[2] - box[0], box[3] - box[1]


def decode(path: str) -> Source:
    """Reads every frame of a GIF/WebP/APNG (or one frame of a still image) as full RGBA frames."""
    from PIL import GifImagePlugin
    GifImagePlugin.LOADING_STRATEGY = GifImagePlugin.LoadingStrategy.RGB_ALWAYS
    with open_picture(path) as img:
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
            if frame_count == 1:
                rgba = ImageOps.exif_transpose(rgba)  # a phone's photo is stored lying down, with a note to turn it
                if rgba.size == (height, width) and width != height:
                    width, height, target = height, width, target[::-1]
            elif getattr(img, "disposal_method", 0) == 2 and img.mode == "RGB":
                # Cleared to black, as browsers show it. Pillow uses the first color of the palette, any color, and
                # the area around a cropped frame came out pale.
                img.dispose = Image.new("RGB", _extent_size(img.dispose_extent)).im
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


def _background_mask(frame: Image.Image) -> list[bool]:
    """
    Which pixels are background: flooded in from the border, where each step may change the color only a little, so
    a soft vignette or gradient counts as background but the edge of a drawing stops it. Transparent is background.
    """
    w, h = frame.size
    data = frame.convert("RGBA").tobytes()
    r, g, b, a = data[0::4], data[1::4], data[2::4], data[3::4]
    seen = bytearray(w * h)
    todo = list({x for x in range(w)} | {(h - 1) * w + x for x in range(w)}
                | {y * w for y in range(h)} | {y * w + w - 1 for y in range(h)})
    for i in todo:
        seen[i] = 1
    last = w * h - w
    while todo:
        i = todo.pop()
        ri, gi, bi, solid = r[i], g[i], b[i], a[i] >= 60
        x = i % w
        for j in (i + 1 if x < w - 1 else -1, i - 1 if x else -1, i + w if i < last else -1, i - w if i >= w else -1):
            if j >= 0 and not seen[j]:
                if a[j] < 60 or (solid and abs(ri - r[j]) + abs(gi - g[j]) + abs(bi - b[j]) <= 24):
                    seen[j] = 1
                    todo.append(j)
    return [bool(v) for v in seen]


def analyze(source: Source) -> dict:
    """Per frame: the drawing's mask (L, at ANALYSIS_SIDE) and its box in 0..1 coordinates (None when empty)."""
    if source.analysis is not None:
        return source.analysis
    w0, h0 = source.size
    scale = min(1.0, ANALYSIS_SIDE / max(w0, h0))
    w, h = max(1, round(w0 * scale)), max(1, round(h0 * scale))
    masks, boxes, cached = [], [], {}
    for frame in source.frames:
        key = hashlib.blake2b(frame.tobytes(), digest_size=16).digest()  # repeated frames are worked out once
        if key not in cached:
            small = frame.resize((w, h), Image.Resampling.BOX)
            bg = _background_mask(small)
            mask = Image.new("L", (w, h))
            mask.putdata([0 if b else 255 for b in bg])
            box = mask.getbbox()
            cached[key] = (mask, None if box is None else (box[0] / w, box[1] / h, box[2] / w, box[3] / h))
        masks.append(cached[key][0])
        boxes.append(cached[key][1])
    source.analysis = {"masks": masks, "boxes": boxes}
    return source.analysis


def _follow_boxes(source: Source, zoom: float) -> list[tuple[float, float, float, float]]:
    """
    One square window per frame, the same size for all (so nothing pumps), centered on the drawing with a little
    smoothing so the camera does not jitter.
    """
    W, H = source.size
    boxes = analyze(source)["boxes"]
    short = min(W, H)
    sizes = [max((b[2] - b[0]) * W, (b[3] - b[1]) * H) for b in boxes if b]
    if not sizes:
        side = short
    else:
        side = min(short, max(short / 8, sorted(sizes)[int(len(sizes) * 0.9) - (1 if len(sizes) > 1 else 0)] * 1.15))
    side = max(short / 8, side / zoom)
    centers, last = [], (W / 2, H / 2)
    for b in boxes:
        if b:
            last = ((b[0] + b[2]) / 2 * W, (b[1] + b[3]) / 2 * H)
        centers.append(last)
    n = len(centers)
    out = []
    for i in range(n):
        near = centers[max(0, i - 1):i + 2]
        cx = sum(c[0] for c in near) / len(near)
        cy = sum(c[1] for c in near) / len(near)
        b = boxes[i]
        if b:  # smoothing never lets the drawing slip out of the window
            cx = min(max(cx, b[2] * W - side / 2), b[0] * W + side / 2)
            cy = min(max(cy, b[3] * H - side / 2), b[1] * H + side / 2)
        cx = min(max(cx, side / 2), W - side / 2) if side < W else W / 2
        cy = min(max(cy, side / 2), H - side / 2) if side < H else H / 2
        out.append((cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2))
    return out


def subject_frame(source: Source, max_side: int = 96) -> dict | None:
    """
    For a drawing on a plain or soft background, the zoom and pan (Preencher) that frame the drawing across every
    frame with a small margin. None when the picture already fills the frame or has a busy background.
    """
    step = max(1, len(source.frames) // 12)
    w0, h0 = source.size
    scale = min(1.0, max_side / max(w0, h0))
    w, h = max(1, round(w0 * scale)), max(1, round(h0 * scale))
    cols, rows = [0] * w, [0] * h
    border_bg = border_all = 0
    for frame in source.frames[::step]:
        small = frame.resize((w, h), Image.Resampling.BOX)
        bg = _background_mask(small)
        border = [i for i in range(w)] + [(h - 1) * w + i for i in range(w)]
        border += [y * w for y in range(h)] + [y * w + w - 1 for y in range(h)]
        border_all += len(border)
        border_bg += sum(1 for i in border if bg[i])
        for i, is_bg in enumerate(bg):
            if not is_bg:
                cols[i % w] += 1
                rows[i // w] += 1
    if border_all == 0 or border_bg / border_all < 0.9:
        return None  # the picture runs into the edges: nothing to frame

    def span(counts):
        total = sum(counts)
        if total == 0:
            return None
        cut, run, lo = total * 0.01, 0, 0  # ignore the outer 1% of the drawing (stray specks)
        for i, c in enumerate(counts):
            run += c
            if run > cut:
                lo = i
                break
        run, hi = 0, len(counts) - 1
        for i in range(len(counts) - 1, -1, -1):
            run += counts[i]
            if run > cut:
                hi = i
                break
        return lo, hi + 1

    sx, sy = span(cols), span(rows)
    if not sx or not sy:
        return None
    short = min(w, h)
    side = max(sx[1] - sx[0], sy[1] - sy[0]) * 1.12  # a little room around it
    side = max(side, short / 8)
    if side >= short * 0.85:
        return None  # it already fills the panel
    cx, cy = (sx[0] + sx[1]) / 2, (sy[0] + sy[1]) / 2

    def pan(center, full):
        room = (full - side) / 2
        return 0.0 if room <= 0 else max(-1.0, min(1.0, (center - full / 2) / room))

    return {"fit": "fill", "zoom": round(min(8.0, short / side), 2), "pan_x": round(pan(cx, w), 3),
            "pan_y": round(pan(cy, h), 3)}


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


def _place(frame: Image.Image, panel: tuple[int, int], p: dict, background: tuple[int, int, int],
           mask: Image.Image | None = None, box: tuple | None = None) -> Image.Image:
    if mask is not None:  # the background becomes see-through, so the chosen background color shows instead
        alpha = mask.resize(frame.size, Image.Resampling.BILINEAR)
        frame = frame.copy()
        frame.putalpha(ImageChops.multiply(frame.getchannel("A"), alpha))
    box = box or crop_box(frame.width, frame.height, p)
    resample = RESAMPLES[p["resample"]]
    pw, ph = panel
    if p["fit"] == "fit" and not p["follow"]:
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


def _encode(frames: list[Image.Image], durations: list[int], colors, gamma: float = 1.0, steady: bool = False
            ) -> tuple[bytes, list[Image.Image], int]:
    """
    Palette-reduces and writes the GIF the way the device needs it (equal color tables, no optimization).
    Returns the GIF with the LED correction, and the reduced frames without it (what the panel will look like).
    steady: one palette for every frame, so what does not move keeps its color (the app's own drawings: with a
    palette per frame, a dark pixel could turn black on some frames and blink when rain took the colors).
    """
    if colors == "auto":
        colors, reduced = _auto_colors(frames, max_color_error=4.0, kinds=(True,) if steady else (False, True))
    else:
        reduced = _reduce(frames, colors, True)
    gif = GifModule._save_gif(_led_palette(reduced, gamma), durations, colors)
    if steady and len(gif) > LIGHT_ABOVE:
        fewer = _reduce(frames, colors - 1, True)  # one palette entry is kept for "same as before"
        light = _changes_gif(_led_palette(fewer, gamma), durations, colors)
        if len(light) < len(gif):
            return light, fewer, colors
    return gif, reduced, colors


def _changes_gif(frames: list[Image.Image], durations: list[int], colors: int) -> bytes:
    """
    The same animation in about a quarter of the bytes: one color table for the whole file, and each frame only says
    what changed (the other pixels are transparent and stay as they were). The display stands still while it receives
    a GIF, about 0.12 s a KB, so a night full of fireflies froze it for 5 s every time it came up.
    frames: palette pictures that all share one palette of fewer than that many colors.
    """
    size = 2
    while size < colors:
        size *= 2
    same = size - 1  # the palette entry for "as it was"
    palette = bytes((frames[0].getpalette() + [0] * 768)[:3 * same]) + b"\0\0\0"
    width, height = frames[0].size
    out = [b"GIF89a", struct.pack("<HHBBB", width, height, 0xF0 | (size.bit_length() - 2), 0, 0), palette,
           b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"]
    before = None
    for frame, ms in zip(frames, durations):
        pixels = frame.tobytes()
        options = {"duration": ms, "disposal": 1, "interlace": 0}
        drawn = pixels
        if before is not None:
            options["transparency"] = same
            drawn = bytes(same if new == old else new for new, old in zip(pixels, before))
        picture = Image.frombytes("P", (width, height), drawn)
        picture.putpalette(palette)
        out += GifImagePlugin.getdata(picture, **options)
        before = pixels
    return b"".join(out) + b";"


def _reduce(frames: list[Image.Image], colors: int, shared: bool) -> list[Image.Image]:
    """
    Palette per frame, or one palette for all: then the frames are stacked and quantized in one go and cut apart
    again, one call instead of one per frame (idotmatrix maps every frame on its own, the slowest step here).
    """
    if not shared:
        return GifModule._reduce_colors(frames, colors, True, False)
    w, h = frames[0].size
    montage = Image.new("RGB", (w, h * len(frames)))
    for index, frame in enumerate(frames):
        montage.paste(frame.convert("RGB"), (0, index * h))
    mapped = montage.quantize(colors=colors, dither=Image.Dither.NONE)
    return [mapped.crop((0, index * h, w, index * h + h)) for index in range(len(frames))]


def _lab(frame: Image.Image) -> Image.Image:
    return ImageCms.applyTransform(frame.convert("RGB"), _TO_LAB)


def _lab_difference(a: Image.Image, b: Image.Image) -> float:
    """CIE76 delta E (root mean square) between two pictures already in Lab, like idotmatrix's quality module."""
    lightness, green_red, blue_yellow = ImageStat.Stat(ImageChops.difference(a, b)).rms
    return math.sqrt((lightness * 100 / 255) ** 2 + green_red ** 2 + blue_yellow ** 2)


def _auto_colors(frames: list[Image.Image], max_color_error: float, kinds=(False, True)
                 ) -> tuple[int, list[Image.Image]]:
    """
    The same choice as idotmatrix's automatic colors (the smallest GIF whose color error, against 256 colors per
    frame, is within the limit, per frame or shared palette), found with far less work: the 256-color reference is
    put in Lab once, and for each palette kind a binary search over the color counts (fewer colors never look
    better) replaces trying them all. Returns the colors and the reduced frames, so nothing is reduced twice.
    """
    reference = _reduce(frames, 256, False)
    ref_lab = [_lab(f) for f in reference]
    ref_jumps = [_lab_difference(ref_lab[i], ref_lab[i + 1]) for i in range(len(ref_lab) - 1)]
    tried: dict[tuple[int, bool], tuple[float, int, list[Image.Image]]] = {}

    def attempt(colors: int, shared: bool) -> tuple[float, int, list[Image.Image]]:
        if (colors, shared) not in tried:
            if colors == 256 and not shared:
                reduced, score = reference, 0.0
            else:
                reduced = _reduce(frames, colors, shared)
                lab = [_lab(f) for f in reduced]
                mean = sum(_lab_difference(x, y) for x, y in zip(ref_lab, lab)) / len(lab)
                flicker = 0.0
                if len(lab) > 1:
                    flicker = sum(abs(_lab_difference(lab[i], lab[i + 1]) - ref_jumps[i])
                                  for i in range(len(lab) - 1)) / (len(lab) - 1)
                score = color_score(mean, flicker)
            size = len(GifModule._save_gif(reduced, [100] * len(reduced), colors))
            tried[(colors, shared)] = (score, size, reduced)
        return tried[(colors, shared)]

    steps = sorted(AUTO_COLOR_STEPS)  # fewest colors first
    winners = []
    for shared in kinds:
        lo, hi, found = 0, len(steps) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if attempt(steps[mid], shared)[0] <= max_color_error:
                found, hi = mid, mid - 1
            else:
                lo = mid + 1
        if found is not None:
            winners.append((tried[(steps[found], shared)][1], steps[found], shared))
    if winners:
        _, colors, shared = min(winners)
    else:
        colors, shared = min(tried, key=lambda k: tried[k][0])
    log.info("%s colors%s", colors, ", shared palette" if shared else "")
    return colors, tried[(colors, shared)][2]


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
    masks = analyze(source)["masks"] if p["cutout"] else None
    follow = _follow_boxes(source, p["zoom"]) if p["follow"] else None
    for index in order:
        if index not in placed:
            placed[index] = _place(source.frames[index], panel, p, background,
                                   masks[index] if masks else None, follow[index] if follow else None)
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


RENDER_MARK = ""  # set where files rendered by an older version have to be made again (fullgif.install)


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
