"""The GIF writer Android uses: the same file the PC sends, every frame whole."""
import datetime as dt
import io
import struct

import pytest
from PIL import Image, ImageSequence

from app import convert, fullgif, live, samples


@pytest.mark.parametrize("colors", [8, 16, 64])
def test_the_clock_comes_out_whole_and_like_the_picture(colors):
    frames, durations = live.fox_clock_frames(dt.datetime(2026, 12, 22, 20, 45))
    reduced = convert._reduce(frames, colors, True)
    gif = fullgif.save(reduced, durations, colors)
    with Image.open(io.BytesIO(gif)) as picture:
        read = []
        for frame in ImageSequence.Iterator(picture):
            assert picture.tile[0][1] == (0, 0, 32, 32)  # a cropped frame blinks on the display
            read.append(frame.convert("RGB").tobytes())
    assert read == [frame.convert("RGB").tobytes() for frame in reduced]


def test_a_still_picture():
    gif = fullgif.save([Image.new("RGB", (32, 32), (255, 0, 0)).quantize(8)], [1000], 8)
    with Image.open(io.BytesIO(gif)) as picture:
        assert picture.convert("RGB").getpixel((5, 5)) == (255, 0, 0)


def _cropped_gif():
    """What Pillow 11 made of a beating heart: only the first frame is whole, and the palette starts pale."""
    parts = []
    for size in (16, 8, 8):
        frame = Image.new("P", (size, size), 2)
        frame.putpalette([255, 190, 210, 235, 40, 90, 0, 0, 0] + [0] * 759)
        frame.paste(1, (size // 4, size // 4, size * 3 // 4, size * 3 // 4))
        parts.append(fullgif._parts(frame))
    out = [b"GIF89a", struct.pack("<HHBBB", 16, 16, 0x80 | parts[0][1], 0, 0), parts[0][0]]
    for index, (table, bits, picture) in enumerate(parts):
        at, size = (4, 8) if index else (0, 16)
        out.append(b"\x21\xf9\x04" + struct.pack("<BHBB", 2 << 2, 10, 0, 0))
        out += [b"\x2c" + struct.pack("<HHHHB", at, at, size, size, 0x80 | bits), table, picture]
    return b"".join(out) + b";"


def test_around_a_cropped_frame_it_is_black(tmp_path):
    path = tmp_path / "heart.gif"
    path.write_bytes(_cropped_gif())
    frames = convert.decode(str(path)).frames
    assert [frame.getpixel((0, 0)) for frame in frames] == [(0, 0, 0, 255)] * 3
    assert [frame.getpixel((8, 8)) for frame in frames] == [(235, 40, 90, 255)] * 3


def test_the_starters_are_whole_on_android_too(monkeypatch, tmp_path):
    before = {}
    for name, build in samples.STARTERS:
        (tmp_path / name).write_bytes(build())
        before[name] = [f.convert("RGB").tobytes() for f in convert.decode(str(tmp_path / name)).frames]
    monkeypatch.setattr(fullgif, "installed", True)
    for name, build in samples.STARTERS:
        data = build()
        with Image.open(io.BytesIO(data)) as picture:
            for _ in ImageSequence.Iterator(picture):
                assert picture.tile[0][1] == (0, 0, *picture.size)
        (tmp_path / name).write_bytes(data)
        if name != "Plasma.gif":  # more colors than a palette holds: Pillow versions pick them differently
            assert [f.convert("RGB").tobytes() for f in convert.decode(str(tmp_path / name)).frames] == before[name]


def test_a_photo_taken_upright_stands_up(tmp_path):
    photo = Image.new("RGB", (40, 20), (255, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6  # turn a quarter to the right
    photo.save(tmp_path / "photo.jpg", exif=exif)
    source = convert.decode(str(tmp_path / "photo.jpg"))
    assert (source.width, source.height) == (20, 40) == source.frames[0].size
