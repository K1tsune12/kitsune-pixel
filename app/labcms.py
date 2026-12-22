"""
The one thing the app and idotmatrix ask of PIL.ImageCms: sRGB pictures turned into 8-bit CIE LAB, to score how far a
GIF with fewer colors is from the original. Pillow on Android (Chaquopy) is built without littleCMS, so there this
module stands in for ImageCms (see install()). It does littleCMS's own math: sRGB adapted to D50 with Bradford, LAB
against the D50 white, stored as Pillow's LAB mode (L scaled to 0..255, a and b offset by 128).

Every distinct color is worked out once and kept, and the panels' pictures have few colors, so it is quick enough.
"""
from __future__ import annotations

import sys
import types

from PIL import Image

# sRGB to XYZ, adapted to D50 (Bradford), as littleCMS builds its sRGB profile
_M = ((0.4360747, 0.3850649, 0.1430804),
      (0.2225045, 0.7168786, 0.0606169),
      (0.0139322, 0.0971045, 0.7141733))
_WHITE = (0.9642, 1.0, 0.8249)
_LINEAR = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (i / 255 for i in range(256))]
_CACHE: dict[tuple[int, int, int], tuple[int, int, int]] = {}
_CACHE_LIMIT = 1 << 18


def _f(t: float) -> float:
    return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29


def _clip(value: float) -> int:
    return 0 if value < 0 else 255 if value > 255 else int(value + 0.5)


def lab8(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """One sRGB color as Pillow's 8-bit LAB."""
    found = _CACHE.get(rgb)
    if found is not None:
        return found
    r, g, b = (_LINEAR[c] for c in rgb)
    fx, fy, fz = (_f((m[0] * r + m[1] * g + m[2] * b) / w) for m, w in zip(_M, _WHITE))
    lab = (_clip((116 * fy - 16) * 255 / 100), _clip(500 * (fx - fy) + 128), _clip(200 * (fy - fz) + 128))
    if len(_CACHE) >= _CACHE_LIMIT:
        _CACHE.clear()
    _CACHE[rgb] = lab
    return lab


def to_lab(image: Image.Image) -> Image.Image:
    rgb = image.convert("RGB")
    out = Image.new("LAB", rgb.size)
    out.putdata([lab8(pixel) for pixel in rgb.getdata()])
    return out


# ---------- the slice of the ImageCms interface that is used ----------

class _Profile:
    def __init__(self, name: str):
        self.name = name


class _Transform:
    def __init__(self, source: _Profile, target: _Profile, in_mode: str, out_mode: str):
        if (source.name, target.name, in_mode, out_mode) != ("sRGB", "LAB", "RGB", "LAB"):
            raise NotImplementedError("only sRGB to LAB is available without littleCMS")


def createProfile(name: str, *_args) -> _Profile:  # noqa: N802 (ImageCms' names)
    return _Profile(name)


def buildTransform(source, target, in_mode, out_mode, *_args, **_kwargs) -> _Transform:  # noqa: N802
    return _Transform(source, target, in_mode, out_mode)


def applyTransform(image: Image.Image, transform: _Transform, inPlace: bool = False):  # noqa: N802, N803
    if inPlace:
        raise NotImplementedError("in place is not available without littleCMS")
    return to_lab(image)


def install() -> bool:
    """Puts this module in PIL.ImageCms' place when Pillow has no littleCMS. True when it did."""
    try:
        from PIL import _imagingcms  # noqa: F401
        return False
    except ImportError:
        pass
    shim = types.ModuleType("PIL.ImageCms")
    shim.createProfile = createProfile
    shim.buildTransform = buildTransform
    shim.applyTransform = applyTransform
    shim.__doc__ = __doc__
    sys.modules["PIL.ImageCms"] = shim
    import PIL
    PIL.ImageCms = shim
    return True
