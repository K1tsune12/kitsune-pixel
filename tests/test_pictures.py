import io
import re
from pathlib import Path

import pytest
from PIL import Image, UnidentifiedImageError

from app.library import Library
from app.pictures import FORMATS, open_picture

RED = Image.new("RGB", (8, 8), (255, 0, 0))


def _bytes(kind: str, **options) -> bytes:
    buffer = io.BytesIO()
    RED.save(buffer, format=kind, **options)
    return buffer.getvalue()


@pytest.mark.parametrize("kind", FORMATS)
def test_the_formats_the_app_uses_open(kind):
    with open_picture(io.BytesIO(_bytes(kind))) as picture:
        assert picture.format == kind and picture.convert("RGB").getpixel((4, 4))[0] > 240


def test_animated_png_and_phone_photos_open():
    blue = Image.new("RGB", (8, 8), (0, 0, 255))
    with open_picture(io.BytesIO(_bytes("PNG", save_all=True, append_images=[blue]))) as picture:
        assert picture.n_frames == 2
    with open_picture(io.BytesIO(_bytes("MPO", save_all=True, append_images=[blue]))) as picture:
        assert picture.convert("RGB").getpixel((4, 4))[0] > 240


@pytest.mark.parametrize("kind", ["TIFF", "TGA", "PPM", "ICO", "EPS", "PCX", "SGI"])
def test_another_format_behind_a_gif_name_is_turned_away(kind, tmp_path):
    data = _bytes(kind)
    with pytest.raises(UnidentifiedImageError):
        open_picture(io.BytesIO(data))
    library = Library(tmp_path)
    with pytest.raises(ValueError):
        library.import_bytes("cat.gif", data)
    assert not library.items() and not list(library.items_dir.iterdir())  # nothing of it stays behind


def test_no_module_opens_a_picture_around_the_rule():
    allowed = {"pictures.py", "models.py"}  # models.py reads back the GIFs it has just drawn
    app = Path(__file__).parent.parent / "app"
    found = {path.name for path in app.glob("*.py") if re.search(r"\bImage\.open\(", path.read_text("utf-8"))}
    assert found <= allowed
