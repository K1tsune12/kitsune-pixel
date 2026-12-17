"""The fox is drawn in three places: the app icon (Python), the app's own page and the Decky panel. It is one fox."""
import re
from pathlib import Path

import pytest

from app import main, samples

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize("file", ["app/ui/led.js", "decky/src/index.tsx"])
def test_every_fox_is_the_icons(file):
    text = (ROOT / file).read_text(encoding="utf-8")
    rows = re.findall(r'"([.A-Z]{16})"', re.search(r"const FOX = \[(.*?)\];", text, re.S)[1])
    assert rows == samples.FOX


def test_the_pages_fox_has_the_icons_colors():
    text = (ROOT / "app/ui/led.js").read_text(encoding="utf-8")
    block = re.search(r"const FOX_COLORS = \{(.*?)\};", text, re.S)[1]
    colors = {k: tuple(map(int, v.split(","))) for k, v in re.findall(r"(\w): \[([\d, ]+)\]", block)}
    assert colors == samples.FOX_COLORS


def test_the_window_icon_follows_the_current_fox(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "LINUX", True)
    samples.fox_frame(classic=True).save(tmp_path / "icon.png")  # what an older version left there
    from PIL import Image
    with Image.open(main._window_icon(tmp_path)) as icon:
        assert icon.size == (256, 256)
        assert icon.convert("RGBA").resize((16, 16), 0).tobytes() == samples.fox_frame(transparent=True).tobytes()
