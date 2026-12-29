"""The WebP decoder Android uses, next to libwebp's own. Here Pillow decodes the single frames, as Android does there."""
import io
import random

import pytest
from PIL import Image, ImageChops, ImageDraw, WebPImagePlugin, features

from app import webp

pytestmark = pytest.mark.skipif(not features.check("webp"), reason="this Pillow has no libwebp to compare with")
libwebp = getattr(WebPImagePlugin, "_webp", None)
calls = []


def decode(data: bytes) -> bytes:
    """One still picture in, its RGBA bytes out: what KpBridge.webp does."""
    calls.append(data)
    name = data[12:16]
    assert data[:4] == b"RIFF" and int.from_bytes(data[4:8], "little") == len(data) - 8 and b"ANMF" not in data[:64]
    assert name in (b"VP8 ", b"VP8L", b"VP8X")
    decoder = libwebp.WebPAnimDecoder(data)
    return decoder.get_next()[0]


def _shapes(alpha: bool, count: int = 6) -> list[Image.Image]:
    rng = random.Random(7)
    frames = []
    for index in range(count):
        frame = Image.new("RGBA", (61, 47), (0, 0, 0, 0) if alpha else (30, 60, 90, 255))
        draw = ImageDraw.Draw(frame)
        for _ in range(3):
            x, y = rng.randrange(50), rng.randrange(36)
            draw.ellipse((x, y, x + 14, y + 11), fill=(*(rng.randrange(256) for _ in range(3)),
                                                       rng.choice((90, 180, 255)) if alpha else 255))
        frames.append(frame if alpha else frame.convert("RGB"))
    return frames


def _file(frames, **options) -> bytes:
    buffer = io.BytesIO()
    frames[0].save(buffer, "WEBP", save_all=len(frames) > 1, append_images=frames[1:], **options)
    return buffer.getvalue()


def _visible_gap(a: bytes, b: bytes, size) -> int:
    """The biggest difference on black, where a see-through pixel's own color does not count."""
    black = Image.new("RGBA", size, (0, 0, 0, 255))
    a, b = (Image.alpha_composite(black, Image.frombytes("RGBA", size, x)).convert("RGB") for x in (a, b))
    return max(high for _, high in ImageChops.difference(a, b).getextrema())


@pytest.mark.parametrize("alpha", [False, True])
@pytest.mark.parametrize("options", [{"lossless": True}, {"quality": 80}, {"quality": 60, "allow_mixed": True},
                                     {"lossless": True, "minimize_size": True}, {"lossless": True, "kmax": 0},
                                     {"lossless": True, "kmin": 50, "kmax": 100}])
@pytest.mark.parametrize("count", [1, 6])
def test_every_frame_is_like_libwebps(alpha, options, count):
    data = _file(_shapes(alpha, count), **options, **({"duration": [40, 90, 120, 33, 200, 70], "loop": 3} if count > 1 else {}))
    real, ours = libwebp.WebPAnimDecoder(data), webp.Decoder(data, decode)
    info = real.get_info()
    size, rest = (info[0], info[1:]) if isinstance(info[0], tuple) else (info[:2], info[2:])
    found = ours.get_info()
    assert found[:2] == size and found[4] == rest[-2] == count and found[5] == rest[-1]
    if count > 1:
        assert found[2] == 3 == rest[0]
    for _ in range(2):  # and once more after going back to the start
        for _ in range(count):
            (a, end_a), (b, end_b) = real.get_next(), ours.get_next()
            assert end_a == end_b
            assert _visible_gap(a, b, size) <= 2
        assert ours.get_next() is None
        real.reset()
        ours.reset()


def test_a_frame_that_clears_its_place_and_one_that_does_not_blend():
    """Pillow writes neither, other programs do."""
    red, dot = Image.new("RGBA", (8, 8), (255, 0, 0, 255)), Image.new("RGBA", (4, 4), (0, 0, 255, 128))

    def part(picture, x, y, flags):
        body = _file([picture], lossless=True, exact=True)[12:]
        if body[:4] == b"VP8X":
            body = body[18:]
        place = b"".join((v).to_bytes(3, "little") for v in (x // 2, y // 2, picture.width - 1, picture.height - 1, 50))
        return webp._chunk(b"ANMF", place + bytes([flags]) + body)

    def movie(*parts):
        head = webp._chunk(b"VP8X", bytes([0x12, 0, 0, 0, 7, 0, 0, 7, 0, 0])) + webp._chunk(b"ANIM", bytes(6))
        body = b"WEBP" + head + b"".join(parts)
        return b"RIFF" + len(body).to_bytes(4, "little") + body

    data = movie(part(red, 0, 0, 0), part(dot, 2, 2, 1), part(dot, 0, 0, 2), part(dot, 4, 4, 0))
    real, ours = libwebp.WebPAnimDecoder(data), webp.Decoder(data, decode)
    pictures = []
    for _ in range(4):
        a, b = real.get_next()[0], ours.get_next()[0]
        assert _visible_gap(a, b, (8, 8)) <= 1
        pictures.append(Image.frombytes("RGBA", (8, 8), b))
    assert pictures[1].getpixel((3, 3))[:3] != (0, 0, 255)  # blended with the red below
    assert pictures[2].getpixel((5, 5)) == (0, 0, 0, 0)  # the second frame's place was cleared
    assert pictures[2].getpixel((1, 1)) == (0, 0, 255, 128)  # not blended


def test_broken_files_are_turned_away_before_android_sees_them():
    data = _file(_shapes(True), lossless=True)
    calls.clear()
    def whole(body):
        return b"RIFF" + (len(body) + 4).to_bytes(4, "little") + b"WEBP" + body

    for broken in (data[:len(data) // 2], data[:-1], whole(b""), whole(data[12:24]), whole(b"VP8X" + bytes(4)),
                   whole(b"VP8 " + bytes(40)), whole(data[12:-20])):
        with pytest.raises(SyntaxError):
            webp.Decoder(broken, decode)
    wide = bytearray(data)
    at = data.index(b"ANMF") + 8
    wide[at:at + 3] = b"\xff\xff\x00"  # the first frame far off the picture
    with pytest.raises(SyntaxError):
        webp.Decoder(bytes(wide), decode)
    assert not calls


def test_what_android_cannot_read_is_an_error():
    data = _file(_shapes(False, 1), lossless=True)
    for answer in (None, b"", bytes(10)):
        with pytest.raises(OSError):
            webp.Decoder(data, lambda _: answer).get_next()


def test_a_pillow_with_libwebp_keeps_it():
    before = WebPImagePlugin._webp
    webp.install(decode)
    assert WebPImagePlugin._webp is before
