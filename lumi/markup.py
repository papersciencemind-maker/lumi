"""What is drawn on top of a picture: layers (bottom first) and the backdrop around it.

The same painting code draws on screen and into the saved file. A layer is a dict that is replaced, never
changed in place. Points are fractions of the finished picture (they may lie outside it, on the backdrop);
widths and sizes are fractions of its long side."""
import math
import os

import cairo
import gi
import numpy as np
from PIL import Image, ImageFilter

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, Pango, PangoCairo

BOXES = ("rect", "ellipse", "blur", "mosaic", "text")                  # two opposite corners
STROKES = ("pen", "highlight")                        # many points
ENDS = ("line", "arrow")                              # two ends
ANCHORED = ("sticker", "number")              # one point and a size
NAMES = {"pen": "Drawing", "highlight": "Highlight", "line": "Line", "arrow": "Arrow", "rect": "Rectangle",
         "ellipse": "Ellipse", "blur": "Blur", "mosaic": "Mosaic", "text": "Text", "sticker": "Sticker", "number": "Number"}
PALETTE = ("#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00c7be", "#0a84ff", "#5e5ce6", "#bf5af2", "#ff2d55",
           "#ffffff", "#aeaeb2", "#000000")
STICKERS = ("😀 😂 😍 😎 🤔 😮 😢 😡 👍 👎 👏 🙏 👀 💪 ✌️ 👉 ❤️ 🔥 ⭐ ✨ 🎉 💯 ✅ ❌ ⚠️ ❓ ❗ 💡 📌 📍 🔍 🔒 "
            "🐱 🐶 🌸 🌈 ☀️ 🌙 ☕ 🎂").split()

# the backdrops of GlassDeck's screenshot editor: id -> (base colour, ((x, y, radius, colour) blobs))
ABSTRACT = (
    ("sunset", "#ff7a59", ((0.1, 0.1, 0.8, "#ffb347"), (0.9, 0.3, 0.7, "#ff3d77"), (0.5, 1.0, 0.8, "#8e2de2"))),
    ("ocean", "#1b6dc1", ((0.0, 0.2, 0.8, "#00d2ff"), (1.0, 0.0, 0.7, "#3a47d5"), (0.7, 1.0, 0.9, "#00b09b"))),
    ("candy", "#ff85c0", ((0.1, 0.9, 0.8, "#a18cff"), (0.9, 0.1, 0.8, "#ffd36e"), (0.5, 0.4, 0.5, "#ff5fa2"))),
    ("aurora", "#0f2a4a", ((0.2, 0.1, 0.7, "#12d6a3"), (0.85, 0.5, 0.6, "#7b5cff"), (0.3, 1.0, 0.7, "#0a84ff"))),
    ("mango", "#ffb300", ((0.0, 0.0, 0.8, "#ffe259"), (1.0, 0.8, 0.8, "#ff5e3a"), (0.3, 0.9, 0.5, "#ffa751"))),
    ("grape", "#41156b", ((0.15, 0.2, 0.7, "#c33aff"), (0.9, 0.15, 0.6, "#ff4d8d"), (0.7, 1.0, 0.8, "#2b5cff"))),
    ("forest", "#0b4d3b", ((0.1, 0.0, 0.8, "#a8e063"), (1.0, 0.5, 0.7, "#11998e"), (0.2, 1.0, 0.6, "#38ef7d"))),
    ("peach", "#ffd3c2", ((0.0, 0.6, 0.8, "#ffecd2"), (1.0, 0.0, 0.7, "#fcb69f"), (0.8, 1.0, 0.8, "#c2b6ff"))),
)
PLAIN = (("black", "#141416"), ("gray", "#8e8e93"), ("white", "#ffffff"))
RATIOS = (("Auto", None), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9), ("4:5", 4 / 5),
          ("9:16", 9 / 16))
# l, r, t, b: space between the picture and the edge of the result, as fractions of the picture's long side
NEW_BACKDROP = {"bg": "sunset", "color": "#5e5ce6", "image": None, "l": 0.06, "r": 0.06, "t": 0.06, "b": 0.06,
                "radius": 0.015, "shadow": 35, "shadow_size": 0.015, "bg_radius": 0.0}
ALIGNS = ((0, 0), (0.5, 0), (1, 0), (0, 0.5), (0.5, 0.5), (1, 0.5), (0, 1), (0.5, 1), (1, 1))


def restyle(b, width, height, changes):
    """A backdrop with `changes` applied. Besides plain keys: "margin" (all four sides), "ratio" (name: grow the
    short side evenly) and "align" ((x, y) in 0..1: slide the picture inside the result, size kept)."""
    out = dict(b)
    long_side = max(width, height)
    for key, value in changes.items():
        if key == "reset":
            out = dict(NEW_BACKDROP, bg=out["bg"], color=out["color"], image=out["image"],
                       title=out.get("title", ""), caption=out.get("caption", ""))
        elif key == "margin":
            out.update(l=value, r=value, t=value, b=value)
        elif key == "ratio":
            base = max(64.0, 0.04 * long_side) / long_side          # Auto: a little room all round
            out.update(l=base, r=base, t=base, b=base)
            ratio = dict(RATIOS).get(value)
            if ratio:
                w, h = width + (out["l"] + out["r"]) * long_side, height + (out["t"] + out["b"]) * long_side
                if w / h < ratio:
                    extra = (h * ratio - w) / long_side / 2
                    out["l"], out["r"] = out["l"] + extra, out["r"] + extra
                else:
                    extra = (w / ratio - h) / long_side / 2
                    out["t"], out["b"] = out["t"] + extra, out["b"] + extra
        elif key == "align":
            ax, ay = value
            total = out["l"] + out["r"]
            out["l"], out["r"] = total * ax, total * (1 - ax)
            total = out["t"] + out["b"]
            out["t"], out["b"] = total * ay, total * (1 - ay)
        else:
            out[key] = value
    return out


def turned(b, direction):
    """The backdrop of a picture turned a quarter clockwise (1) or the other way (-1)."""
    if not b:
        return b
    if direction > 0:
        return dict(b, l=b["b"], t=b["l"], r=b["t"], b=b["r"])
    return dict(b, l=b["t"], t=b["r"], r=b["b"], b=b["l"])


def flipped(b, horizontal):
    if not b:
        return b
    return dict(b, l=b["r"], r=b["l"]) if horizontal else dict(b, t=b["b"], b=b["t"])


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def is_light(colour):
    r, g, b = rgb(colour)
    return 0.299 * r + 0.587 * g + 0.114 * b > 0.62


SQUIRCLE = True                  # corners are squircles (smooth) or ordinary round arcs; one switch for everything


def corner_k():
    """How much a corner setting is stretched, so squircles and round corners look about as big."""
    return 1.45 if SQUIRCLE else 1.2


