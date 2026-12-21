#!/usr/bin/env python3
"""Generate the three FICTIONAL sample documents used by SeeNote's RESULTS.md.

Every name, number, address and account on these documents is invented for the
demo. No real person's document is used anywhere in this repository.

Run:  python samples/generate_samples.py
Out:  samples/01_pharmacy_envelope.jpg
      samples/02_receipt.jpg
      samples/03_gas_bill_blurry.jpg   (degraded on purpose: blur + glare + fold)
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_KR = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
FONT_MONO = "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf"


def font(size: int, mono: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(FONT_MONO if mono else FONT_KR, size)
    return f


def text(d: ImageDraw.ImageDraw, xy, s: str, size: int, fill=(25, 28, 38), bold=False, mono=False, anchor="la"):
    f = font(size, mono=mono, bold=bold)
    d.text(xy, s, font=f, fill=fill, anchor=anchor, stroke_width=(max(1, size // 28) if bold else 0), stroke_fill=fill)


def paper(w: int, h: int, tone=(250, 248, 240)) -> Image.Image:
    base = Image.new("RGB", (w, h), tone)
    # faint paper grain
    rng = np.random.default_rng(7)
    arr = np.asarray(base).astype(np.int16)
    noise = rng.normal(0, 2.2, (h, w, 1)).astype(np.int16)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def vignette(img: Image.Image, strength: float = 0.10) -> Image.Image:
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    rad = np.sqrt(((xx - cx) / (w * 0.72)) ** 2 + ((yy - cy) / (h * 0.72)) ** 2)
    mask = np.clip(1.0 - strength * rad**2.2, 0.55, 1.0)[..., None]
    arr = (np.asarray(img).astype(np.float32) * mask).clip(0, 255).astype(np.uint8)
    return Image.fromarray(arr)


# --------------------------------------------------------------------------- #
# 1) Pharmacy envelope (약봉투) — clear
# --------------------------------------------------------------------------- #
def pharmacy_envelope() -> Image.Image:
    w, h = 1000, 1400
    img = paper(w, h, tone=(249, 247, 238))
    d = ImageDraw.Draw(img)
    ink = (28, 32, 46)
    accent = (16, 118, 110)

    # header band
    d.rectangle([0, 0, w, 250], fill=(230, 245, 242))
    d.rectangle([0, 250, w, 258], fill=accent)
    # pharmacy mark (simple cross in a rounded square)
    d.rounded_rectangle([64, 64, 164, 164], radius=22, fill=accent)
    d.rectangle([104, 80, 124, 148], fill=(255, 255, 255))
    d.rectangle([80, 104, 148, 124], fill=(255, 255, 255))
    text(d, (190, 62), "햇살약국", 58, ink, bold=True)
    text(d, (190, 136), "처방·조제 복약안내 봉투", 34, accent, bold=True)
    text(d, (190, 186), "TEL 02-555-0142", 28, (90, 95, 110))

    y = 300
    rows = [
        ("환자명", "김민수"),
        ("조제일", "2026년 12월 18일"),
        ("조제번호", "2026-12-18-0042"),
        ("조제약사", "이서연"),
    ]
    for k, v in rows:
        text(d, (70, y), k, 30, (95, 100, 115))
        text(d, (300, y), v, 34, ink, bold=True)
        y += 62
    d.line([60, y + 8, w - 60, y + 8], fill=(170, 175, 185), width=3)

    y += 52
    text(d, (70, y), "처방 의약품", 34, accent, bold=True)
    y += 60
    meds = [("1. 아세트아미노펜정 500mg", "2정씩"), ("2. 아목시실린캡슐 250mg", "1캡슐씩")]
    for name, dose in meds:
        text(d, (70, y), name, 33, ink)
        text(d, (w - 70, y), dose, 33, ink, anchor="ra")
        y += 58
    d.line([60, y + 12, w - 60, y + 12], fill=(170, 175, 185), width=3)

    y += 56
    text(d, (70, y), "복용 방법", 34, accent, bold=True)
    y += 60
    text(d, (70, y), "1일 3회 · 식후 30분", 42, ink, bold=True)
    y += 74
    text(d, (70, y), "복용기간", 30, (95, 100, 115))
    text(d, (300, y), "2026.12.18 ~ 2026.12.20 (3일분)", 36, ink, bold=True)
    y += 80
    d.line([60, y, w - 60, y], fill=(170, 175, 185), width=3)

    y += 40
    d.rounded_rectangle([60, y, w - 60, y + 190], radius=26, fill=(255, 244, 214), outline=(240, 180, 60), width=4)
    text(d, (100, y + 28), "수납금액", 34, (120, 80, 10))
    text(d, (w - 100, y + 14), "8,400원", 76, (30, 30, 40), bold=True, anchor="ra")
    text(d, (100, y + 122), "영수증번호 2026-12-18-0042 · 카드결제", 28, (120, 90, 30))
    y += 240
    text(d, (w // 2, y + 30), "복약에 대해 궁금한 점은 약사에게 문의하세요.", 28, (110, 115, 130), anchor="ma")

    img = img.rotate(-0.8, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(238, 236, 228))
    return vignette(img, 0.07)


# --------------------------------------------------------------------------- #
# 2) Receipt (영수증) — clear
# --------------------------------------------------------------------------- #
def receipt() -> Image.Image:
    w, h = 860, 1400
    img = paper(w, h, tone=(252, 251, 246))
    d = ImageDraw.Draw(img)
    ink = (30, 30, 34)
    dash = (120, 120, 124)
    cx = w // 2

    text(d, (cx, 56), "푸른문구사", 58, ink, bold=True, anchor="ma")
    text(d, (cx, 136), "사업자등록번호 123-45-67890", 26, (70, 70, 76), anchor="ma")
    text(d, (cx, 176), "서울시 마포구 월드컵로 00 (가상)", 26, (70, 70, 76), anchor="ma")
    text(d, (cx, 216), "TEL 02-555-0199", 26, (70, 70, 76), anchor="ma")

    def rule(y):
        d.line([50, y, w - 50, y], fill=dash, width=3)

    rule(270)
    text(d, (60, 292), "영수증번호", 28, (80, 80, 86))
    text(d, (w - 60, 292), "20261219-0173", 30, ink, anchor="ra")
    text(d, (60, 342), "거래일시", 28, (80, 80, 86))
    text(d, (w - 60, 342), "2026-12-19 14:32", 30, ink, anchor="ra")
    rule(400)

    # table header
    text(d, (60, 424), "품명", 28, (80, 80, 86))
    text(d, (560, 424), "수량", 28, (80, 80, 86), anchor="ma")
    text(d, (w - 60, 424), "금액", 28, (80, 80, 86), anchor="ra")
    items = [("A4용지 1박스", "1", "12,900"), ("볼펜 세트 0.5mm", "1", "3,500"), ("파일철 2개입", "1", "3,600")]
    y = 480
    for name, qty, amt in items:
        text(d, (60, y), name, 32, ink)
        text(d, (560, y), qty, 32, ink, anchor="ma")
        text(d, (w - 60, y), amt, 32, ink, anchor="ra")
        y += 58
    rule(y + 10)
    y += 34
    text(d, (60, y), "합계금액", 32, ink)
    text(d, (w - 60, y), "20,000원", 40, ink, bold=True, anchor="ra")
    y += 66
    text(d, (60, y), "부가세 포함", 28, (80, 80, 86))
    text(d, (w - 60, y), "1,818원", 30, ink, anchor="ra")
    y += 58
    text(d, (60, y), "결제금액", 32, ink)
    text(d, (w - 60, y), "20,000원", 44, ink, bold=True, anchor="ra")
    y += 68
    text(d, (60, y), "결제수단", 28, (80, 80, 86))
    text(d, (w - 60, y), "신용카드", 30, ink, anchor="ra")
    y += 58
    rule(y)
    y += 34
    text(d, (cx, y), "교환·환불은 구입일로부터 14일 이내", 29, (60, 60, 66), anchor="ma")
    y += 50
    text(d, (cx, y), "감사합니다", 28, (110, 110, 116), anchor="ma")

    img = img.rotate(0.9, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(238, 236, 228))
    return vignette(img, 0.07)


# --------------------------------------------------------------------------- #
# 3) Gas bill (도시가스 납부 고지서) — clean master, then degraded (blurry)
# --------------------------------------------------------------------------- #
def gas_bill_clean() -> Image.Image:
    w, h = 1000, 1400
    img = paper(w, h, tone=(246, 248, 250))
    d = ImageDraw.Draw(img)
    ink = (24, 32, 52)
    accent = (28, 78, 150)

    d.rectangle([0, 0, w, 240], fill=(230, 239, 252))
    d.rectangle([0, 240, w, 250], fill=accent)
    d.ellipse([64, 60, 164, 160], fill=accent)
    text(d, (114, 110), "G", 64, (255, 255, 255), bold=True, anchor="mm")
    text(d, (196, 58), "푸른도시가스", 56, ink, bold=True)
    text(d, (196, 136), "도시가스 요금 납부 고지서", 34, accent, bold=True)
    text(d, (w - 70, 148), "2026년 11월분", 36, ink, bold=True, anchor="ra")

    y = 300
    left = [
        ("고객번호", "12-3456-7890"),
        ("성명", "김민수"),
        ("주소", "서울시 마포구 성산로 00 (가상)"),
        ("사용기간", "2026.11.01 ~ 2026.11.30"),
        ("사용량", "32 m³"),
    ]
    for k, v in left:
        text(d, (70, y), k, 30, (90, 100, 118))
        text(d, (300, y), v, 34, ink, bold=True)
        y += 62
    d.line([60, y + 6, w - 60, y + 6], fill=(170, 178, 192), width=3)

    y += 60
    d.rounded_rectangle([60, y, w - 60, y + 330], radius=26, fill=(255, 255, 255), outline=(150, 172, 205), width=4)
    text(d, (100, y + 30), "청구금액", 34, (70, 90, 124))
    text(d, (w - 100, y + 16), "42,380 원", 80, (18, 28, 48), bold=True, anchor="ra")
    d.line([100, y + 132, w - 100, y + 132], fill=(200, 210, 224), width=3)
    text(d, (100, y + 158), "납부기한", 34, (70, 90, 124))
    text(d, (w - 100, y + 146), "2026년 12월 31일", 54, (170, 30, 30), bold=True, anchor="ra")
    text(d, (100, y + 262), "납부방법  가상계좌 / 자동이체", 30, (70, 80, 96))

    y += 380
    text(d, (70, y), "※ 납부기한 이후 납부 시 청구금액의 3%가 가산됩니다.", 29, (60, 70, 86))
    y += 50
    text(d, (70, y), "문의전화 1544-0000 (가상)", 29, (60, 70, 86))
    return vignette(img, 0.07)


def degrade_blurry_bill(img: Image.Image) -> Image.Image:
    """Make the tricky input: out-of-focus photo with glare + a fold shadow.

    Keeps the numbers *partly* legible so a good agent must notice the doubt
    instead of confidently reading a wrong value.
    """
    rng = np.random.default_rng(19)
    w, h = img.size
    a = np.asarray(img).astype(np.float32)

    # slight warm low-light phone tint
    a[..., 0] *= 0.93
    a[..., 1] *= 0.90
    a[..., 2] *= 0.86

    # uneven lighting (shadow from the top-left to bottom-right)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 0.82 + 0.20 * np.exp(-(((xx - w * 0.72) / (w * 0.55)) ** 2 + ((yy - h * 0.45) / (h * 0.6)) ** 2))
    a *= light[..., None]

    # a diagonal fold shadow crossing the amount / due-date block
    d = (xx - w * 0.55) * 0.55 + (yy - h * 0.52)
    fold = np.exp(-(d / 26.0) ** 2)
    a *= (1.0 - 0.22 * fold)[..., None]

    # specular glare (a light reflection blob over the right half of the amount box)
    glare = np.exp(-(((xx - w * 0.78) / (w * 0.20)) ** 2 + ((yy - h * 0.315) / (h * 0.045)) ** 2))
    a = a + glare[..., None] * 120.0

    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    # defocus blur + a touch of camera shake
    img = img.filter(ImageFilter.GaussianBlur(radius=1.9))
    # motion blur: horizontal weighted kernel
    arr = np.asarray(img).astype(np.float32)
    k = [0.12, 0.18, 0.24, 0.18, 0.12, 0.08, 0.05, 0.03]
    acc = np.zeros_like(arr)
    for i, wt in enumerate(k):
        shift = i - 2
        acc += wt * np.roll(arr, shift, axis=1)
    img = Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8))

    # sensor noise + JPEG-ish softness
    arr = np.asarray(img).astype(np.float32)
    arr += rng.normal(0, 6.5, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # slightly tilted hand-held framing
    img = img.rotate(2.2, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(40, 36, 30))
    return img


def main() -> None:
    random.seed(20261221)

    p1 = pharmacy_envelope()
    p1.save(ROOT / "01_pharmacy_envelope.jpg", quality=92)

    p2 = receipt()
    p2.save(ROOT / "02_receipt.jpg", quality=92)

    clean = gas_bill_clean()
    clean.save(ROOT / "03_gas_bill_clean.jpg", quality=92)
    blurry = degrade_blurry_bill(clean)
    blurry.save(ROOT / "03_gas_bill_blurry.jpg", quality=88)
    print("wrote samples to", ROOT)


if __name__ == "__main__":
    main()
