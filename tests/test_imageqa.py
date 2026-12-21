import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from seenote.imageqa import (SHARPNESS_SOFT_THRESHOLD, crop_zoom, quality_report)


def _sharp_doc() -> Image.Image:
    img = Image.new("RGB", (800, 1000), (250, 248, 240))
    d = ImageDraw.Draw(img)
    for y in range(80, 920, 46):
        d.rectangle([60, y, 740, y + 16], fill=(25, 28, 38))
        d.rectangle([60, y + 22, 240 + (y % 200), y + 30], fill=(90, 95, 110))
    d.rectangle([60, 950, 400, 990], fill=(200, 60, 40))
    return img


def _blur(img: Image.Image) -> Image.Image:
    return img.filter(ImageFilter.GaussianBlur(radius=4.5))


def test_sharp_vs_blurry_verdict():
    sharp = quality_report(_sharp_doc())
    blurry = quality_report(_blur(_sharp_doc()))
    assert sharp["verdict"] == "sharp" and "soft_photo" not in sharp["flags"]
    assert blurry["verdict"] == "soft" and "soft_photo" in blurry["flags"]
    assert blurry["sharpness_laplacian_var"] < sharp["sharpness_laplacian_var"]
    assert blurry["sharpness_laplacian_var"] < SHARPNESS_SOFT_THRESHOLD < sharp["sharpness_laplacian_var"]


def test_quality_report_dark_and_small_flags():
    dark = _sharp_doc().point(lambda v: int(v * 0.2))
    q = quality_report(dark)
    assert "dark_photo" in q["flags"]
    small = _sharp_doc().resize((300, 380))
    assert "low_resolution" in quality_report(small)["flags"]


def test_crop_zoom_box_and_scale():
    img = _sharp_doc()
    crop, roi = crop_zoom(img, (0.1, 0.2, 0.9, 0.5))
    assert roi["box_px"] == [80, 200, 720, 500]
    assert crop.width >= 1450 or roi["scale"] == 2.4
    assert crop.width == int(640 * roi["scale"])
    assert roi["scale"] >= 1.25
