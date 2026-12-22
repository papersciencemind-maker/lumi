"""Changing a picture: tones and colour with NumPy, turning and cutting with Pillow. No window needed.

An edit is a dict; the picture on disk is never touched. Order: flip, quarter turns, straighten, crop, then
tone tables (light, colour, curves), HSL, vibrance, saturation. The "curve" and "hsl" entries are replaced,
never changed in place, so that copies of an edit stay what they were."""
import copy
import functools
import math
import os

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from . import markup

LIGHT = (("exposure", "Exposure"), ("contrast", "Contrast"), ("highlights", "Highlights"), ("shadows", "Shadows"),
         ("whites", "Whites"), ("blacks", "Blacks"))
COLOUR = (("temperature", "Temperature"), ("tint", "Tint"), ("vibrance", "Vibrance"), ("saturation", "Saturation"))
EFFECTS = (("texture", "Texture"), ("clarity", "Clarity"), ("vignette", "Vignette"), ("grain", "Grain"),
           ("sharpen", "Sharpen"), ("denoise", "Denoise"))
WHOLE = (0.0, 0.0, 1.0, 1.0)
CHANNELS = ("rgb", "r", "g", "b")
STRAIGHT = ((0.0, 0.0), (1.0, 1.0))
# name, centre of the band in degrees of hue, colour of its button
BANDS = (("red", 0, "#e5484d"), ("orange", 30, "#f08c2e"), ("yellow", 60, "#e6c229"), ("green", 120, "#3fae5a"),
         ("aqua", 180, "#2bb8c4"), ("blue", 240, "#3b6fe0"), ("purple", 275, "#8a5bd6"), ("magenta", 315, "#d6499c"))
NEUTRAL = dict({k: 0 for k, _ in LIGHT + COLOUR + EFFECTS}, quarter=0, flip_h=False, flip_v=False, angle=0.0, crop=None,
               curve={}, hsl={},                # curve: {channel: points}, hsl: {band: (hue, sat, lum)}
               layers=(), backdrop=None)        # what is drawn on top and around: see markup.py
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".jpe": "JPEG", ".png": "PNG", ".webp": "WEBP",
           ".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP"}


def neutral():
    return copy.deepcopy(NEUTRAL)


def is_neutral(e):
    return e == NEUTRAL


def plain_pixels(e):
    """True when the picture itself is untouched (there may still be drawings on it)."""
    return dict(e, layers=(), backdrop=None) == NEUTRAL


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
    y = y + e["whites"] / 100.0 * 0.2 * np.clip(y, 0, 1) ** 4          # only near the two ends
    y = y + e["blacks"] / 100.0 * 0.2 * (1 - np.clip(y, 0, 1)) ** 4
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


# ---- the tone curve: points (x, y) from 0 to 1, joined smoothly without overshooting
def curve_values(points, x):
    px = np.array([p[0] for p in points], np.float64)
    py = np.array([p[1] for p in points], np.float64)
    if len(px) < 2:
        return np.asarray(x, np.float64)
    h = np.diff(px)
    slope = np.diff(py) / h
    m = np.concatenate(([slope[0]], (slope[:-1] + slope[1:]) / 2, [slope[-1]]))
    for i, d in enumerate(slope):                          # Fritsch-Carlson: keep each piece monotone
        if d == 0:
            m[i] = m[i + 1] = 0
            continue
        a, b = max(m[i] / d, 0.0), max(m[i + 1] / d, 0.0)
        k = math.hypot(a, b)
        if k > 3:
            a, b = a * 3 / k, b * 3 / k
        m[i], m[i + 1] = a * d, b * d
    x = np.clip(np.asarray(x, np.float64), px[0], px[-1])
    i = np.clip(np.searchsorted(px, x, side="right") - 1, 0, len(h) - 1)
    t = (x - px[i]) / h[i]
    y = (py[i] * (1 + 2 * t) * (1 - t) ** 2 + m[i] * h[i] * t * (1 - t) ** 2
         + py[i + 1] * t * t * (3 - 2 * t) + m[i + 1] * h[i] * t * t * (t - 1))
    return np.clip(y, 0.0, 1.0)


def apply_curves(tables, curve):
    """Lay the all-colour curve, then each channel's own, over the three tone tables."""
    def lut(name):
        points = curve.get(name)
        if not points:
            return None
        return (curve_values(points, np.arange(256) / 255.0) * 255 + 0.5).astype(np.uint8)
    every = lut("rgb")
    out = []
    for table, name in zip(tables, CHANNELS[1:]):
        if every is not None:
            table = every[table]
        own = lut(name)
        out.append(own[table] if own is not None else table)
    return out


# ---- HSL: one band of hues at a time, worked out once on a colour cube that Pillow then looks every pixel up in
CUBE = 33


