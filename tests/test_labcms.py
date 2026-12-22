"""The LAB conversion that stands in for littleCMS on Android must score colors like ImageCms does."""
import random

from PIL import Image, ImageCms

from app import labcms


def test_lab_matches_littlecms_within_rounding():
    transform = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), ImageCms.createProfile("LAB"), "RGB", "LAB")
    rng = random.Random(7)
    picture = Image.new("RGB", (64, 64))
    picture.putdata([tuple(rng.randrange(256) for _ in range(3)) for _ in range(64 * 64)])
    # compared band by band: tobytes() packs a and b as signed bytes, where 127 and 128 land far apart
    real = b"".join(band.tobytes() for band in ImageCms.applyTransform(picture, transform).split())
    ours = b"".join(band.tobytes() for band in labcms.applyTransform(picture, labcms.buildTransform(
        labcms.createProfile("sRGB"), labcms.createProfile("LAB"), "RGB", "LAB")).split())
    assert max(abs(a - b) for a, b in zip(real, ours)) <= 1
    assert sum(a != b for a, b in zip(real, ours)) < len(real) * 0.1


def test_install_leaves_a_real_imagecms_alone():
    assert labcms.install() is False
