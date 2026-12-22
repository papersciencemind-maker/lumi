"""An editor for a gradient: a bar with a handle for every colour stop."""
import cairo
from gi.repository import Gtk

from . import markup

HANDLE = 8.0


def default(colour):
    """From the shape's colour to nothing."""
    return {"angle": 0, "stops": ((0.0, colour, 1.0), (1.0, colour, 0.0))}


def colour_at(stops, pos):
    ordered = sorted(stops, key=lambda t: t[0])
    if pos <= ordered[0][0]:
        return ordered[0][1], ordered[0][2]
    for (p0, c0, a0), (p1, c1, a1) in zip(ordered, ordered[1:]):
        if p0 <= pos <= p1:
            t = 0 if p1 == p0 else (pos - p0) / (p1 - p0)
            mixed = tuple(u + (v - u) * t for u, v in zip(markup.rgb(c0), markup.rgb(c1)))
            return "#%02x%02x%02x" % tuple(round(v * 255) for v in mixed), a0 + (a1 - a0) * t
    return ordered[-1][1], ordered[-1][2]


PRESETS = (
    ("Sunset", ((0.0, "#ff9500", 1.0), (0.5, "#ff2d55", 1.0), (1.0, "#bf5af2", 1.0))),
    ("Ocean", ((0.0, "#00c7be", 1.0), (1.0, "#0a84ff", 1.0))),
    ("Gold", ((0.0, "#ffe259", 1.0), (1.0, "#ffa751", 1.0))),
    ("Rainbow", ((0.0, "#ff3b30", 1.0), (0.25, "#ffcc00", 1.0), (0.5, "#34c759", 1.0), (0.75, "#0a84ff", 1.0),
                 (1.0, "#bf5af2", 1.0))),
    ("Shade", ((0.0, "#000000", 0.75), (1.0, "#000000", 0.0))),
    ("Glass", ((0.0, "#ffffff", 0.55), (1.0, "#ffffff", 0.08))),
)


class GradientBar(Gtk.DrawingArea):
    def __init__(self, changed, picked):
        super().__init__(content_width=240, content_height=46, hexpand=True)
        self.changed, self.picked = changed, picked
        self.stops = list(default("#ff3b30")["stops"])
        self.angle = 0
        self.index = 0
        self._moving = False
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        self.add_controller(drag)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._pressed)
        self.add_controller(click)

    # ---- the data
    def load(self, gradient):
        self.stops = [tuple(s) for s in gradient["stops"]]
        self.angle = gradient.get("angle", 0)
        self.index = min(self.index, len(self.stops) - 1)
        self.queue_draw()

    def value(self):
        return {"angle": self.angle, "stops": tuple(self.stops)}

    def edit(self, **kw):
        """Change the chosen stop: pos=, colour=, alpha=."""
        pos, colour, alpha = self.stops[self.index]
        self.stops[self.index] = (kw.get("pos", pos), kw.get("colour", colour), kw.get("alpha", alpha))
        self.queue_draw()
        self.changed(self.value())

    def add(self):
        """A new colour in the middle of the widest gap."""
        ordered = sorted(self.stops, key=lambda t: t[0])
        edges = [(0.0,)] + [(t[0],) for t in ordered] + [(1.0,)]
        gap = max(zip(edges, edges[1:]), key=lambda p: p[1][0] - p[0][0])
        pos = (gap[0][0] + gap[1][0]) / 2
        colour, alpha = colour_at(self.stops, pos)
        self.stops.append((round(pos, 3), colour, alpha))
        self.index = len(self.stops) - 1
        self.queue_draw()
        self.picked(self.index)
        self.changed(self.value())

    def remove(self):
        if len(self.stops) > 2:
            del self.stops[self.index]
            self.index = max(0, self.index - 1)
            self.queue_draw()
            self.picked(self.index)
            self.changed(self.value())

    # ---- drawing
    def _draw(self, _a, cr, w, h):
        bar = h - 20
        x0, x1 = HANDLE, w - HANDLE
        markup.rounded(cr, x0, 2, x1 - x0, bar, 6)
        cr.save()
        cr.clip()
        for i in range(0, int(w), 8):                                    # a chequerboard shows what is see-through
            for j in range(0, int(bar) + 4, 8):
                v = 0.8 if (i // 8 + j // 8) % 2 else 0.62
                cr.set_source_rgb(v, v, v)
                cr.rectangle(i, 2 + j, 8, 8)
                cr.fill()
        pattern = markup.gradient_pattern(self.stops, x0, 0, x1, 0)
        cr.set_source(pattern)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        cr.restore()
        markup.rounded(cr, x0 + 0.5, 2.5, x1 - x0 - 1, bar - 1, 6)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.7)
        cr.set_line_width(1)
        cr.stroke()
        for i, (pos, colour, alpha) in enumerate(self.stops):
            x = x0 + pos * (x1 - x0)
            y = bar + 4
            cr.move_to(x, y)
            cr.line_to(x - 6, y + 7)
            cr.line_to(x - 6, y + 14)
            cr.line_to(x + 6, y + 14)
            cr.line_to(x + 6, y + 7)
            cr.close_path()
            cr.set_source_rgb(*markup.rgb(colour))
            cr.fill_preserve()
            cr.set_source_rgb(0.04, 0.52, 1.0) if i == self.index else cr.set_source_rgba(0.5, 0.5, 0.5, 0.9)
            cr.set_line_width(2 if i == self.index else 1)
            cr.stroke()

    # ---- the pointer
    def _stop_at(self, x):
        w = self.get_width()
        best = None
        for i, (pos, _c, _a) in enumerate(self.stops):
            d = abs(HANDLE + pos * (w - 2 * HANDLE) - x)
            if d <= 9 and (best is None or d < best[0]):
                best = (d, i)
        return best[1] if best else None

    def _pos(self, x):
        return max(0.0, min(1.0, (x - HANDLE) / max(1, self.get_width() - 2 * HANDLE)))

    def _pressed(self, g, n, x, y):
        if g.get_current_button() == 3:                                   # right click: remove the stop
            i = self._stop_at(x)
            if i is not None:
                self.index = i
                self.remove()
        elif n == 2 and self._stop_at(x) is None:                        # double click: a new stop
            colour, alpha = colour_at(self.stops, self._pos(x))
            self.stops.append((self._pos(x), colour, alpha))
            self.index = len(self.stops) - 1
            self.queue_draw()
            self.picked(self.index)
            self.changed(self.value())

    def _begin(self, _g, x, y):
        i = self._stop_at(x)
        self._moving = i is not None
        if i is not None:
            self.index = i
            self.queue_draw()
            self.picked(i)
        self._x0 = x

    def _update(self, _g, dx, dy):
        if self._moving:
            self.edit(pos=round(self._pos(self._x0 + dx), 3))

    def _end(self, *_):
        self._moving = False
