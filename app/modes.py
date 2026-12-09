"""
The device's built-in modes (clock, text, effects, lamp, timer, stopwatch, scoreboard, microphone, night mode) and the
drawing page. Everything here validates what the UI sends before it reaches the device.
"""
from __future__ import annotations

import base64
import io
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import idotmatrix
from idotmatrix.modules.gif import GifModule

FONT_DIR = Path(idotmatrix.__file__).resolve().parent / "fonts"
DEFAULT_FONT = "Rain-DRM3.otf"

CLOCK_STYLES = 8
EFFECT_STYLES = 8  # drawn by the app (the device's own effects look nothing like the preview)
TEXT_MODES = 9
TEXT_COLOR_MODES = 6
MIC_SCENES = 5
MAX_TEXT = 120

FONT_NAMES = {
    "Rain-DRM3": "Rain (padrão)",
    "16-dogica": "Dogica",
    "16-dogicabold": "Dogica Negrito",
    "16-dogicapixel": "Dogica Pixel",
    "16-dogicapixelbold": "Dogica Pixel Negrito",
    "16-ErbosDraco1StOpenNbpRegular-l5wX": "Erbos Draco",
    "16_32-HomeVideo-BLG6G": "Home Video",
    "16_32-HomeVideoBold-R90Dv": "Home Video Negrito",
    "32-Jersey10-Regular": "Jersey 10 (grande)",
    "16_32-MayfairNbpBold-gAA4": "Mayfair Negrito",
    "16-MinecraftStandard": "Minecraft",
    "16-MinecraftStandardBoldOblique": "Minecraft Negrito Itálico",
    "16-PixelOperator8-Bold": "Pixel Operator Negrito",
    "16-PixelOperator8": "Pixel Operator",
    "16-PixelifySans-Regular": "Pixelify Sans",
    "16-PressStart2P-Regular": "Press Start 2P",
}


def fonts() -> list[dict]:
    """The pixel fonts that ship with the library. The file name starts with the size they are drawn at."""
    found = []
    for path in sorted(FONT_DIR.glob("*")):
        if path.suffix.lower() not in (".ttf", ".otf"):
            continue
        match = re.match(r"^(\d+)(?:_\d+)?-(.+)$", path.stem)
        size = int(match.group(1)) if match else 16
        raw = match.group(2) if match else path.stem
        raw = re.sub(r"-[A-Za-z0-9]{4,5}$", "", raw)  # fontspace suffixes like -l5wX
        name = FONT_NAMES.get(path.stem) or re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", raw.replace("-", " ")).strip()
        found.append({"file": path.name, "name": name, "size": size, "default": path.name == DEFAULT_FONT})
    found.sort(key=lambda font: (not font["default"], font["name"].lower()))
    return found


def font_path(file: str | None) -> str | None:
    if not file:
        return None
    path = (FONT_DIR / os.path.basename(file)).resolve()
    if path.parent != FONT_DIR or not path.exists():
        raise ValueError("Fonte não encontrada")
    return str(path)


def font_size(file: str | None) -> int:
    for font in fonts():
        if font["file"] == file:
            return font["size"]
    return 16


def parse_hex(value, default=(255, 255, 255)) -> tuple[int, int, int]:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return default
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def led_color(rgb: tuple[int, int, int], gamma: float) -> tuple[int, int, int]:
    """
    The same LED correction the GIFs get, for colors the device draws itself.

    A channel the correction leaves almost dark is turned off: at low brightness the display seems to light
    it at its smallest step anyway, which tints an orange pink.
    """
    if gamma <= 1.01:
        return rgb
    out = [round(255 * (c / 255) ** gamma) for c in rgb]
    top = max(out)
    return tuple(0 if c < top * 0.04 else c for c in out)


def clean_text(text) -> str:
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Escreva algum texto")
    return text[:MAX_TEXT]


def text_preview(text: str, font_file: str | None, panel: tuple[int, int]) -> dict:
    """
    Draws the text the way TextModule does (one cell per character, 8x16 when every glyph fits, else 16x32) as one
    strip, so the UI can scroll it. It is the same bitmap the device gets, the animation is approximate.
    """
    text = clean_text(text)
    path = font_path(font_file) or str(FONT_DIR / DEFAULT_FONT)
    size = font_size(font_file) if font_file else 16
    font = ImageFont.truetype(path, size)
    probe = ImageDraw.Draw(Image.new("1", (1, 1)))
    boxes = [probe.textbbox((0, 0), text=ch, font=font) for ch in text]
    compact = all(box[2] <= 8 and box[3] <= 16 for box in boxes) or panel[1] < 32
    cell_w, cell_h = (8, 16) if compact else (16, 32)
    strip = Image.new("1", (cell_w * len(text), cell_h), 0)
    for index, (ch, box) in enumerate(zip(text, boxes)):
        cell = Image.new("1", (cell_w, cell_h), 0)
        draw = ImageDraw.Draw(cell)
        draw.text(((cell_w - box[2]) // 2, (cell_h - box[3]) // 2), ch, fill=1, font=font)
        strip.paste(cell, (index * cell_w, 0))
    return {
        "width": strip.width,
        "height": strip.height,
        "bits": base64.b64encode(bytes(1 if strip.getpixel((x, y)) else 0
                                        for y in range(strip.height) for x in range(strip.width))).decode(),
        "cell": [cell_w, cell_h],
    }


def drawing_gif(rgb: bytes, width: int, height: int, gamma: float) -> bytes:
    """A one-frame GIF of a drawing, with the LED correction, ready for the device."""
    if len(rgb) != width * height * 3:
        raise ValueError("Desenho com tamanho inválido")
    image = Image.frombytes("RGB", (width, height), rgb)
    if gamma > 1.01:
        lut = [round(255 * (i / 255) ** gamma) for i in range(256)]
        image = image.point(lut * 3)
    reduced = GifModule._reduce_colors([image], 256, True, False)
    return GifModule._save_gif(reduced, [1000], 256)


def drawing_png(rgb: bytes, width: int, height: int) -> bytes:
    if len(rgb) != width * height * 3:
        raise ValueError("Desenho com tamanho inválido")
    buffer = io.BytesIO()
    Image.frombytes("RGB", (width, height), rgb).save(buffer, format="PNG")
    return buffer.getvalue()


def parse_time(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(value or ""))
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ValueError(f"Horário inválido: {value}")
    return int(match.group(1)), int(match.group(2))
