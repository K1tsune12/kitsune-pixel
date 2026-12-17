import base64
import datetime as dt
import io

import pytest
from PIL import Image

from app import convert, live, night, samples


def _gif(frames, durations):
    buffer = io.BytesIO()
    frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=0,
                   disposal=2)
    return buffer.getvalue()


@pytest.fixture
def stripes(tmp_path):
    """A 40x20 animation: left half red, right half blue, 6 frames of 50 ms."""
    frames = []
    for i in range(6):
        img = Image.new("RGB", (40, 20), (0, 0, 0))
        img.paste((255, 0, 0), (0, 0, 20, 20))
        img.paste((0, 0, 255), (20, 0, 40, 20))
        img.putpixel((i, 0), (0, 255, 0))
        frames.append(img)
    path = tmp_path / "stripes.gif"
    path.write_bytes(_gif(frames, [50] * 6))
    return str(path)


def test_normalize_clamps_garbage():
    p = convert.normalize_params({"zoom": "abc", "speed": 99, "colors": 7, "fit": "nope", "rotate": 450,
                                  "background": "zz", "trim_start": -5, "brightness": float("nan")})
    assert p["zoom"] == 1.0
    assert p["speed"] == 8.0
    assert p["colors"] == "auto"
    assert p["fit"] == "fill"
    assert p["rotate"] == 90
    assert p["background"] == "#000000"
    assert p["trim_start"] == 0
    assert p["brightness"] == 1.0


def test_crop_box_fill_and_pan():
    p = convert.normalize_params({"fit": "fill"})
    assert convert.crop_box(40, 20, p) == (10.0, 0.0, 30.0, 20.0)
    p = convert.normalize_params({"fit": "fill", "pan_x": -1})
    assert convert.crop_box(40, 20, p) == (0.0, 0.0, 20.0, 20.0)
    p = convert.normalize_params({"fit": "fill", "zoom": 2, "pan_x": 1, "pan_y": 1})
    assert convert.crop_box(40, 20, p) == (30.0, 10.0, 40.0, 20.0)


