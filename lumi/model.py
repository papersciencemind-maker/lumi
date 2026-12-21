"""The parts that need no window: which images are in a folder, and where the picture sits on screen."""
import os
import re

EXTENSIONS = {".png", ".jpg", ".jpeg", ".jpe", ".gif", ".webp", ".bmp", ".tif", ".tiff",
              ".svg", ".ico", ".avif", ".heic", ".heif", ".ppm", ".pgm", ".tga", ".xpm"}
MIN_ZOOM, MAX_ZOOM = 0.02, 40.0


def natural_key(name):
    """img2 before img10."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold())
            for t in re.split(r"(\d+)", name) if t]


def is_image(path):
    return os.path.splitext(path)[1].lower() in EXTENSIONS


def siblings(path):
    """The images of the folder `path` is in, sorted; `path` itself is always among them."""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    try:
        names = [e.name for e in os.scandir(folder)
                 if is_image(e.name) and not e.name.startswith(".") and e.is_file()]
    except OSError:
        names = []
    if os.path.basename(path) not in names:
        names.append(os.path.basename(path))
    return [os.path.join(folder, n) for n in sorted(names, key=natural_key)]


def fit_zoom(img_w, img_h, view_w, view_h):
    """Zoom that shows the whole picture; small pictures are not blown up."""
    if img_w <= 0 or img_h <= 0 or view_w <= 0 or view_h <= 0:
        return 1.0
    return min(view_w / img_w, view_h / img_h, 1.0)


def clamp_offset(offset, shown, room):
    """`offset` is how far the picture's middle is from the view's middle. A picture smaller than the
    view stays centred; a larger one can be moved until its edge meets the view's edge."""
    limit = max(0.0, (shown - room) / 2.0)
    return max(-limit, min(limit, offset))


def zoom_at(offset, pointer, old, new):
    """New offset so that the point of the picture under `pointer` (measured from the view's middle)
    stays under it when the zoom goes from `old` to `new`."""
    return pointer - (pointer - offset) * (new / old)


# ---- the points of a tone curve, x and y from 0 to 1
def add_point(points, x, y, near=0.04):
    """(new points, index of the one to drag): an existing point close to x, or a new one."""
    pts = [tuple(p) for p in points]
    for i, (px, py) in enumerate(pts):
        if abs(px - x) <= near:
            return pts, i
    pts.append((min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)))
    pts.sort()
    return pts, pts.index((min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)))


def move_point(points, index, x, y, gap=0.02):
    """Move one point; it cannot pass its neighbours."""
    pts = [tuple(p) for p in points]
    low = pts[index - 1][0] + gap if index > 0 else 0.0
    high = pts[index + 1][0] - gap if index < len(pts) - 1 else 1.0
    pts[index] = (min(max(x, low), high), min(max(y, 0.0), 1.0))
    return pts


def remove_point(points, index):
    """The two end points stay."""
    pts = [tuple(p) for p in points]
    if 0 < index < len(pts) - 1:
        del pts[index]
    return pts


# ---- the crop frame, in fractions of the picture: [x, y, width, height]
MIN_CROP = 0.04


def centred_crop(ratio, width, height):
    """The largest frame of `ratio` (width over height, in pixels) in the middle of a width x height picture."""
    k = ratio * height / width                  # the same ratio in fraction units
    w, h = (1.0, 1.0 / k) if k >= 1 else (k, 1.0)
    return [(1 - w) / 2, (1 - h) / 2, w, h]


def move_crop(rect, handle, dx, dy, k=None):
    """Drag `handle` ('move', or a mix of l r t b) by dx, dy fractions. k locks width / height."""
    x, y, w, h = rect
    if handle == "move":
        return [min(max(x + dx, 0.0), 1 - w), min(max(y + dy, 0.0), 1 - h), w, h]
    left, top, right, bottom = x, y, x + w, y + h
    if "l" in handle:
        left = min(max(left + dx, 0.0), right - MIN_CROP)
    if "r" in handle:
        right = max(min(right + dx, 1.0), left + MIN_CROP)
    if "t" in handle:
        top = min(max(top + dy, 0.0), bottom - MIN_CROP)
    if "b" in handle:
        bottom = max(min(bottom + dy, 1.0), top + MIN_CROP)
    w, h = right - left, bottom - top
    if k:                                       # corners only: keep the shape, anchored at the other corner
        if w / k > h:
            h = w / k
        else:
            w = h * k
        room_w = right if "l" in handle else 1 - left
        room_h = bottom if "t" in handle else 1 - top
        shrink = min(1.0, room_w / w, room_h / h)
        w, h = w * shrink, h * shrink
        left = right - w if "l" in handle else left
        top = bottom - h if "t" in handle else top
    return [left, top, w, h]
