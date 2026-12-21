"""The picture shown while editing: only the pixels the screen needs, at the sharpness it needs them.

The geometry and the resizing are kept between calls, so moving a tone slider only redoes the tones."""
from PIL import Image

from . import edit
from .edit import WHOLE

PROXY = 2600            # long side of the stand-in used while the screen needs no more
SMALL = 900             # the rest of the picture, around a zoomed-in part
MARGIN = 0.05           # drawn around the visible part, so a small pan stays sharp


def _shrunk(im, long_side):
    k = long_side / max(im.size)
    if k >= 0.999:
        return im
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.BILINEAR,
                     reducing_gap=2.0)


class Preview:
    def __init__(self, load):
        self.load = load            # path -> Pillow image
        self.path = None
        self.cache = {}

    def open(self, path):
        if path != self.path:
            self.path = None
            self.full = self.load(path)
            self.proxy = _shrunk(self.full, PROXY)
            self.cache = {}
            self.path = path

    def forget(self):
        self.path = None
        self.cache = {}

    def _kept(self, slot, key, make):
        if self.cache.get(slot, (None,))[0] != key:
            self.cache[slot] = (key, make())
        return self.cache[slot][1]

    def render(self, e, crop, region=WHOLE, scale=1.0):
        """region: the visible part as fractions (x0, y0, x1, y1); scale: screen pixels per picture pixel.
        Returns (whole picture, sharp part or None, fractions the sharp part covers)."""
        size = edit.output_size if crop else edit.frame_size
        out_w, out_h = size(self.full.width, self.full.height, e)
        sharp = scale > max(self.proxy.size) / max(self.full.size) + 0.001
        geometry = (e["quarter"], e["flip_h"], e["flip_v"], e["angle"],
                    tuple(e["crop"]) if crop and e["crop"] else None, sharp)
        g = self._kept("geometry", geometry,
                       lambda: edit.geometry(self.full if sharp else self.proxy, e, crop, fast=True))
        x0, y0, x1, y1 = region
        if x0 <= 0.001 and y0 <= 0.001 and x1 >= 0.999 and y1 >= 0.999:
            wanted = min(max(round(max(out_w, out_h) * min(scale, 1.0)), SMALL), max(g.size))
            base = self._kept("base", (geometry, wanted), lambda: _shrunk(g, wanted))
            return edit.toned(base, e, WHOLE, (out_w, out_h)), None, WHOLE
        base = self._kept("base", (geometry, SMALL), lambda: _shrunk(g, SMALL))
        pad_x, pad_y = (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
        box = (max(0, int((x0 - pad_x) * g.width)), max(0, int((y0 - pad_y) * g.height)),
               min(g.width, int((x1 + pad_x) * g.width) + 1), min(g.height, int((y1 + pad_y) * g.height) + 1))
        k = min(1.0, scale * out_w / g.width)              # never more pixels than the screen shows

        def part():
            piece = g.crop(box)
            return piece if k >= 0.999 else _shrunk(piece, max(1, round(max(piece.size) * k)))
        detail = self._kept("detail", (geometry, box, round(k, 3)), part)
        covered = (box[0] / g.width, box[1] / g.height, box[2] / g.width, box[3] / g.height)
        return edit.toned(base, e, WHOLE, (out_w, out_h)), edit.toned(detail, e, covered, (out_w, out_h)), covered
