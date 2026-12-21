"""The histogram and the tone curve, drawn with cairo."""
import numpy as np
from gi.repository import Gdk, Gtk

from . import edit, model

TINTS = {"rgb": (0.92, 0.92, 0.92), "r": (1.0, 0.36, 0.36), "g": (0.35, 0.85, 0.42), "b": (0.36, 0.58, 1.0)}


def heights(histogram):
    """A Pillow RGB histogram as three rows from 0 to 1; a single tall spike does not flatten the rest."""
    if not histogram:
        return None
    a = np.array(histogram[:768], np.float64).reshape(3, 256)
    top = np.percentile(a, 99) or a.max() or 1.0
    return np.clip(a / top, 0, 1) ** 0.8


def _rounded(cr, w, h, r=8):
    for x, y, a in ((w - r, r, -0.25), (w - r, h - r, 0), (r, h - r, 0.25), (r, r, 0.5)):
        cr.arc(x, y, r, a * 2 * np.pi, (a + 0.25) * 2 * np.pi)
    cr.close_path()


def _area(cr, row, w, h):
    cr.move_to(0, h)
    for i in range(256):
        cr.line_to(i * w / 255.0, h - row[i] * (h - 3))
    cr.line_to(w, h)
    cr.close_path()


class Histogram(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(content_height=86, hexpand=True)
        self.rows = None
        self.set_draw_func(self._draw)

    def set_histogram(self, histogram):
        self.rows = heights(histogram)
        self.queue_draw()

    def _draw(self, _w, cr, w, h):
        _rounded(cr, w, h)
        cr.set_source_rgb(0.11, 0.11, 0.12)
        cr.fill_preserve()
        cr.clip()
        if self.rows is None:
            return
        cr.set_operator(12)                                  # cairo ADD: overlaps turn light
        for row, name in zip(self.rows, ("r", "g", "b")):
            _area(cr, row, w, h)
            cr.set_source_rgba(*TINTS[name], 0.55)
            cr.fill()


class Curve(Gtk.DrawingArea):
    """Click to add a point, drag to bend; double-click or right-click a point to remove it."""

    def __init__(self, changed):
        super().__init__(content_height=220, hexpand=True)
        self.changed = changed              # changed(channel, points or None)
        self.channel = "rgb"
        self.curves = {}
        self.rows = None
        self.held = None
        self.start = (0.0, 0.0)
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", lambda *_: setattr(self, "held", None))
        self.add_controller(drag)
        drag.set_button(0)                  # one gesture for everything, so a removal is not undone by a drag
        self.last = (0, -100.0, -100.0)     # time and place of the previous press
        self.set_cursor(Gdk.Cursor.new_from_name("crosshair"))

    def points(self):
        return list(self.curves.get(self.channel) or edit.STRAIGHT)

    def show_curves(self, curves):
        self.curves = dict(curves)
        self.queue_draw()

    def set_channel(self, channel):
        self.channel = channel
        self.queue_draw()

    def set_histogram(self, histogram):
        self.rows = heights(histogram)
        self.queue_draw()

    def _put(self, points):
        straight = tuple(points) == edit.STRAIGHT
        if straight:
            self.curves.pop(self.channel, None)
        else:
            self.curves[self.channel] = tuple(points)
        self.queue_draw()
        self.changed(self.channel, None if straight else tuple(points))

    def _at(self, x, y):
        return x / max(1, self.get_width()), 1 - y / max(1, self.get_height())

    def _near(self, px, py):
        w, h = self.get_width(), self.get_height()
        for i, (x, y) in enumerate(self.points()):
            if abs(x * w - px) <= 10 and abs((1 - y) * h - py) <= 10:
                return i
        return None

    def _begin(self, gesture, x, y):
        button = gesture.get_current_button()
        now = gesture.get_current_event_time()
        twice = now - self.last[0] < 400 and abs(x - self.last[1]) < 8 and abs(y - self.last[2]) < 8
        self.last = (now, x, y)
        self.start, self.held = (x, y), None
        if button not in (0, 1, 3):
            return
        i = self._near(x, y)
        if button == 3 or (twice and i is not None):
            if i is not None:
                self._put(model.remove_point(self.points(), i))
                self.last = (0, -100.0, -100.0)
        elif i is None:
            points, i = model.add_point(self.points(), *self._at(x, y))
            self.held = i
            self._put(model.move_point(points, i, *self._at(x, y)))
        else:
            self.held = i

    def _update(self, _g, dx, dy):
        if self.held is not None and self.held < len(self.points()):
            x, y = self._at(self.start[0] + dx, self.start[1] + dy)
            self._put(model.move_point(self.points(), self.held, x, y))

    def _draw(self, _w, cr, w, h):
        _rounded(cr, w, h)
        cr.set_source_rgb(0.11, 0.11, 0.12)
        cr.fill_preserve()
        cr.clip()
        if self.rows is not None:
            row = self.rows.mean(axis=0) if self.channel == "rgb" else self.rows["rgb".index(self.channel)]
            _area(cr, row, w, h)
            cr.set_source_rgba(*TINTS[self.channel], 0.16)
            cr.fill()
        cr.set_line_width(1)
        cr.set_source_rgba(1, 1, 1, 0.14)
        for i in (1, 2, 3):
            cr.move_to(round(w * i / 4) + 0.5, 0)
            cr.line_to(round(w * i / 4) + 0.5, h)
            cr.move_to(0, round(h * i / 4) + 0.5)
            cr.line_to(w, round(h * i / 4) + 0.5)
        cr.move_to(0, h)
        cr.line_to(w, 0)
        cr.stroke()
        points = self.points()
        xs = np.linspace(0, 1, 200)
        cr.set_source_rgb(*TINTS[self.channel])
        cr.set_line_width(2)
        for i, (x, y) in enumerate(zip(xs, edit.curve_values(points, xs))):
            (cr.line_to if i else cr.move_to)(x * w, (1 - y) * h)
        cr.stroke()
        for x, y in points:
            cr.arc(x * w, (1 - y) * h, 5, 0, 2 * np.pi)
            cr.set_source_rgb(0.11, 0.11, 0.12)
            cr.fill_preserve()
            cr.set_source_rgb(*TINTS[self.channel])
            cr.stroke()
