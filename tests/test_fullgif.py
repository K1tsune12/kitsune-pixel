"""The GIF writer Android uses: the same file the PC sends, every frame whole."""
import datetime as dt
import io

import pytest
from PIL import Image, ImageSequence

from app import convert, fullgif, live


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
