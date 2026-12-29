"""
WebP for Android. Pillow there (Chaquopy) comes with its WebP reader but without libwebp, the part that decodes. Android
decodes WebP itself, one still picture at a time, so Decoder below stands in for libwebp's animation decoder: it takes
the file apart, has Android decode each frame as a picture of its own (KpBridge.webp) and puts the frames together.

Nothing is decoded before the picture's size is known, so Pillow's limit on huge pictures works as usual.
"""
from __future__ import annotations

import struct

from PIL import Image

ANIMATION, ALPHA = 0x02, 0x10  # flags of the VP8X chunk


def _u24(data: bytes, at: int) -> int:
    return int.from_bytes(data[at:at + 3], "little")


def _chunks(data: bytes, start: int = 0) -> list[tuple[bytes, bytes]]:
    found, at = [], start
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        body = data[at + 8:at + 8 + size]
        if len(body) < size:
            raise SyntaxError("the WebP file is cut short")
        found.append((data[at:at + 4], body))
        at += 8 + size + (size & 1)
    return found


def _chunk(name: bytes, body: bytes) -> bytes:
    return name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) & 1)


class _Frame:
    """One picture of the file: its place on the canvas and the still WebP that Android gets."""

    def __init__(self, chunks: list[tuple[bytes, bytes]], x: int = 0, y: int = 0, duration: int = 0,
                 clear: bool = False, blend: bool = False):
        self.x, self.y, self.duration, self.clear, self.blend = x, y, duration, clear, blend
        name, body = next(((n, b) for n, b in chunks if n in (b"VP8 ", b"VP8L")), (b"", b""))
        alpha = next((b for n, b in chunks if n == b"ALPH"), None) if name == b"VP8 " else None
        if name == b"VP8 " and len(body) >= 10 and body[3:6] == b"\x9d\x01\x2a":
            w, h = struct.unpack_from("<HH", body, 6)
            self.size, self.alpha = (w & 0x3FFF, h & 0x3FFF), alpha is not None
        elif name == b"VP8L" and len(body) >= 5 and body[0] == 0x2F:
            bits = int.from_bytes(body[1:5], "little")
            self.size, self.alpha = ((bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1), bool(bits >> 28 & 1)
        else:
            raise SyntaxError("a WebP frame without a picture")
        parts = _chunk(name, body)
        if alpha is not None:
            w, h = self.size
            head = struct.pack("<I", ALPHA) + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
            parts = _chunk(b"VP8X", head) + _chunk(b"ALPH", alpha) + parts
        self.file = b"RIFF" + struct.pack("<I", len(parts) + 4) + b"WEBP" + parts


class Decoder:
    """The calls Pillow makes on _webp.WebPAnimDecoder. `decode` turns a still WebP into its RGBA bytes, or None."""

    def __init__(self, data: bytes, decode):
        self._decode = decode
        end = int.from_bytes(data[4:8], "little") + 8
        if len(data) < end:
            raise SyntaxError("the WebP file is cut short")
        chunks = _chunks(data[:end], 12)
        self._extra = {name: body for name, body in chunks if name in (b"ICCP", b"EXIF", b"XMP ")}
        head = next((body for name, body in chunks if name == b"VP8X"), None)
        self._loop = self._background = 0
        if head is not None and len(head) < 10:
            raise SyntaxError("a broken WebP header")
        if head is not None and head[0] & ANIMATION:
            self._size = _u24(head, 4) + 1, _u24(head, 7) + 1
            self._alpha = bool(head[0] & ALPHA)
            for name, body in chunks:
                if name == b"ANIM" and len(body) >= 6:
                    self._background, self._loop = struct.unpack_from("<IH", body)
            self._frames = [self._animated(body) for name, body in chunks if name == b"ANMF"]
            if not self._frames:
                raise SyntaxError("an animated WebP without frames")
        else:
            frame = _Frame(chunks)
            self._size, self._alpha, self._frames = frame.size, frame.alpha, [frame]
        self.reset()

    def _animated(self, body: bytes) -> _Frame:
        if len(body) < 16:
            raise SyntaxError("a broken WebP frame")
        flags = body[15]
        frame = _Frame(_chunks(body, 16), _u24(body, 0) * 2, _u24(body, 3) * 2, _u24(body, 12),
                       clear=bool(flags & 1), blend=not flags & 2)
        size = _u24(body, 6) + 1, _u24(body, 9) + 1
        if frame.size != size or frame.x + size[0] > self._size[0] or frame.y + size[1] > self._size[1]:
            raise SyntaxError("a WebP frame outside its picture")
        return frame

    def get_info(self) -> tuple[int, int, int, int, int, str]:
        return *self._size, self._loop, self._background, len(self._frames), "RGBA" if self._alpha else "RGBX"

    def get_chunk(self, name: str) -> bytes | None:
        return self._extra.get(name.encode())

    def reset(self) -> None:
        self._next, self._time, self._canvas = 0, 0, None

    def get_next(self) -> tuple[bytes, int] | None:
        """The next whole picture as RGBA bytes, and the time it ends at in milliseconds."""
        if self._next >= len(self._frames):
            return None
        frame = self._frames[self._next]
        pixels = self._decode(frame.file)
        if pixels is None or len(pixels) != frame.size[0] * frame.size[1] * 4:
            raise OSError("Android could not decode this WebP")
        picture = Image.frombytes("RGBA", frame.size, pixels)
        if self._canvas is None:
            self._canvas = Image.new("RGBA", self._size)
        elif self._frames[self._next - 1].clear:
            last = self._frames[self._next - 1]
            self._canvas.paste((0, 0, 0, 0), (last.x, last.y, last.x + last.size[0], last.y + last.size[1]))
        if frame.blend:
            self._canvas.alpha_composite(picture, (frame.x, frame.y))
        else:
            self._canvas.paste(picture, (frame.x, frame.y))
        self._next += 1
        self._time += frame.duration
        return self._canvas.tobytes(), self._time


def install(decode) -> None:
    """Gives Pillow's WebP reader this decoder, unless it has its own."""
    import types

    from PIL import WebPImagePlugin

    if WebPImagePlugin.SUPPORTED:
        return
    WebPImagePlugin._webp = types.SimpleNamespace(WebPAnimDecoder=lambda data: Decoder(data, decode))
    WebPImagePlugin.SUPPORTED = True
