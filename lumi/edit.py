"""Changing a picture: tones and colour with NumPy, turning and cutting with Pillow. No window needed.

An edit is a dict; the picture on disk is never touched. Order: flip, quarter turns, straighten, crop, tones."""
import math
import os

import numpy as np
from PIL import Image, ImageEnhance

LIGHT = (("exposure", "Exposure"), ("contrast", "Contrast"), ("highlights", "Highlights"), ("shadows", "Shadows"))
COLOUR = (("temperature", "Temperature"), ("tint", "Tint"), ("vibrance", "Vibrance"), ("saturation", "Saturation"))
NEUTRAL = dict({k: 0 for k, _ in LIGHT + COLOUR}, quarter=0, flip_h=False, flip_v=False, angle=0.0, crop=None)
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".jpe": "JPEG", ".png": "PNG", ".webp": "WEBP",
           ".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP"}


def neutral():
    return dict(NEUTRAL)


def is_neutral(e):
    return e == NEUTRAL


# ---- geometry
def inscribed(w, h, degrees):
    """Largest upright rectangle of the shape w:h that fits inside a w x h picture turned by `degrees`."""
    a = math.radians(abs(degrees))
    s, c = math.sin(a), math.cos(a)
    k = min(w / (w * c + h * s), h / (w * s + h * c))
    return w * k, h * k


def frame_size(w, h, e):
    """Size of the picture after turning and straightening, before the crop."""
    if e["quarter"] % 2:
        w, h = h, w
    if e["angle"]:
        w, h = inscribed(w, h, e["angle"])
    return max(1, int(w)), max(1, int(h))


def output_size(w, h, e):
    w, h = frame_size(w, h, e)
    if e["crop"]:
        w, h = max(1, round(w * e["crop"][2])), max(1, round(h * e["crop"][3]))
    return w, h


def geometry(im, e, crop=True, fast=False):
    if e["flip_h"]:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if e["flip_v"]:
        im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    turn = {1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180, 3: Image.Transpose.ROTATE_90}
    if e["quarter"] % 4:
        im = im.transpose(turn[e["quarter"] % 4])          # quarter turns go clockwise
    if e["angle"]:
        w, h = inscribed(im.width, im.height, e["angle"])
        turned = im.rotate(-e["angle"], resample=Image.Resampling.BILINEAR if fast else Image.Resampling.BICUBIC,
                           expand=True)
        left, top = (turned.width - int(w)) // 2, (turned.height - int(h)) // 2
        im = turned.crop((left, top, left + max(1, int(w)), top + max(1, int(h))))
    if crop and e["crop"]:
        x, y, w, h = e["crop"]
        left, top = round(x * im.width), round(y * im.height)
        im = im.crop((left, top, left + max(1, round(w * im.width)), top + max(1, round(h * im.height))))
    return im


# ---- tones and colour
def curves(e):
    """One 256-entry table per channel."""
    x = np.linspace(0.0, 1.0, 256, dtype=np.float32)
    y = x * 2.0 ** (e["exposure"] / 100.0 * 0.9)
    y = np.clip(y, 0.0, 1.0)
    y = y + e["highlights"] / 100.0 * 0.22 * 6.75 * y * y * (1 - y)
    y = y + e["shadows"] / 100.0 * 0.22 * 6.75 * y * (1 - y) * (1 - y)
    c = e["contrast"] / 100.0
    if c > 0:
        y = y + c * 0.8 * (y * y * (3 - 2 * y) - y)     # an S curve keeps the ends
    else:
        y = 0.5 + (y - 0.5) * (1 + c * 0.6)
    t, g = e["temperature"] / 100.0, e["tint"] / 100.0
    gains = (1 + 0.22 * t + 0.05 * g, 1 - 0.16 * g, 1 - 0.22 * t + 0.05 * g)
    return [np.clip(y * k * 255.0 + 0.5, 0, 255).astype(np.uint8) for k in gains]


