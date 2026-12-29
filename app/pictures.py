"""
Opens the pictures that come from outside: the user's files, a song's cover, a photo from the phone.

Pillow looks at a file's content, not its name, and tries every format it knows, so a TIFF, a PSD or an EPS named
"x.gif" would still reach those decoders. The app only uses the formats below, and only their decoders run here.
"""
from __future__ import annotations

from PIL import Image

FORMATS = ("GIF", "PNG", "JPEG", "WEBP", "BMP")  # PNG reads APNG too, and JPEG the MPO photos some phones take


def open_picture(source) -> Image.Image:
    """Image.open for a path or a file object. Any other format is an UnidentifiedImageError (an OSError)."""
    return Image.open(source, formats=FORMATS)
