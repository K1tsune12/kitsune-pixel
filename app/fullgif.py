"""
Writes the GIF for the display with every frame at full size, whatever Pillow is there.

Older Pillow versions (Android has 11) crop a frame to what changed. The display clears each frame to the background
before the next one (disposal 2), and the background is the first color of the palette: a clock over black blinked
with a pale border. Newer versions keep the frames whole, so only Android needs this. Each frame is saved as a GIF of
its own, which is never cropped, and the pictures are put together in one file.
"""
from __future__ import annotations

import io
import struct

from PIL import Image


def _parts(frame: Image.Image) -> tuple[bytes, int, bytes]:
    """A palette frame's color table, the size bits of that table, and its compressed picture."""
    buffer = io.BytesIO()
    frame.save(buffer, format="GIF", optimize=False, interlace=0)
    data = buffer.getvalue()
    flags = data[10]
    at = 13
    table = data[at:at + 3 * (2 << (flags & 7))]
    at += len(table)
    while data[at] == 0x21:  # extensions
        at += 2
        while data[at]:
            at += data[at] + 1
        at += 1
    if data[at] != 0x2C or data[at + 9] & 0x80:
        raise ValueError("unexpected GIF layout")
    return table, flags & 7, data[at + 10:-1]


def save(frames: list[Image.Image], durations: list[int], colors: int) -> bytes:
    """Same call and same result as GifModule._save_gif."""
    from idotmatrix.util import image_utils

    size = image_utils.palette_table_size(colors)
    parts = [_parts(image_utils.pad_palette(frame, size)) for frame in frames]
    width, height = frames[0].size
    base, bits, _ = parts[0]
    out = [b"GIF89a", struct.pack("<HHBBB", width, height, 0x80 | bits, 0, 0), base,
           b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"]
    for index, ((table, own, picture), ms) in enumerate(zip(parts, durations)):
        out.append(b"\x21\xf9\x04" + struct.pack("<BHBB", 2 << 2, int(ms / 10), 0, 0))
        # the first one uses the file's table, the others carry their own
        out.append(b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0x80 | own if index else 0))
        out += [table, picture] if index else [picture]
    return b"".join(out) + b";"


def animation(frames: list[Image.Image], durations: list[int]) -> bytes:
    """RGB pictures as a looping GIF for the library, of up to 256 colors a frame."""
    if installed:
        return save([frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=256) for frame in frames], durations, 256)
    buffer = io.BytesIO()
    frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=0,
                   disposal=2, optimize=False)
    return buffer.getvalue()


installed = False


def install() -> None:
    global installed
    from idotmatrix.modules.gif import GifModule

    from . import convert

    installed = True
    convert.RENDER_MARK = " whole"  # the library's files were made with cropped frames before
    GifModule._save_gif = staticmethod(save)
