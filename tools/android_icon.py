"""Writes the Android icons from the app's own fox (app/samples.py), so every Kitsune Pixel shows the same one.

    python tools/android_icon.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.samples import FOX, FOX_COLORS  # noqa: E402

RES = ROOT / "android" / "app" / "src" / "main" / "res"
NOTE = "<!-- written by tools/android_icon.py -->"
HEAD = '<?xml version="1.0" encoding="utf-8"?>\n' + NOTE + "\n"


def runs(wanted: str, x0: float, y0: float, size: float) -> str:
    """Path data with one rectangle per horizontal run of the wanted pixels."""
    out = []
    for y, row in enumerate(FOX):
        x = 0
        while x < len(row):
            end = x
            while end < len(row) and row[end] in wanted:
                end += 1
            if end > x:
                out.append(f"M{x0 + x * size:g},{y0 + y * size:g}h{(end - x) * size:g}v{size:g}h{(x - end) * size:g}z")
            x = max(end, x + 1)
    return "".join(out)


def vector(dp: int, view: int, paths: str) -> str:
    return (f'{HEAD}<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            f'    android:width="{dp}dp" android:height="{dp}dp"\n'
            f'    android:viewportWidth="{view}" android:viewportHeight="{view}">\n{paths}</vector>\n')


def path(color: str, data: str) -> str:
    return f'    <path android:fillColor="{color}" android:pathData="{data}" />\n'


def write(name: str, text: str) -> None:
    target = RES / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(target.relative_to(ROOT))


def main() -> None:
    # an adaptive icon is 108 wide and launchers may cut it down to the middle 66
    place = (108 - 16 * 3.5) / 2, (108 - 16 * 3.5) / 2 + 1, 3.5
    colors = "".join(path("#%02X%02X%02X" % rgb, runs(key, *place)) for key, rgb in FOX_COLORS.items())
    write("drawable/ic_launcher_fox.xml", vector(108, 108, colors))
    solid = "".join(key for key in FOX_COLORS if key != "K")  # one color: the eyes and the nose are holes
    write("drawable/ic_launcher_mono.xml", vector(108, 108, path("#FFFFFF", runs(solid, *place))))
    write("drawable/ic_notif.xml", vector(24, 16, path("#FFFFFF", runs(solid, 0, 0, 1))))
    write("drawable/ic_launcher_night.xml", HEAD + (
        '<shape xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <gradient android:type="radial" android:gradientRadius="62%p" android:centerX="0.5" android:centerY="0.5"\n'
        '        android:startColor="#3A2016" android:endColor="#0C0A10" />\n</shape>\n'))
    write("mipmap-anydpi-v26/ic_launcher.xml", HEAD + (
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@drawable/ic_launcher_night" />\n'
        '    <foreground android:drawable="@drawable/ic_launcher_fox" />\n'
        '    <monochrome android:drawable="@drawable/ic_launcher_mono" />\n</adaptive-icon>\n'))


if __name__ == "__main__":
    main()