def test_render_panel_size_and_colors(stripes):
    source = convert.decode(stripes)
    for panel in ((16, 16), (32, 32)):
        rendered = convert.render(source, panel, {"fit": "stretch", "resample": "pixel"})
        assert rendered.frames[0].size == panel
        assert len(rendered.frames) == 6
        left = rendered.frames[0].getpixel((1, panel[1] // 2))
        right = rendered.frames[0].getpixel((panel[0] - 2, panel[1] // 2))
        assert left[0] > 200 and left[2] < 50
        assert right[2] > 200 and right[0] < 50
        with Image.open(io.BytesIO(rendered.gif)) as gif:
            assert gif.size == panel
            # Pillow merges frames that came out identical and adds up their delays
            total = 0
            for index in range(gif.n_frames):
                gif.seek(index)
                total += gif.info["duration"]
            assert total == 300


def test_fit_letterboxes_with_background(stripes):
    source = convert.decode(stripes)
    rendered = convert.render(source, (32, 32), {"fit": "fit", "background": "#00ff00", "resample": "pixel"})
    assert rendered.frames[0].getpixel((16, 0))[1] > 200  # top bar is the background
    assert rendered.frames[0].getpixel((16, 16))[1] < 60


def test_timing_speed_trim_boomerang(stripes):
    source = convert.decode(stripes)
    fast = convert.render(source, (16, 16), {"speed": 2})
    # 25 ms frames are merged, the loop keeps its length (300 ms / 2)
    assert sum(fast.durations) == pytest.approx(150, abs=2)
    assert min(fast.durations) >= convert.MIN_FRAME_MS
    trimmed = convert.render(source, (16, 16), {"trim_start": 1, "trim_end": 4})
    assert len(trimmed.frames) == 3
    boom = convert.render(source, (16, 16), {"boomerang": True})
    assert len(boom.frames) == 6 + 4


def test_gif_color_tables_are_equal(stripes):
    """The device drops frames whose color tables differ in size."""
    source = convert.decode(stripes)
    rendered = convert.render(source, (32, 32), {"colors": 16})
    with Image.open(io.BytesIO(rendered.gif)) as gif:
        sizes = set()
        for index in range(gif.n_frames):
            gif.seek(index)
            sizes.add(len(gif.getpalette() or []))
    assert len(sizes) == 1


def test_still_image(tmp_path):
    path = tmp_path / "still.png"
    Image.new("RGB", (100, 50), (10, 200, 30)).save(path)
    rendered = convert.render(convert.decode(str(path)), (32, 32), {})
    assert len(rendered.frames) == 1
    assert rendered.durations == [convert.DEFAULT_FRAME_MS]


def test_starters_decode():
    for name, build in samples.STARTERS:
        data = build()
        with Image.open(io.BytesIO(data)) as img:
            assert img.format == "GIF", name


def test_upscale(stripes):
    rendered = convert.render(convert.decode(stripes), (16, 16), {})
    with Image.open(io.BytesIO(convert.upscale_gif(rendered, 10))) as big:
        assert big.size == (160, 160)


def test_led_gamma_darkens_mid_tones_only_in_the_gif(stripes):
    path = stripes
    source = convert.decode(path)
    img = Image.new("RGB", (8, 8), (255, 120, 30))
    plain = convert.render(convert.Source([img.convert("RGBA")], [100], 8, 8), (8, 8), {"gamma": 1.0})
    corrected = convert.render(convert.Source([img.convert("RGBA")], [100], 8, 8), (8, 8), {"gamma": 2.2})
    # the preview is the same, the file sent to the panel is corrected
    assert plain.frames[0].getpixel((0, 0)) == corrected.frames[0].getpixel((0, 0)) == (255, 120, 30)
    with Image.open(io.BytesIO(corrected.gif)) as gif:
        r, g, b = gif.convert("RGB").getpixel((0, 0))
    assert r == 255 and 45 <= g <= 55 and b <= 3
    assert source.frames


def _moving_blob_source():
    from PIL import ImageDraw
    frames = []
    for i in range(6):
        img = Image.new("RGBA", (200, 200), (235, 215, 205, 255))  # a light plain background
        ImageDraw.Draw(img).ellipse((10 + i * 30, 20 + i * 25, 50 + i * 30, 60 + i * 25), fill=(150, 80, 200, 255))
        frames.append(img)
    return convert.Source(frames=frames, durations=[80] * 6, width=200, height=200)


def test_cutout_turns_the_plain_background_into_the_background_color():
    source = _moving_blob_source()
    plain = convert.render(source, (32, 32), {})
    cut = convert.render(source, (32, 32), {"cutout": True})
    assert max(plain.frames[0].getpixel((31, 31))) > 100  # the light background lights the LEDs
    assert cut.frames[0].getpixel((31, 31)) == (0, 0, 0)  # gone with cutout


def test_follow_keeps_the_drawing_big_while_it_moves():
    source = _moving_blob_source()

    def lit(frame):
        return sum(1 for px in frame.get_flattened_data() if max(px) > 40)

    still = convert.render(source, (32, 32), {"cutout": True})
    follow = convert.render(source, (32, 32), {"cutout": True, "follow": True})
    assert lit(follow.frames[0]) > 3 * lit(still.frames[0])
    assert convert.normalize_params({"follow": 1, "cutout": 0})["follow"] is True


@pytest.mark.parametrize("kind", ["gradient", "blob"])
def test_fast_auto_colors_picks_what_idotmatrix_would(kind):
    from PIL import ImageDraw
    from idotmatrix.modules.gif import GifModule
    frames = []
    for i in range(8):
        img = Image.new("RGB", (32, 32))
        draw = ImageDraw.Draw(img)
        if kind == "gradient":
            for x in range(32):
                draw.line((x, 0, x, 31), fill=(x * 8, (x * 3 + i * 20) % 256, 255 - x * 7))
        else:
            draw.ellipse((i * 2, 4, 14 + i * 2, 20), fill=(160, 80, 220))
            draw.ellipse((4 + i, 6, 9 + i, 11), fill=(255, 255, 255))
        frames.append(img)
    colors, reduced = convert._auto_colors(frames, max_color_error=4.0)
    _, expected, _ = GifModule.__new__(GifModule)._encode_gif_auto(frames, [80] * 8, 4.0)
    assert colors == expected
    assert len(reduced) == 8 and reduced[0].mode == "P"


def test_a_heavy_live_screen_is_sent_as_changes_only():
    """The display stands still while it receives a GIF: a night of fireflies (39 KB) froze it for 5 seconds."""
    when = dt.datetime(2026, 12, 17, 0, 50)
    sky = {"kind": "cloudy", "temp": 14, "isDay": False}
    frames, durations = live.fox_clock_frames(when, scene="full", weather_data=sky)
    gif, preview = live.encode(frames, durations, (32, 32), 2.2)
    assert len(frames) == night.FRAMES and len(gif) < 12_000
    lut = [round(255 * (i / 255) ** 2.2) for i in range(256)]
    with Image.open(io.BytesIO(gif)) as sent:
        assert sent.n_frames == len(frames)
        for index, expected in enumerate(preview["frames"]):  # not a pixel is lost on the way
            sent.seek(index)
            assert sent.info["duration"] == durations[index]
            assert sent.convert("RGB").tobytes() == bytes(lut[v] for v in base64.b64decode(expected))


def test_a_light_live_screen_keeps_whole_frames():
    frames, durations = live.fox_clock_frames(dt.datetime(2026, 12, 17, 15, 50), scene="full")
    gif, _ = live.encode(frames, durations, (32, 32), 2.2)
    assert len(gif) < convert.LIGHT_ABOVE
    assert gif[gif.index(b"\x21\xf9\x04") + 3] >> 2 & 7 == 2  # each frame wipes the one before, as always