def _vibrance(rgb, amount):
    """Move dull colours more than vivid ones. rgb: Pillow RGB image."""
    a = np.asarray(rgb)
    r, g, b = a[:, :, 0].astype(np.int16), a[:, :, 1].astype(np.int16), a[:, :, 2].astype(np.int16)
    spread = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    luma = ((r * 77 + g.astype(np.uint16) * 150 + b * 29).astype(np.uint16) >> 8).astype(np.int16)
    # factor in 1/64 steps: 64 * (1 + amount * (1 - spread / 255))
    factor = (64 + amount * 64 * (1 - np.arange(256) / 255.0)).round().astype(np.int16)[spread]
    out = np.empty(a.shape, np.uint8)
    for i, c in enumerate((r, g, b)):
        c -= luma
        c *= factor                      # at most 255 * 128 = 32640
        c >>= 6
        c += luma
        np.clip(c, 0, 255, out=c)
        out[:, :, i] = c
    return Image.fromarray(out, "RGB")


def tones(im, e, strip=1024):
    """A new image with the light and colour settings applied; transparency is kept."""
    table = np.concatenate(curves(e)).tolist()
    sat, vib = e["saturation"] / 100.0, e["vibrance"] / 100.0
    out = Image.new(im.mode, im.size)
    for top in range(0, im.height, strip):          # in strips: large photos need little extra memory
        part = im.crop((0, top, im.width, min(im.height, top + strip)))
        alpha = part.getchannel("A") if part.mode == "RGBA" else None
        rgb = part.convert("RGB").point(table)
        if vib:
            rgb = _vibrance(rgb, vib)
        if sat:
            rgb = ImageEnhance.Color(rgb).enhance(1.0 + sat)
        if alpha:
            rgb.putalpha(alpha)
        out.paste(rgb, (0, top))
    return out


def render(im, e, crop=True, fast=False):
    """fast: for the preview while a slider moves."""
    out = geometry(im, e, crop, fast)
    if any(e[k] for k, _ in LIGHT + COLOUR):
        out = tones(out, e)
    return out


# ---- saving
def copy_name(path):
    """photo.jpg -> photo-edited.jpg, never an existing file. Kinds Lumi cannot write become PNG."""
    stem, ext = os.path.splitext(path)
    if ext.lower() not in FORMATS:
        ext = ".png"
    name, n = f"{stem}-edited{ext}", 2
    while os.path.exists(name):
        name, n = f"{stem}-edited-{n}{ext}", n + 1
    return name


def save(im, e, target, original=None):
    """Full-size render written to `target`, keeping the photo's EXIF data and colour profile."""
    ext = os.path.splitext(target)[1].lower()
    if ext not in FORMATS:
        raise ValueError("Use a name ending in .jpg, .png, .webp, .tif or .bmp")
    kind = FORMATS[ext]
    out = render(im, e)
    options = {}
    try:
        with Image.open(original) as src:
            exif = src.getexif()
            if exif:
                exif[274] = 1                              # the pixels are upright already
                options["exif"] = exif.tobytes()
            if src.info.get("icc_profile"):
                options["icc_profile"] = src.info["icc_profile"]
    except Exception:
        pass
    if kind == "JPEG":
        if out.mode == "RGBA":
            flat = Image.new("RGB", out.size, "white")
            flat.paste(out, mask=out.getchannel("A"))
            out = flat
        options.update(quality=93, subsampling=0)
    elif kind == "WEBP":
        options.update(quality=93)
    elif kind == "BMP":
        options = {}
    part = target + ".part"
    try:
        out.save(part, kind, **options)
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.remove(part)


# ---- turning and flipping what is on screen (flips happen first in the pipeline, hence the swaps)
def rotate(e, direction):
    """direction 1 = clockwise, -1 = the other way. A crop frame turns with the picture."""
    e["quarter"] = (e["quarter"] + direction) % 4
    if e["crop"]:
        x, y, w, h = e["crop"]
        e["crop"] = [1 - y - h, x, h, w] if direction > 0 else [y, 1 - x - w, h, w]


def flip(e, horizontal):
    key = "flip_h" if horizontal != bool(e["quarter"] % 2) else "flip_v"
    e[key] = not e[key]
    e["angle"] = -e["angle"]
    if e["crop"]:
        x, y, w, h = e["crop"]
        e["crop"] = [1 - x - w, y, w, h] if horizontal else [x, 1 - y - h, w, h]
