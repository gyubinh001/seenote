"""Image quality gate and zoom-crop helpers (OpenCV + Pillow, no OCR model).

This module never reads the document. It only measures how sharp the photo is
and cuts an enlarged, lightly sharpened crop so that VisionPsy2 can take a
second look at a small region (amount box, header, return-policy line).
"""
from __future__ import annotations

import io
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageFilter

# Laplacian variance on a 1000-px-wide grey copy of the photo.
# Clear synthetic phone photos in samples/ score ~1,100-1,300; the out-of-focus
# gas bill scores ~235. 600 sits comfortably between the two groups.
SHARPNESS_SOFT_THRESHOLD = 600.0
BRIGHTNESS_DARK_THRESHOLD = 90.0
MIN_SIDE_THRESHOLD = 480


def quality_report(img: Image.Image) -> dict:
    """Measure sharpness, brightness and size; return flags and a plain verdict."""
    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    scale = 1000.0 / max(w, h) if max(w, h) > 0 else 1.0
    if scale < 1.0:
        small = cv2.resize(rgb, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        small = rgb
    grey = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    lap_var = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    gx = cv2.Sobel(grey, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(grey, cv2.CV_64F, 0, 1, ksize=3)
    tenengrad = float((gx * gx + gy * gy).mean())
    brightness = float(grey.mean())
    flags = []
    if lap_var < SHARPNESS_SOFT_THRESHOLD:
        flags.append("soft_photo")
    if brightness < BRIGHTNESS_DARK_THRESHOLD:
        flags.append("dark_photo")
    if min(w, h) < MIN_SIDE_THRESHOLD:
        flags.append("low_resolution")
    return {
        "width": w,
        "height": h,
        "sharpness_laplacian_var": round(lap_var, 1),
        "tenengrad": round(tenengrad, 1),
        "brightness": round(brightness, 1),
        "sharpness_threshold": SHARPNESS_SOFT_THRESHOLD,
        "verdict": "soft" if "soft_photo" in flags else "sharp",
        "flags": flags,
    }


def crop_zoom(img: Image.Image, box_rel: tuple[float, float, float, float],
              target_width: int = 1450, sharpen: bool = True) -> tuple[Image.Image, dict]:
    """Crop a relative box, enlarge it and apply a light unsharp mask.

    Returns the crop and the absolute pixel box used (for the UI overlay).
    """
    w, h = img.size
    x0 = int(max(0, min(w, round(box_rel[0] * w))))
    y0 = int(max(0, min(h, round(box_rel[1] * h))))
    x1 = int(max(0, min(w, round(box_rel[2] * w))))
    y1 = int(max(0, min(h, round(box_rel[3] * h))))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError(f"empty crop box {box_rel}")
    crop = img.crop((x0, y0, x1, y1)).convert("RGB")
    scale = round(max(1.25, min(2.4, target_width / max(1, crop.width))), 2)
    crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.Resampling.LANCZOS)
    if sharpen:
        crop = crop.filter(ImageFilter.UnsharpMask(radius=2.2, percent=90, threshold=2))
    return crop, {"box_px": [x0, y0, x1, y1], "scale": scale}


def image_to_jpeg_bytes(img: Image.Image, quality: int = 92) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def round_roi(roi: Optional[dict]) -> Optional[dict]:
    if not roi:
        return None
    return roi