def rounded(cr, x, y, w, h, r, radii=None):
    """A rectangle with rounded corners: squircles (as MacMint draws them) or round arcs, per the switch.
    `radii` (top left, top right, bottom right, bottom left; pixels) sets each corner as a plain circle arc."""
    if radii is None and not SQUIRCLE:
        radii = (r * corner_k(),) * 4
    if radii is not None:
        tl, tr, br, bl = (max(0.0, v) for v in radii)
        k = min(1.0, w / max(tl + tr, 1e-9), w / max(bl + br, 1e-9), h / max(tl + bl, 1e-9), h / max(tr + br, 1e-9))
        tl, tr, br, bl = tl * k, tr * k, br * k, bl * k
        cr.new_sub_path()
        cr.move_to(x + tl, y)
        cr.line_to(x + w - tr, y)
        if tr > 0:
            cr.arc(x + w - tr, y + tr, tr, -math.pi / 2, 0)
        cr.line_to(x + w, y + h - br)
        if br > 0:
            cr.arc(x + w - br, y + h - br, br, 0, math.pi / 2)
        cr.line_to(x + bl, y + h)
        if bl > 0:
            cr.arc(x + bl, y + h - bl, bl, math.pi / 2, math.pi)
        cr.line_to(x, y + tl)
        if tl > 0:
            cr.arc(x + tl, y + tl, tl, math.pi, 3 * math.pi / 2)
        cr.close_path()
        return
    s = max(0.0, min(r * 1.45, w / 2.0, h / 2.0))
    if s <= 0:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    for cx, cy, sx, sy, from_top in ((x + w - s, y + s, 1, -1, True), (x + w - s, y + h - s, 1, 1, False),
                                     (x + s, y + h - s, -1, 1, True), (x + s, y + s, -1, -1, False)):
        for i in range(13):
            t = math.pi / 2 * (1 - i / 12 if from_top else i / 12)
            cr.line_to(cx + sx * s * math.cos(t) ** (2 / 3.6), cy + sy * s * math.sin(t) ** (2 / 3.6))
    cr.close_path()


def radii_px(layer, w, h, d=0.0):
    """The layer's own corner radii in pixels (top left, top right, bottom right, bottom left), or None."""
    f = layer.get("radii")
    return tuple(max(0.0, v * min(w, h) + d) if v > 0 else 0.0 for v in f) if f else None


def can_round(layer):
    kind = layer["kind"]
    return kind == "rect" or (kind in ("blur", "mosaic") and not layer.get("oval")) or \
        (kind == "text" and bool(layer.get("fill") or layer.get("outline")))


def corner_fractions(layer, width, height):
    """The four corner radii as fractions of the shorter side."""
    if layer.get("radii"):
        return tuple(layer["radii"])
    if "round" in layer:
        r = layer["round"]
    elif layer["kind"] == "text":
        x0, y0, x1, y1 = box(layer, width, height)
        r = layer["size"] * max(width, height) * 0.35 / max(1.0, min(x1 - x0, y1 - y0))
    else:
        r = 0.0 if layer["kind"] in ("blur", "mosaic") else 0.08
    return (r,) * 4


def corner_knobs(layer, width, height, unit):
    """Where the round-corner buttons sit: {0..3: (x, y)} in picture pixels, `unit` = picture pixels per screen pixel."""
    if not can_round(layer):
        return {}
    x0, y0, x1, y1 = box(layer, width, height)
    m = min(x1 - x0, y1 - y0)
    out = {}
    for i, (cx, cy, sx, sy) in enumerate(((x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1))):
        t = 14 * unit + corner_fractions(layer, width, height)[i] * m * 0.7
        out[i] = (cx + sx * t, cy + sy * t)
    angle = angle_of(layer)
    if angle:
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        out = {i: turn_point(x, y, mx, my, angle) for i, (x, y) in out.items()}
    return out


def knob_radius(layer, i, px, py, width, height, unit):
    """The corner fraction that puts corner `i`'s button at picture point (px, py)."""
    x0, y0, x1, y1 = box(layer, width, height)
    if angle_of(layer):
        px, py = turn_point(px, py, (x0 + x1) / 2, (y0 + y1) / 2, -angle_of(layer))
    m = max(1.0, min(x1 - x0, y1 - y0))
    cx, cy, sx, sy = ((x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1))[i]
    t = ((px - cx) * sx + (py - cy) * sy) / 2
    return max(0.0, min(0.5, (t - 14 * unit) / 0.7 / m))


# ---- turning Pillow pictures into something cairo can draw
def surface(im):
    a = np.array(im.convert("RGBA"), np.uint16)
    alpha = a[:, :, 3:4]
    a[:, :, :3] = (a[:, :, :3] * alpha + 127) // 255           # cairo wants colour times alpha
    bgra = np.ascontiguousarray(a[:, :, [2, 1, 0, 3]].astype(np.uint8))
    s = cairo.ImageSurface.create_for_data(bgra, cairo.FORMAT_ARGB32, im.width, im.height, im.width * 4)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, im.width, im.height)    # a surface that owns its pixels
    cr = cairo.Context(out)
    cr.set_source_surface(s, 0, 0)
    cr.paint()
    return out


