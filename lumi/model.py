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