def hsl_cube(hsl):
    """A Color3DLUT for the settings; bands blend into each other, greys are left alone."""
    centres = [c for _, c, _ in BANDS]
    values = np.array([hsl.get(name, (0, 0, 0)) for name, _, _ in BANDS], np.float32) / 100.0
    steps = np.linspace(0, 1, CUBE, dtype=np.float32)
    b, g, r = np.meshgrid(steps, steps, steps, indexing="ij")       # red changes fastest
    v = np.maximum(np.maximum(r, g), b)
    spread = v - np.minimum(np.minimum(r, g), b)
    s = np.where(v > 0, spread / np.maximum(v, 1e-6), 0)
    d = np.maximum(spread, 1e-6)
    hue = np.where(v == r, ((g - b) / d) % 6, np.where(v == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    hue = np.where(spread > 0, hue, 0)
    shift, sat, lum = (np.interp(hue, centres, values[:, i], period=360).astype(np.float32) for i in range(3))
    hue = (hue + 30 * shift) % 360
    v = np.clip(v * (1 + 0.5 * lum * s), 0, 1)
    s = np.clip(s * (1 + sat), 0, 1)
    out = np.empty((CUBE, CUBE, CUBE, 3), np.float32)
    for i, n in enumerate((5, 3, 1)):
        k = (n + hue / 60) % 6
        out[..., i] = v - v * s * np.clip(np.minimum(k, 4 - k), 0, 1)
    return ImageFilter.Color3DLUT(CUBE, out.ravel())


def tones(im, e, strip=1024):
    """A new image with the light and colour settings applied; transparency is kept."""
    table = np.concatenate(apply_curves(curves(e), e["curve"])).tolist()
    sat, vib = e["saturation"] / 100.0, e["vibrance"] / 100.0
    cube = hsl_cube(e["hsl"]) if e["hsl"] else None
    out = Image.new(im.mode, im.size)
    for top in range(0, im.height, strip):          # in strips: large photos need little extra memory
        part = im.crop((0, top, im.width, min(im.height, top + strip)))
        alpha = part.getchannel("A") if part.mode == "RGBA" else None
        rgb = part.convert("RGB").point(table)
        if cube:
            rgb = rgb.filter(cube)
        if vib:
            rgb = _vibrance(rgb, vib)
        if sat:
            rgb = ImageEnhance.Color(rgb).enhance(1.0 + sat)
        if alpha:
            rgb.putalpha(alpha)
        out.paste(rgb, (0, top))
    return out


# ---- effects: they look at neighbours or at the place in the frame. `covered` says which fractions of the
# finished picture `im` shows and `full` how large that picture is, so a preview looks like the saved file
def _blurred(grey, radius):
    """Gaussian blur; a wide one is worked out on a smaller copy, which looks the same and is far quicker."""
    k = max(1, int(radius // 4))
    if k == 1:
        return grey.filter(ImageFilter.GaussianBlur(radius))
    small = grey.resize((max(1, grey.width // k), max(1, grey.height // k)), Image.Resampling.BOX)
    return small.filter(ImageFilter.GaussianBlur(radius / k)).resize(grey.size, Image.Resampling.BILINEAR)


def _local_contrast(grey, e, scale, long_side):
    """What texture (fine detail) and clarity (broad, mid-tones only) add to each pixel's brightness."""
    a = np.asarray(grey, np.float32)
    delta = np.zeros(a.shape, np.float32)
    for key, radius, strength in (("texture", long_side / 900, 1.1), ("clarity", long_side / 60, 0.8)):
        if not e[key]:
            continue
        detail = a - np.asarray(_blurred(grey, max(0.3, radius * scale)), np.float32)
        detail *= e[key] / 100.0 * strength
        if key == "clarity":
            detail *= 1 - (a / 127.5 - 1) ** 2
        delta += detail
    return delta


@functools.lru_cache(maxsize=1)
def _noise_tile():
    return np.random.default_rng(7).integers(0, 256, (2048, 2048), np.uint8)


def _grain(size, covered, full, amount):
    """Speckle tied to places in the picture: the same every time, and as coarse on screen as in the file."""
    cell = max(1.0, max(full) / 1800)                       # one grain, in picture pixels
    gw, gh = max(1, int(full[0] / cell)), max(1, int(full[1] / cell))
    x0, y0, x1, y1 = covered
    left, top = int(x0 * gw), int(y0 * gh)
    w, h = max(1, round(x1 * gw) - left), max(1, round(y1 * gh) - top)
    tile = _noise_tile()
    piece = tile.take(np.arange(top, top + h) % len(tile), axis=0).take(np.arange(left, left + w) % len(tile), axis=1)
    noise = Image.fromarray(piece).resize(size, Image.Resampling.BILINEAR)
    return (np.asarray(noise, np.float32) - 127.5) * (amount / 100.0 * 0.45)


def _vignette(size, covered, amount):
    """(mask from 0 in the middle to the strength at the corners)."""
    x0, y0, x1, y1 = covered
    w, h = 256, 256                                         # smooth, so a small mask is enough
    x = (np.linspace(x0, x1, w, dtype=np.float32) - 0.5) * 2
    y = (np.linspace(y0, y1, h, dtype=np.float32) - 0.5) * 2
    r = np.sqrt((x[None, :] ** 2 + y[:, None] ** 2) / 2)
    t = np.clip((r - 0.3) / 0.7, 0, 1)
    mask = t * t * (3 - 2 * t) * (abs(amount) / 100.0 * 0.85)
    return np.asarray(Image.fromarray(mask, "F").resize(size, Image.Resampling.BILINEAR), np.float32)


def effects(im, e, covered=WHOLE, full=None):
    if not any(e[k] for k, _ in EFFECTS):
        return im
    if full is None:
        full = (im.width / (covered[2] - covered[0]), im.height / (covered[3] - covered[1]))
    scale = im.width / max(1.0, (covered[2] - covered[0]) * full[0])      # pixels of `im` per picture pixel
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    rgb = im.convert("RGB")
    if e["denoise"]:                                         # a median takes out specks, a soft blur the rest
        amount = min(1.0, e["denoise"] / 60.0)
        soft = rgb.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(
            (0.4 + 1.2 * e["denoise"] / 100.0) * max(0.5, scale)))
        rgb = Image.blend(rgb, soft, amount)
    if e["sharpen"]:
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=max(0.4, 1.1 * scale), percent=int(e["sharpen"] * 2.2),
                                                 threshold=2))
    out = np.array(rgb)
    delta = None
    if e["texture"] or e["clarity"]:
        delta = _local_contrast(rgb.convert("L"), e, scale, max(full))
    if e["grain"]:
        grain = _grain(im.size, covered, full, e["grain"])
        delta = grain if delta is None else delta + grain
    if delta is not None:
        delta = np.rint(delta).astype(np.int16)
    q = None
    if e["vignette"]:                                        # in 1/256 steps: whole numbers are quicker
        q = (_vignette(im.size, covered, e["vignette"]) * 256).astype(np.uint16)
    for i in range(3):                                       # one channel at a time: less memory
        c = out[:, :, i].astype(np.int16)
        if delta is not None:
            c += delta
            np.clip(c, 0, 255, out=c)
        if q is not None:
            c = c.astype(np.uint16)
            c = c + (((255 - c) * q) >> 8) if e["vignette"] > 0 else (c * (256 - q)) >> 8
        out[:, :, i] = c
    done = Image.fromarray(out, "RGB")
    if alpha:
        done.putalpha(alpha)
    return done


def toned(im, e, covered=WHOLE, full=None):
    """Everything except the geometry."""
    if any(e[k] for k, _ in LIGHT + COLOUR) or e["curve"] or e["hsl"]:
        im = tones(im, e)
    return effects(im, e, covered, full)


def render(im, e, crop=True, fast=False):
    """fast: for the preview while a slider moves."""
    return toned(geometry(im, e, crop, fast), e)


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
    if e["layers"] or e["backdrop"]:
        out = markup.compose(out, e["layers"], e["backdrop"])
        if im.mode != "RGBA" and not e["backdrop"]:
            out = out.convert("RGB")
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
def rotate(e, direction, size=None):
    """direction 1 = clockwise, -1 = the other way. A crop frame and drawings turn with the picture.
    size: the finished picture's (width, height) before turning, to keep drawings the same thickness."""
    e["layers"] = markup.mapped(e["layers"], (lambda x, y: (1 - y, x)) if direction > 0 else (lambda x, y: (y, 1 - x)))
    e["backdrop"] = markup.turned(e["backdrop"], direction)
    e["quarter"] = (e["quarter"] + direction) % 4
    if e["crop"]:
        x, y, w, h = e["crop"]
        e["crop"] = [1 - y - h, x, h, w] if direction > 0 else [y, 1 - x - w, h, w]


def flip(e, horizontal):
    e["layers"] = markup.mapped(e["layers"], (lambda x, y: (1 - x, y)) if horizontal else (lambda x, y: (x, 1 - y)))
    e["backdrop"] = markup.flipped(e["backdrop"], horizontal)
    key = "flip_h" if horizontal != bool(e["quarter"] % 2) else "flip_v"
    e[key] = not e[key]
    e["angle"] = -e["angle"]
    if e["crop"]:
        x, y, w, h = e["crop"]
        e["crop"] = [1 - x - w, y, w, h] if horizontal else [x, 1 - y - h, w, h]


def set_crop(e, rect):
    """Change the crop frame; drawings stay on the same spot of the photograph."""
    ox, oy, ow, oh = e["crop"] or (0.0, 0.0, 1.0, 1.0)
    nx, ny, nw, nh = rect or (0.0, 0.0, 1.0, 1.0)
    if e["layers"]:
        grow = max(ow, oh) / max(nw, nh)
        e["layers"] = markup.mapped(e["layers"], lambda x, y: ((ox + x * ow - nx) / nw, (oy + y * oh - ny) / nh), grow)
    e["crop"] = list(rect) if rect else None