def image(surf):
    surf.flush()
    w, h, stride = surf.get_width(), surf.get_height(), surf.get_stride()
    a = np.frombuffer(surf.get_data(), np.uint8).reshape(h, stride // 4, 4)[:, :w, [2, 1, 0, 3]].astype(np.uint16)
    alpha = a[:, :, 3:4]
    a[:, :, :3] = np.minimum((a[:, :, :3] * 255 + alpha // 2) // np.maximum(alpha, 1), 255)
    return Image.fromarray(a.astype(np.uint8), "RGBA")


_pictures = {}


def picture(path, limit=2400):
    """A sticker or backdrop file as (surface, width, height), or None."""
    if path not in _pictures:
        try:
            from .loader import pixels
            im = pixels(path)
            im.thumbnail((limit, limit))
            _pictures[path] = (surface(im), im.width, im.height)
        except Exception:
            _pictures[path] = None
    return _pictures[path]


# ---- geometry of layers
def _text_layout(cr, text, size, family="Sans", bold=True, italic=False, align=1, width=None):
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription(family or "Sans")
    font.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
    font.set_style(Pango.Style.ITALIC if italic else Pango.Style.NORMAL)
    font.set_absolute_size(max(4.0, size) * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    if width:                                      # wrapped inside a frame
        layout.set_width(int(width * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_alignment((Pango.Alignment.LEFT, Pango.Alignment.CENTER, Pango.Alignment.RIGHT)[align])
    return layout


def _frame(layer, width, height, text=None):
    """The frame of a text layer as (x0, y0, x1, y1, padding, layout), all in picture pixels."""
    long_side = max(width, height)
    (ax, ay), (bx, by) = layer["pts"]
    x0, x1 = sorted((ax * width, bx * width))
    y0, y1 = sorted((ay * height, by * height))
    size = layer["size"] * long_side
    pad = size * 0.25
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    layout = _text_layout(cr, (layer["text"] if text is None else text) or "Text", size, layer.get("font", "Sans"),
                          layer.get("bold", True),
                          layer.get("italic", False), layer.get("align", 1), max(size, x1 - x0 - 2 * pad))
    y1 = max(y1, y0 + layout.get_pixel_size()[1] + 2 * pad)
    return x0, y0, x1, y1, pad, layout


def caret_rect(layer, width, height, index, text=None):
    """Where the typing cursor stands before character `index`: (x, y0, y1) in picture pixels."""
    text = layer["text"] if text is None else text
    x0, y0, x1, y1, pad, layout = _frame(layer, width, height, text or " ")
    if not text:
        layout.set_text("", -1)
    strong, _weak = layout.get_cursor_pos(len(text[:index].encode()))
    return (x0 + pad + strong.x / Pango.SCALE, y0 + pad + strong.y / Pango.SCALE,
            y0 + pad + (strong.y + strong.height) / Pango.SCALE)


def index_at(layer, width, height, px, py):
    """The character index nearest to picture pixel (px, py) inside a text layer."""
    x0, y0, x1, y1, pad, layout = _frame(layer, width, height)
    if not layer["text"]:
        return 0
    _inside, byte, trailing = layout.xy_to_index(int((px - x0 - pad) * Pango.SCALE), int((py - y0 - pad) * Pango.SCALE))
    text = layer["text"]
    index = len(text.encode()[:byte].decode(errors="ignore"))
    return min(len(text), index + (1 if trailing else 0))


def _extras(backdrop, long_side):
    """Extra room above and below for the title and the caption."""
    if not backdrop:
        return 0.0, 0.0
    return ((0.03 * long_side * 2.4 if backdrop.get("title") else 0.0),
            (0.02 * long_side * 2.6 if backdrop.get("caption") else 0.0))


def box(layer, width, height):
    """(x0, y0, x1, y1) in picture pixels."""
    long_side = max(width, height)
    kind = layer["kind"]
    if kind == "text":
        return _frame(layer, width, height)[:4]
    pts = [(x * width, y * height) for x, y in layer["pts"]]
    if kind in ANCHORED:
        x, y = pts[0]
        half = layer["size"] * long_side / 2
        if kind == "sticker" and layer.get("image") and picture(layer["image"]):
            _s, iw, ih = picture(layer["image"])
            return x - half, y - half * ih / iw, x + half, y + half * ih / iw
        return x - half, y - half, x + half, y + half
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    share = 0.5
    if kind in ("rect", "ellipse", "blur", "mosaic"):     # an outline inside the shape takes no room outside it
        share = {"inside": 0.0, "center": 0.5, "outside": 1.0}[layer.get("stroke_align", "center")]
        if not layer.get("stroke", not layer.get("fill") and kind in ("rect", "ellipse")):
            share = 0.0
    grow = layer.get("width", 0) * long_side * share
    return min(xs) - grow, min(ys) - grow, max(xs) + grow, max(ys) + grow


ROTATABLE = ("rect", "ellipse", "sticker")             # shapes that can be turned (layer["angle"], in degrees)


def angle_of(layer):
    return float(layer.get("angle", 0.0) or 0.0) if layer["kind"] in ROTATABLE else 0.0


def centre(layer, width, height):
    x0, y0, x1, y1 = box(layer, width, height)
    return (x0 + x1) / 2, (y0 + y1) / 2


def turn_point(x, y, cx, cy, degrees):
    """(x, y) turned `degrees` clockwise (on screen) around (cx, cy)."""
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c


def bounds(layer, width, height):
    """Like box(), but around the layer as it is turned: what aligning, snapping and sweeping a frame go by."""
    x0, y0, x1, y1 = box(layer, width, height)
    angle = angle_of(layer)
    if not angle:
        return x0, y0, x1, y1
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    corners = [turn_point(x, y, cx, cy, angle) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    return min(xs), min(ys), max(xs), max(ys)


def rotate_knob(layer, width, height, unit):
    """Where the turn button sits (above the middle of the top edge), or None for a layer that cannot be turned."""
    if layer["kind"] not in ROTATABLE:
        return None
    x0, y0, x1, y1 = box(layer, width, height)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return turn_point(cx, y0 - 26 * unit, cx, cy, angle_of(layer))


def turned_to(layer, x, y, width, height, step=0.0):
    """The layer turned so that its top points at picture point (x, y); `step` (degrees) rounds the angle."""
    cx, cy = centre(layer, width, height)
    angle = math.degrees(math.atan2(y - cy, x - cx)) + 90.0
    if step:
        angle = round(angle / step) * step
    angle = (angle + 180.0) % 360.0 - 180.0
    return dict(layer, angle=0.0 if abs(angle) < 1e-9 else angle)


def _segment_distance(p, a, b):
    ax, ay, bx, by = *a, *b
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def hit(layers, x, y, width, height, near):
    """Index of the topmost visible layer at picture pixel (x, y), or None."""
    px, py = x, y
    for i in range(len(layers) - 1, -1, -1):
        x, y = px, py
        layer = layers[i]
        if layer.get("hidden") or layer.get("locked"):
            continue
        x0, y0, x1, y1 = box(layer, width, height)
        if angle_of(layer):                                  # look at the point from the layer's own point of view
            x, y = turn_point(x, y, (x0 + x1) / 2, (y0 + y1) / 2, -angle_of(layer))
        if not (x0 - near <= x <= x1 + near and y0 - near <= y <= y1 + near):
            continue
        if layer["kind"] in STROKES + ENDS:
            pts = [(px * width, py * height) for px, py in layer["pts"]]
            reach = near + layer["width"] * max(width, height) / 2
            if not any(_segment_distance((x, y), a, b) <= reach for a, b in zip(pts, pts[1:] or pts)):
                continue
        return i
    return None


def handles(layer, width, height):
    """Where a selected layer can be grabbed to reshape it: {name: (x, y)} in picture pixels."""
    kind = layer["kind"]
    if kind in ENDS:
        return {i: (px * width, py * height) for i, (px, py) in enumerate(layer["pts"])}
    x0, y0, x1, y1 = box(layer, width, height)
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    if kind in BOXES:
        out = {"tl": (x0, y0), "t": (xm, y0), "tr": (x1, y0), "l": (x0, ym), "r": (x1, ym),
               "bl": (x0, y1), "b": (xm, y1), "br": (x1, y1)}
    else:
        out = {"corner": (x1, y1)}
    angle = angle_of(layer)
    return {k: turn_point(x, y, xm, ym, angle) for k, (x, y) in out.items()} if angle else out


def moved(layer, dx, dy):
    """dx, dy in fractions."""
    return dict(layer, pts=tuple((x + dx, y + dy) for x, y in layer["pts"]))


def reshaped(layer, handle, x, y, width, height):
    """Drag `handle` to picture pixel (x, y)."""
    kind, fx, fy = layer["kind"], x / width, y / height
    if kind in ENDS:
        pts = list(layer["pts"])
        pts[handle] = (fx, fy)
        return dict(layer, pts=tuple(pts))
    x0, y0, x1, y1 = box(layer, width, height)
    angle = angle_of(layer)
    if angle and kind in BOXES:                              # work in the layer's own (unturned) frame
        c0 = ((x0 + x1) / 2, (y0 + y1) / 2)
        x, y = turn_point(x, y, *c0, -angle)
        fx, fy = x / width, y / height
    if kind in BOXES:
        (ax, ay), (bx, by) = layer["pts"]
        left, right, top, bottom = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
        if "l" in handle:
            left = fx
        if "r" in handle:
            right = fx
        if "t" in handle:
            top = fy
        if "b" in handle:
            bottom = fy
        new = ((min(left, right), min(top, bottom)), (max(left, right), max(top, bottom)))
        if angle:                                            # the side that is not dragged stays where it is on screen
            dx = ((new[0][0] + new[1][0]) / 2 - c0[0] / width) * width
            dy = ((new[0][1] + new[1][1]) / 2 - c0[1] / height) * height
            tx, ty = turn_point(dx, dy, 0, 0, angle)
            new = tuple((px + (tx - dx) / width, py + (ty - dy) / height) for px, py in new)
        return dict(layer, pts=new)
    if kind in ANCHORED:
        cx, cy = layer["pts"][0][0] * width, layer["pts"][0][1] * height
        old = max(1.0, math.hypot(x1 - cx, y1 - cy))
        return dict(layer, size=max(0.008, min(1.5, layer["size"] * math.hypot(x - cx, y - cy) / old)))
    k = max(0.05, math.hypot(x - x0, y - y0) / max(1.0, math.hypot(x1 - x0, y1 - y0)))     # a drawing: scale it
    return dict(layer, pts=tuple(((x0 + (px * width - x0) * k) / width, (y0 + (py * height - y0) * k) / height)
                                 for px, py in layer["pts"]))


def aligned_layer(layer, how, width, height):
    """Slide a layer to the left / centre / right / top / middle / bottom of the picture."""
    x0, y0, x1, y1 = bounds(layer, width, height)
    dx = dy = 0.0
    if how == "left":
        dx = -x0
    elif how == "hcentre":
        dx = (width - x0 - x1) / 2
    elif how == "right":
        dx = width - x1
    elif how == "top":
        dy = -y0
    elif how == "vmiddle":
        dy = (height - y0 - y1) / 2
    elif how == "bottom":
        dy = height - y1
    return moved(layer, dx / width, dy / height)


def _pull(features, targets, limit):
    """The smallest shift that brings one of `features` onto one of `targets` (within `limit`), and that target."""
    best = None
    for f in features:
        for t, tag in targets:
            if abs(t - f) <= limit and (best is None or abs(t - f) < abs(best[0])):
                best = (t - f, t, tag)
    return best


def _axis_targets(boxes, size, axis):
    """Edges and middles of the picture and of the other layers, plus places that would make two gaps equal."""
    lo, hi = (0, 2) if axis == 0 else (1, 3)
    out = [(0, "edge"), (size / 2.0, "edge"), (float(size), "edge")]
    for b in boxes:
        out += [(b[lo], b), (b[lo] / 2 + b[hi] / 2, b), (b[hi], b)]
    return out


def _gap_targets(moving_size, boxes, axis, limit_range):
    """Positions of a box of `moving_size` that put it as far from one neighbour as that neighbour is from the next."""
    lo, hi = (0, 2) if axis == 0 else (1, 3)
    ordered = sorted(boxes, key=lambda b: b[lo])
    found = []
    for a, b in zip(ordered, ordered[1:]):
        gap = b[lo] - a[hi]
        if gap > 1:
            found.append((a[hi] + gap + 0, "gap"))          # starts one gap after the left one
            found.append((b[lo] - gap - moving_size, "gap"))
    return found


def snap_move(moving, others, width, height, dx, dy, limit):
    """Where a box (x0, y0, x1, y1) lands when dragged by (dx, dy): snapped to the picture's edges and middle, to
    the edges and middles of other layers, and to equal gaps. Returns (dx, dy, guides); a guide is
    ("v", x, y0, y1) or ("h", y, x0, x1)."""
    guides = []
    out = [dx, dy]
    box = [moving[0] + dx, moving[1] + dy, moving[2] + dx, moving[3] + dy]
    for axis in (0, 1):
        lo, hi = (0, 2) if axis == 0 else (1, 3)
        size = box[hi] - box[lo]
        features = [box[lo], (box[lo] + box[hi]) / 2, box[hi]]
        targets = _axis_targets(others, width if axis == 0 else height, axis)
        found = _pull(features, targets, limit)
        gaps = _pull([box[lo]], _gap_targets(size, others, axis, limit), limit)
        if gaps and (not found or abs(gaps[0]) < abs(found[0])):
            found = gaps
        if found:
            out[axis] += found[0]
            for i in range(4):
                box[i] += found[0] if i % 2 == axis else 0
            tag = found[2]
            other = (1, 3) if axis == 0 else (0, 2)
            if isinstance(tag, (list, tuple)):
                span = (min(box[other[0]], tag[other[0]]), max(box[other[1]], tag[other[1]]))
            else:
                span = (0, height if axis == 0 else width) if tag == "edge" else (box[other[0]], box[other[1]])
            guides.append(("v" if axis == 0 else "h", found[1], *span))
    return out[0], out[1], guides


def snap_value(value, boxes, size, axis, limit):
    """One edge being dragged: snapped like snap_move does. Returns (value, guide target or None)."""
    found = _pull([value], _axis_targets(boxes, size, axis), limit)
    return (value + found[0], found[1]) if found else (value, None)


def aligned_layers(layers, picks, how, width, height):
    """Align the layers at `picks` (indices): one of them to the picture, several to each other (their joint box).
    "hdist" / "vdist" spread three or more evenly between the outermost ones."""
    layers = list(layers)
    boxes = {i: bounds(layers[i], width, height) for i in picks}
    if how in ("hdist", "vdist"):
        axis = 0 if how == "hdist" else 1
        lo, hi = (0, 2) if axis == 0 else (1, 3)
        order = sorted(picks, key=lambda i: boxes[i][lo])
        if len(order) < 3:
            return tuple(layers)
        space = boxes[order[-1]][hi] - boxes[order[0]][lo] - sum(boxes[i][hi] - boxes[i][lo] for i in order)
        gap = space / (len(order) - 1)
        at = boxes[order[0]][lo]
        for i in order:
            shift = at - boxes[i][lo]
            d = (shift / width, 0) if axis == 0 else (0, shift / height)
            layers[i] = moved(layers[i], *d)
            at += boxes[i][hi] - boxes[i][lo] + gap
        return tuple(layers)
    if len(picks) > 1:
        ref = (min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values()),
               max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values()))
    else:
        ref = (0, 0, width, height)
    for i, (x0, y0, x1, y1) in boxes.items():
        dx = dy = 0.0
        if how == "left":
            dx = ref[0] - x0
        elif how == "hcentre":
            dx = (ref[0] + ref[2] - x0 - x1) / 2
        elif how == "right":
            dx = ref[2] - x1
        elif how == "top":
            dy = ref[1] - y0
        elif how == "vmiddle":
            dy = (ref[1] + ref[3] - y0 - y1) / 2
        elif how == "bottom":
            dy = ref[3] - y1
        layers[i] = moved(layers[i], dx / width, dy / height)
    return tuple(layers)


def union_box(layers, picks, width, height):
    boxes = [bounds(layers[i], width, height) for i in picks]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def mapped(layers, point, scale=1.0):
    """Every point through `point(x, y)`; used when the picture is turned, flipped or cropped."""
    out = []
    for layer in layers:
        new = dict(layer, pts=tuple(point(x, y) for x, y in layer["pts"]))
        for key in ("width", "size", "strength"):
            if key in new:
                new[key] = new[key] * scale
        out.append(new)
    return tuple(out)


# ---- painting
def _sticker(cr, layer, x0, y0, x1, y1):
    if layer.get("image"):
        found = picture(layer["image"])
        if not found:
            return
        surf, iw, _ih = found
        cr.save()
        cr.translate(x0, y0)
        cr.scale((x1 - x0) / iw, (x1 - x0) / iw)
        cr.set_source_surface(surf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint()
        cr.restore()
        return
    layout = _text_layout(cr, layer["emoji"], (y1 - y0) * 0.8)
    w, h = layout.get_pixel_size()
    cr.move_to((x0 + x1 - w) / 2, (y0 + y1 - h) / 2)
    cr.set_source_rgb(0, 0, 0)
    PangoCairo.show_layout(cr, layout)


def gradient_pattern(stops, x0, y0, x1, y1):
    """A linear gradient between the stops (position, colour, opacity). Colour and opacity are mixed separately
    ("straight"), and many small steps are given to cairo, so a stop that is see-through fades out without a
    muddy tint, whichever way cairo would mix them itself."""
    ordered = sorted(stops, key=lambda t: t[0])
    pattern = cairo.LinearGradient(x0, y0, x1, y1)
    pattern_steps = []
    for (p0, c0, a0), (p1, c1, a1) in zip(ordered, ordered[1:]):
        for k in range(0, 17):
            t = k / 16.0
            pattern_steps.append((p0 + (p1 - p0) * t, tuple(u + (v - u) * t for u, v in zip(rgb(c0), rgb(c1))),
                                  a0 + (a1 - a0) * t))
    if len(ordered) == 1:
        pattern_steps = [(0.0, rgb(ordered[0][1]), ordered[0][2]), (1.0, rgb(ordered[0][1]), ordered[0][2])]
    else:
        first, last = ordered[0], ordered[-1]
        if first[0] > 0:                                    # before the first stop and after the last: flat
            pattern_steps.insert(0, (0.0, rgb(first[1]), first[2]))
        if last[0] < 1:
            pattern_steps.append((1.0, rgb(last[1]), last[2]))
    for pos, colour, alpha in pattern_steps:
        pattern.add_color_stop_rgba(max(0.0, min(1.0, pos)), *colour, alpha)
    return pattern


def fill_source(layer, x, y, w, h):
    """The paint for the inside of a shape: its fill colour, or a linear gradient with any number of stops
    (each with its own opacity) running at `angle` degrees (0: left to right, 90: top to bottom)."""
    gradient = layer.get("gradient")
    if gradient and gradient.get("stops"):
        a = math.radians(gradient.get("angle", 0))
        cx, cy = x + w / 2, y + h / 2
        reach = (abs(w * math.cos(a)) + abs(h * math.sin(a))) / 2
        dx, dy = math.cos(a) * reach, math.sin(a) * reach
        return gradient_pattern(gradient["stops"], cx - dx, cy - dy, cx + dx, cy + dy)
    return cairo.SolidPattern(*rgb(layer.get("fill_color") or layer.get("color", "#ff3b30")), 1)


DASHES = ("solid", "dashed", "dotted", "dash-dot", "hearts", "stars")


def _heart(cr, x, y, r):
    cr.move_to(x, y + r * 0.9)
    cr.curve_to(x - r * 1.6, y - r * 0.2, x - r * 0.7, y - r * 1.2, x, y - r * 0.45)
    cr.curve_to(x + r * 0.7, y - r * 1.2, x + r * 1.6, y - r * 0.2, x, y + r * 0.9)
    cr.close_path()


def _star(cr, x, y, r):
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        d = r * (1.15 if i % 2 == 0 else 0.5)
        (cr.move_to if i == 0 else cr.line_to)(x + d * math.cos(a), y + d * math.sin(a))
    cr.close_path()


FORMS = (("ellipse", "Ellipse"), ("triangle", "Triangle"), ("diamond", "Diamond"), ("pentagon", "Pentagon"),
         ("hexagon", "Hexagon"), ("star", "Star"), ("star4", "Four-point star"), ("heart", "Heart"),
         ("arrow", "Arrow"), ("cross", "Cross"))


def _regular(n, start=-math.pi / 2, inner=None):
    pts = []
    for i in range(n * (2 if inner else 1)):
        a = start + i * math.pi * (1 if inner else 2) / n
        d = 1.0 if not inner or i % 2 == 0 else inner
        pts.append((d * math.cos(a), d * math.sin(a)))
    lo_x, hi_x = min(p[0] for p in pts), max(p[0] for p in pts)
    lo_y, hi_y = min(p[1] for p in pts), max(p[1] for p in pts)
    return [((px - lo_x) / (hi_x - lo_x), (py - lo_y) / (hi_y - lo_y)) for px, py in pts]


_FORMS = {
    "triangle": [(0.5, 0), (1, 1), (0, 1)],
    "diamond": [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)],
    "pentagon": _regular(5),
    "hexagon": _regular(6, 0),
    "star": _regular(5, inner=0.4),
    "star4": _regular(4, inner=0.4),
    "arrow": [(0, 0.3), (0.55, 0.3), (0.55, 0), (1, 0.5), (0.55, 1), (0.55, 0.7), (0, 0.7)],
    "cross": [(1 / 3, 0), (2 / 3, 0), (2 / 3, 1 / 3), (1, 1 / 3), (1, 2 / 3), (2 / 3, 2 / 3), (2 / 3, 1), (1 / 3, 1),
              (1 / 3, 2 / 3), (0, 2 / 3), (0, 1 / 3), (1 / 3, 1 / 3)],
}


def form_path(cr, form, x, y, w, h):
    """A special shape (a polygon, a star, a heart...) filling the box, as the current path."""
    if form == "heart":
        cr.move_to(x + w / 2, y + h)
        cr.curve_to(x - w * 0.15, y + h * 0.55, x + w * 0.1, y - h * 0.1, x + w / 2, y + h * 0.28)
        cr.curve_to(x + w * 0.9, y - h * 0.1, x + w * 1.15, y + h * 0.55, x + w / 2, y + h)
        cr.close_path()
        return
    for i, (fx, fy) in enumerate(_FORMS[form]):
        (cr.move_to if i == 0 else cr.line_to)(x + fx * w, y + fy * h)
    cr.close_path()


JOINS = {"miter": cairo.LINE_JOIN_MITER, "round": cairo.LINE_JOIN_ROUND, "bevel": cairo.LINE_JOIN_BEVEL}
CAPS = {"butt": cairo.LINE_CAP_BUTT, "round": cairo.LINE_CAP_ROUND, "square": cairo.LINE_CAP_SQUARE}


def stroke_styled(cr, layer, line):
    """Stroke the current path as solid, dashed, dotted... or as a row of little hearts or stars."""
    style, gap = layer.get("dash", "solid"), layer.get("gap", 1.0)
    unit = max(line, 1.0)
    join = layer.get("join") or ("miter" if layer["kind"] == "rect" or layer.get("form") else "round")
    cr.set_line_join(JOINS[join])
    cr.set_miter_limit(4.0)
    cap = CAPS.get(layer.get("cap"))
    if cap is not None:
        cr.set_line_cap(cap)
    if style == "dashed":
        cr.set_dash([unit * 3 * gap, unit * 2 * gap])
        cr.set_line_cap(cap if cap is not None else cairo.LINE_CAP_BUTT)
    elif style == "dotted":
        cr.set_dash([0.01, unit * 2 * gap])
        cr.set_line_cap(cap if cap is not None else cairo.LINE_CAP_ROUND)
    elif style == "dash-dot":
        cr.set_dash([unit * 3 * gap, unit * 1.5 * gap, 0.01, unit * 1.5 * gap])
    elif style in ("hearts", "stars"):
        path = cr.copy_path_flat()
        cr.new_path()
        step = max(3.0, unit * 3.2 * gap)
        stamp = _heart if style == "hearts" else _star
        runs, run = [], None                                   # runs of connected points
        for kind, data in path:
            if kind == cairo.PATH_MOVE_TO:
                run = [data]
                runs.append(run)
            elif kind == cairo.PATH_LINE_TO and run is not None:
                run.append(data)
            elif kind == cairo.PATH_CLOSE_PATH and run:
                run.append(run[0])
        points = []
        for run in runs:
            lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(run, run[1:])]
            total = sum(lengths)
            if total <= 0:
                continue
            closed = math.hypot(run[0][0] - run[-1][0], run[0][1] - run[-1][1]) < 1e-6
            count = max(1, round(total / step))
            every = total / count if closed else step          # a closed outline is shared out evenly: no overlaps
            ds = [k * every for k in range(count)] if closed else \
                [k * step for k in range(int(total / step + 1e-6) + 1)]
            seg, before = 0, 0.0
            for d in ds:
                while seg < len(lengths) - 1 and before + lengths[seg] < d:
                    before += lengths[seg]
                    seg += 1
                t = (d - before) / lengths[seg] if lengths[seg] else 0.0
                a, b = run[seg], run[seg + 1]
                points.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        for x, y in points:
            stamp(cr, x, y, unit * 1.3)
        cr.fill()
        return
    cr.stroke()
    cr.set_dash([])


def paint_layer(cr, layer, width, height, corner=0):
    """Any layer but blur, in picture pixel coordinates. `corner`: the picture's rounded corners (for "clip")."""
    opacity = layer.get("opacity", 1.0)
    cr.save()
    if layer.get("clip"):                                  # only inside the picture, never out on the background
        rounded(cr, 0, 0, width, height, corner)
        cr.clip()
    angle = angle_of(layer)
    if angle:
        cx, cy = centre(layer, width, height)
        cr.translate(cx, cy)
        cr.rotate(math.radians(angle))
        cr.translate(-cx, -cy)
    if opacity >= 0.999:
        _paint_layer(cr, layer, width, height)
    else:
        cr.push_group()
        _paint_layer(cr, layer, width, height)
        cr.pop_group_to_source()
        cr.paint_with_alpha(opacity)
    cr.restore()


def _paint_layer(cr, layer, width, height):
    kind = layer["kind"]
    long_side = max(width, height)
    pts = [(x * width, y * height) for x, y in layer["pts"]]
    line = layer.get("width", 0.004) * long_side
    r, g, b = rgb(layer.get("color", "#ff3b30"))
    marker = layer.get("marker") and kind in ("pen", "line", "arrow", "rect", "ellipse")
    if marker:
        line *= 4 if kind in ("pen", "line", "arrow") else 1
    cr.save()
    cr.new_path()
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_width(line)
    cr.set_source_rgba(r, g, b, 0.42 if marker else 1)
    if kind in STROKES:
        if kind == "highlight":
            cr.set_source_rgba(r, g, b, 0.42)                 # see-through, the words below stay readable
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
        cr.move_to(*pts[0])
        for i in range(1, len(pts) - 1):                      # smooth: curves through the midpoints
            mx, my = (pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2
            (cx, cy), (px, py) = cr.get_current_point(), pts[i]
            cr.curve_to(cx + 2 / 3 * (px - cx), cy + 2 / 3 * (py - cy), mx + 2 / 3 * (px - mx), my + 2 / 3 * (py - my),
                        mx, my)
        cr.line_to(*pts[-1])
        stroke_styled(cr, layer, line) if kind == "pen" else cr.stroke()
    elif kind in ENDS:
        (x0, y0), (x1, y1) = pts
        if kind == "arrow":
            a = math.atan2(y1 - y0, x1 - x0)
            head = min(max(line * 4.5, long_side * 0.018), math.hypot(x1 - x0, y1 - y0))
            bx, by = x1 - head * math.cos(a), y1 - head * math.sin(a)
            cr.move_to(x0, y0)
            cr.line_to(bx + head * 0.3 * math.cos(a), by + head * 0.3 * math.sin(a))
            stroke_styled(cr, layer, line)
            cr.move_to(x1, y1)
            for side in (1, -1):
                cr.line_to(bx + side * head * 0.55 * math.sin(a), by - side * head * 0.55 * math.cos(a))
                if side == 1:
                    cr.line_to(bx + head * 0.22 * math.cos(a), by + head * 0.22 * math.sin(a))
            cr.close_path()
            cr.fill()
        else:
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            stroke_styled(cr, layer, line)
    elif kind in ("rect", "ellipse"):
        (ax, ay), (bx, by) = pts
        x0, y0, w, h = min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay)

        def shape(d=0.0):                                       # d > 0 grows the shape, d < 0 shrinks it
            cr.new_path()
            if w + 2 * d < 1 or h + 2 * d < 1:
                return False
            if kind == "rect":
                base = min(w, h) * layer.get("round", 0.08)      # a sharp corner stays sharp when the line moves out
                rounded(cr, x0 - d, y0 - d, w + 2 * d, h + 2 * d, max(0.0, base + d) if base > 0 else 0.0,
                        radii_px(layer, w, h, d))
            elif layer.get("form") in _FORMS or layer.get("form") == "heart":
                form_path(cr, layer["form"], x0 - d, y0 - d, w + 2 * d, h + 2 * d)
            else:
                cr.save()
                cr.translate(x0 + w / 2, y0 + h / 2)
                cr.scale(w / 2 + d, h / 2 + d)
                cr.arc(0, 0, 1, 0, 2 * math.pi)
                cr.restore()
            return True
        if w > 0.5 and h > 0.5:
            if layer.get("marker"):
                shape()
                cr.fill()
            else:
                fill = layer.get("fill")

                def paint_fill():
                    if fill:                                        # solid or gradient
                        shape()
                        cr.set_source(fill_source(layer, x0, y0, w, h))
                        cr.fill()

                def paint_line():
                    if layer.get("stroke", not fill):
                        cr.set_source_rgb(r, g, b)
                        # inside / outside: the line is centred on a path moved half its width in or out, so hearts,
                        # stars and dashes are never cut off or hidden under the fill
                        d = {"inside": -line / 2, "center": 0.0, "outside": line / 2}[layer.get("stroke_align", "center")]
                        if shape(d):
                            stroke_styled(cr, layer, line)
                for step in ((paint_line, paint_fill) if layer.get("order") == "stroke_first" else (paint_fill, paint_line)):
                    step()
    elif kind == "text" and layer["text"]:
        size = layer["size"] * long_side
        x0, y0, x1, y1, pad, layout = _frame(layer, width, height)
        x, y = x0 + pad, y0 + pad
        contrast = (0.08, 0.08, 0.1) if is_light(layer["color"]) else (1, 1, 1)
        if layer.get("fill"):                                 # a box behind the text, with its own colour and border
            radius = min(x1 - x0, y1 - y0) * layer["round"] if "round" in layer else size * 0.35
            corners = radii_px(layer, x1 - x0, y1 - y0)
            rounded(cr, x0, y0, x1 - x0, y1 - y0, radius, corners)
            cr.set_source_rgb(*rgb(layer["box_color"]) if layer.get("box_color") else contrast)
            cr.fill()
            if layer.get("outline"):
                rounded(cr, x0, y0, x1 - x0, y1 - y0, radius, corners)
                cr.set_source_rgb(*rgb(layer["outline_color"]) if layer.get("outline_color") else (r, g, b))
                cr.set_line_width(max(1.0, size * 0.07))
                cr.stroke()
            cr.set_source_rgb(r, g, b)
            cr.move_to(x, y)
            PangoCairo.show_layout(cr, layout)
        else:
            if layer.get("shadow", True):                     # a soft shadow: a few faint copies spread around
                for dx, dy in ((0, 1), (0.6, 1.4), (-0.6, 1.4), (0, 2), (0, 0.4)):
                    cr.move_to(x + dx * size * 0.035, y + dy * size * 0.035)
                    cr.set_source_rgba(0, 0, 0, 0.22)
                    PangoCairo.show_layout(cr, layout)
            if layer.get("outline"):
                cr.move_to(x, y)
                PangoCairo.layout_path(cr, layout)
                cr.set_line_width(size * 0.14)
                if layer.get("outline_color"):
                    cr.set_source_rgb(*rgb(layer["outline_color"]))
                else:
                    cr.set_source_rgba(*((0, 0, 0, 0.9) if is_light(layer["color"]) else (1, 1, 1, 0.95)))
                cr.stroke()
            cr.move_to(x, y)
            cr.set_source_rgb(r, g, b)
            PangoCairo.show_layout(cr, layout)
    elif kind == "number":
        x, y = pts[0]
        radius = layer["size"] * long_side / 2
        cr.arc(x, y, radius, 0, 2 * math.pi)
        cr.fill()
        layout = _text_layout(cr, str(layer.get("number", 1)), radius * 1.15)
        w, h = layout.get_pixel_size()
        cr.set_source_rgb(*((0.08, 0.08, 0.1) if is_light(layer.get("color", "#ff3b30")) else (1, 1, 1)))
        cr.move_to(x - w / 2, y - h / 2)
        PangoCairo.show_layout(cr, layout)
    elif kind == "sticker":
        _sticker(cr, layer, *box(layer, width, height))
    cr.restore()


def blur_shape(cr, layer, x, y, w, h):
    """The outline of a blur or mosaic layer (a rounded rectangle or an ellipse) as the current path."""
    cr.new_path()
    if layer.get("oval"):
        cr.save()
        cr.translate(x + w / 2, y + h / 2)
        cr.scale(max(w, 1e-6) / 2, max(h, 1e-6) / 2)
        cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.restore()
    else:
        rounded(cr, x, y, w, h, min(w, h) * layer.get("round", 0.0), radii_px(layer, w, h))


def border_of(layer):
    """A blur or mosaic layer's outline as a layer of its own (a rectangle or ellipse without fill), or None."""
    if layer["kind"] not in ("blur", "mosaic") or not layer.get("stroke") or layer.get("width", 0) <= 0:
        return None
    keep = {k: layer[k] for k in ("pts", "color", "width", "dash", "gap", "round", "radii", "stroke_align") if k in layer}
    keep.setdefault("round", 0.0)
    return dict(keep, kind="ellipse" if layer.get("oval") else "rect", fill=False, stroke=True)


def blur_area(layer, width, height):
    """(x, y, w, h) of a blur layer, kept inside the picture, and its radius in pixels."""
    (ax, ay), (bx, by) = layer["pts"]
    x0, x1 = sorted((ax * width, bx * width))
    y0, y1 = sorted((ay * height, by * height))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
    return (x0, y0, x1 - x0, y1 - y0), layer["strength"] * max(width, height)


def canvas(width, height, backdrop):
    """Size of the finished result and where the picture sits in it: (w, h, x, y)."""
    if not backdrop:
        return width, height, 0, 0
    long_side = max(width, height)
    above, below = _extras(backdrop, long_side)
    x, y = backdrop["l"] * long_side, backdrop["t"] * long_side + above
    return (round(width + x + backdrop["r"] * long_side), round(height + y + backdrop["b"] * long_side + below),
            round(x), round(y))


def paint_background(cr, w, h, backdrop, corner=0):
    cr.save()
    rounded(cr, 0, 0, w, h, corner)
    cr.clip()
    bg = backdrop["bg"]
    if bg == "none":                                          # transparent
        cr.restore()
        return
    plain = dict(PLAIN)
    found = picture(backdrop["image"]) if bg == "image" and backdrop.get("image") else None
    if found:
        surf, iw, ih = found
        k = max(w / iw, h / ih)
        cr.translate((w - iw * k) / 2, (h - ih * k) / 2)
        cr.scale(k, k)
        cr.set_source_surface(surf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint()
    elif bg in plain or bg == "color":
        cr.set_source_rgb(*rgb(plain.get(bg, backdrop.get("color", "#5e5ce6"))))
        cr.paint()
    else:
        _i, base, blobs = next((a for a in ABSTRACT if a[0] == bg), ABSTRACT[0])
        cr.set_source_rgb(*rgb(base))
        cr.paint()
        big = max(w, h)
        for bx, by, br, colour in blobs:
            grad = cairo.RadialGradient(bx * w, by * h, 0, bx * w, by * h, br * big)
            r, g, b = rgb(colour)
            grad.add_color_stop_rgba(0, r, g, b, 1)
            grad.add_color_stop_rgba(0.55, r, g, b, 0.55)
            grad.add_color_stop_rgba(1, r, g, b, 0)
            cr.set_source(grad)
            cr.paint()
    cr.restore()


def paint_shadow(cr, x, y, width, height, radius, strength, size):
    """A soft shadow: many faint layers, so there are no visible steps."""
    if strength <= 0 or size <= 0:
        return
    n = 24
    step = 1 - (1 - min(strength, 95) / 100.0) ** (1.0 / n)
    drop = size * 0.3
    for i in range(n):
        grow = size * (0.5 - i / (n - 1.0))                   # from outside the picture to inside it
        rounded(cr, x - grow, y + drop - grow, width + 2 * grow, height + 2 * grow, max(1, radius + grow))
        cr.set_source_rgba(0, 0, 0, step)
        cr.fill()


def paint_frame(cr, width, height, backdrop):
    """Backdrop and shadow for a width x height picture whose corner is at (0, 0)."""
    w, h, x, y = canvas(width, height, backdrop)
    cr.save()
    cr.translate(-x, -y)
    long_side = max(width, height)
    paint_background(cr, w, h, backdrop, backdrop.get("bg_radius", 0) * long_side)
    cr.restore()
    paint_shadow(cr, 0, 0, width, height, backdrop["radius"] * long_side, backdrop["shadow"],
                 backdrop.get("shadow_size", 0.015) * long_side)
    above, below = _extras(backdrop, long_side)
    w, h, x, y = canvas(width, height, backdrop)
    centre = w / 2 - x                                        # the middle of the result, in picture coordinates
    bg = backdrop["bg"]
    if bg == "image":
        base = "#202020"
    elif bg == "none":
        base = "#ffffff"
    else:
        base = dict((a[0], a[1]) for a in ABSTRACT).get(bg) or dict(PLAIN).get(bg) or backdrop.get("color", "#5e5ce6")
    dark = is_light(base)
    ink = (0.1, 0.1, 0.12) if dark else (1, 1, 1)
    for text, size, middle, bold in ((backdrop.get("title"), 0.03, -above / 2, True),
                                     (backdrop.get("caption"), 0.02, height + below / 2, False)):
        if text:
            layout = _text_layout(cr, text, size * long_side, "Sans", bold, False, 1)
            tw, th = layout.get_pixel_size()
            cr.move_to(centre - tw / 2, middle - th / 2)
            cr.set_source_rgba(*ink, 0.92 if bold else 0.75)
            PangoCairo.show_layout(cr, layout)


def compose(im, layers, backdrop):
    """The finished picture: `im` (already toned) with its layers and backdrop. Returns RGBA."""
    width, height = im.size
    w, h, x, y = canvas(width, height, backdrop)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(out)
    cr.translate(x, y)
    base = surface(im)
    cr.save()
    if backdrop:
        paint_frame(cr, width, height, backdrop)
        rounded(cr, 0, 0, width, height, backdrop["radius"] * max(width, height))
        cr.clip()
    cr.set_source_surface(base, 0, 0)
    cr.paint()
    cr.restore()
    for layer in layers:
        if layer.get("hidden"):
            continue
        if layer["kind"] not in ("blur", "mosaic"):
            paint_layer(cr, layer, width, height, backdrop["radius"] * max(width, height) if backdrop else 0)
            continue
        (bx, by, bw, bh), radius = blur_area(layer, width, height)
        if bw < 1 or bh < 1:
            continue
        if layer["kind"] == "mosaic":
            cell = max(2, round(radius))
            piece = im.crop((int(bx), int(by), int(bx + bw) + 1, int(by + bh) + 1))
            small = piece.resize((max(1, piece.width // cell), max(1, piece.height // cell)), Image.BOX)
            cr.save()
            blur_shape(cr, layer, bx, by, bw, bh)
            cr.clip()
            cr.translate(int(bx), int(by))
            cr.set_source_surface(surface(small.resize(piece.size, Image.NEAREST)), 0, 0)
            cr.paint()
            cr.restore()
            if border_of(layer):
                paint_layer(cr, border_of(layer), width, height)
            continue
        pad = int(radius * 2) + 1
        left, top = max(0, int(bx) - pad), max(0, int(by) - pad)
        piece = im.crop((left, top, min(width, int(bx + bw) + pad), min(height, int(by + bh) + pad)))
        soft = surface(piece.filter(ImageFilter.GaussianBlur(radius)))
        cr.save()
        blur_shape(cr, layer, bx, by, bw, bh)
        cr.clip()
        cr.set_source_surface(soft, left, top)
        cr.paint()
        cr.restore()
        if border_of(layer):
            paint_layer(cr, border_of(layer), width, height)
    return image(out)


def backdrop_folders_glassdeck():
    """The folder list GlassDeck's snip editor keeps, if it has one."""
    try:
        import json
        with open(os.path.join(GLib.get_user_config_dir(), "glassdeck", "config.json")) as f:
            return [p for p in json.load(f).get("snip_bg_folders", []) if isinstance(p, str) and os.path.isdir(p)]
    except (OSError, ValueError, AttributeError):
        return []


def sticker_files(limit=40):
    pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")
    folder = os.path.join(pictures, "Lumi Stickers")
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith((".png", ".webp", ".svg", ".jpg")))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names[:limit]]
