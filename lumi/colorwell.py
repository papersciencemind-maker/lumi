"""A colour you can see and change: a small swatch that opens a palette, a field to drag in, a box for the hex code, an
eyedropper for the whole screen, and opacity."""
import colorsys
import math
import os
import sys

import cairo
from gi.repository import Gio, GLib, Gtk

from . import colours, i18n, markup


class Field(Gtk.DrawingArea):
    """Saturation and brightness in a square, the hue in a bar below."""
    PAD, HIGH = 8, 104

    def __init__(self, changed, settled):
        super().__init__(content_width=216, content_height=self.HIGH + 28)
        self.changed, self.settled = changed, settled
        self.h, self.s, self.v = 0.0, 1.0, 1.0
        self.mode = None
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", lambda g, dx, dy: self._move(self.x0 + dx, self.y0 + dy))
        drag.connect("drag-end", lambda *_: self.settled())
        self.add_controller(drag)

    def colour(self):
        return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hsv_to_rgb(self.h, self.s, self.v))

    def show_colour(self, colour):
        if colour != self.colour():         # the same colour: keep the hue, which black and grey do not have
            h, s, v = colorsys.rgb_to_hsv(*markup.rgb(colour))
            self.h, self.s, self.v = (h if s and v else self.h), s, v
        self.queue_draw()

    def _begin(self, _g, x, y):
        self.x0, self.y0 = x, y
        self.mode = "sv" if y < self.HIGH + 5 else "h"
        self._move(x, y)

    def _move(self, x, y):
        t = min(max((x - self.PAD) / (self.get_width() - 2 * self.PAD), 0), 1)
        if self.mode == "sv":
            self.s, self.v = t, 1 - min(max(y / self.HIGH, 0), 1)
        else:
            self.h = min(t, 0.9999)         # the far end is red again, but stays where it is
        self.changed(self.colour())
        self.queue_draw()

    def _draw(self, _a, cr, w, _h):
        x0, wide, high = self.PAD, w - 2 * self.PAD, self.HIGH
        pure = colorsys.hsv_to_rgb(self.h, 1, 1)
        across = cairo.LinearGradient(x0, 0, x0 + wide, 0)
        across.add_color_stop_rgb(0, 1, 1, 1)
        across.add_color_stop_rgb(1, *pure)
        down = cairo.LinearGradient(0, 0, 0, high)
        down.add_color_stop_rgba(0, 0, 0, 0, 0)
        down.add_color_stop_rgba(1, 0, 0, 0, 1)
        for paint in (across, down):
            markup.rounded(cr, x0, 0, wide, high, 9)
            cr.set_source(paint)
            cr.fill()
        px = min(max(x0 + self.s * wide, x0 + 3), x0 + wide - 3)
        py = min(max((1 - self.v) * high, 7), high - 3)
        for r, thick, col in ((6, 2, (1, 1, 1, 1)), (7.5, 1, (0, 0, 0, 0.45))):
            cr.new_sub_path()
            cr.arc(px, py, r, 0, 2 * math.pi)
            cr.set_source_rgba(*col)
            cr.set_line_width(thick)
            cr.stroke()
        by = high + 16
        markup.rounded(cr, x0, by - 5, wide, 10, 5)
        bar = cairo.LinearGradient(x0, 0, x0 + wide, 0)
        for i in range(7):
            bar.add_color_stop_rgb(i / 6, *colorsys.hsv_to_rgb(i / 6, 1, 1))
        cr.set_source(bar)
        cr.fill()
        hx = x0 + self.h * wide
        for r, col in ((8, (1, 1, 1)), (5.5, pure)):
            cr.new_sub_path()
            cr.arc(hx, by, r, 0, 2 * math.pi)
            cr.set_source_rgb(*col)
            cr.fill()


def eyedrop(window, done):
    """done(colour) for a point anywhere on the screen. The eyedropper of the other programs covers it; it is a program
    of its own (GTK 3)."""
    def ended(proc, result):
        try:
            _ok, out, _err = proc.communicate_utf8_finish(result)
            code = proc.get_exit_status() if proc.get_if_exited() else 1
        except GLib.Error:
            code, out = 1, ""
        colour = colours.parse(out or "")
        if colour:
            done(colour)
        elif code != 3:                     # it did not start: from the picture then
            window.begin_pick(done)

    def start():
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "colorpick.py")
        try:
            proc = Gio.Subprocess.new([sys.executable or "python3", "-B", helper,
                                       i18n.tr("Click to pick  ·  Esc to cancel")], Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error:
            window.begin_pick(done)
            return False
        proc.communicate_utf8_async(None, None, ended)
        return False
    GLib.timeout_add(150, start)            # a palette that was open holds the mouse until it has faded


class ColorPopover(Gtk.Popover):
    """changed(colour, alpha) for every change."""

    def __init__(self, changed, with_alpha=False):
        super().__init__()
        self.changed, self.with_alpha = changed, with_alpha
        self.colour, self.alpha = "#ff3b30", 1.0
        self.quiet = self._built = False
        self.connect("show", lambda *_: self._build())

    def open_at(self, widget, colour):
        """Under a button that is not a ColorWell."""
        if self.get_parent() is not widget:
            if self.get_parent():
                self.unparent()
            self.set_parent(widget)
            widget.connect("destroy", lambda *_: self.get_parent() is widget and self.unparent())
        self.set_color(colour)
        self.popup()

    def set_color(self, colour, alpha=1.0):
        if (colour, alpha) == (self.colour, self.alpha):
            return                          # what was just chosen here comes back: do not write over what is being typed
        self.colour, self.alpha = colour, alpha
        if self._built:
            self.quiet = True
            self.field.show_colour(colour)
            self._show_code()
            if self.with_alpha:
                self.opacity.set_value(round(alpha * 100))
            self.quiet = False

    def _show_code(self):
        self.hex.remove_css_class("error")
        self.hex.set_text(self.colour)

    def _remember(self):
        colours.remember(self.colour)
        self._fill_recent()

    def _set(self, colour=None, alpha=None, remember=False, typing=False):
        if colour is not None:
            self.colour = colour
        if alpha is not None:
            self.alpha = alpha
        if self._built:
            self.quiet = True
            self.field.show_colour(self.colour)
            if not typing:
                self._show_code()
            self.quiet = False
        if remember:
            self._remember()
        self.changed(self.colour, self.alpha)

    def _build(self):
        self._fill_recent()
        if self._built:
            return
        self._built = True
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                      margin_start=10, margin_end=10)
        grid = Gtk.Grid(row_spacing=4, column_spacing=4)
        palette = markup.PALETTE
        for i, colour in enumerate(palette):
            b = self._swatch(colour)
            grid.attach(b, i % 6, i // 6, 1, 1)
        box.append(grid)
        self.field = Field(self._set, self._remember)
        self.field.show_colour(self.colour)
        box.append(self.field)
        row = Gtk.Box(spacing=6)
        drop = Gtk.Button(icon_name="color-select-symbolic", tooltip_text="Pick a colour from the screen")
        drop.connect("clicked", lambda *_: self._eyedrop())
        row.append(drop)
        self.hex = Gtk.Entry(max_width_chars=9, width_chars=9, hexpand=True, placeholder_text="#rrggbb",
                             tooltip_text="Colour code, such as #0a84ff")
        self.hex.set_text(self.colour)
        self.hex.connect("changed", lambda e: self._typing(e.get_text()))
        self.hex.connect("activate", lambda e: self._typed(e.get_text()))
        row.append(self.hex)
        copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy the colour code")
        copy.connect("clicked", self._copy)
        row.append(copy)
        box.append(row)
        self.recent_label = Gtk.Label(label="Recent", xalign=0)
        box.append(self.recent_label)
        self.recent_row = Gtk.Box(spacing=0)
        box.append(self.recent_row)
        if self.with_alpha:
            self.opacity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            self.opacity.set_draw_value(True)
            self.opacity.set_value(round(self.alpha * 100))
            self.opacity.connect("value-changed", lambda s: self.quiet or self._set(alpha=s.get_value() / 100))
            box.append(Gtk.Label(label="Opacity", xalign=0))
            box.append(self.opacity)
        self.set_child(box)
        self._fill_recent()

    def _swatch(self, colour, wide=26):
        area = Gtk.DrawingArea(content_width=wide, content_height=22)

        def draw(_a, cr, w, h):
            markup.rounded(cr, 1, 1, w - 2, h - 2, 6)
            cr.set_source_rgb(*markup.rgb(colour))
            cr.fill_preserve()
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.6)
            cr.set_line_width(1)
            cr.stroke()
        area.set_draw_func(draw)
        b = Gtk.Button(child=area, tooltip_text=colour)
        b.add_css_class("flat")
        b.add_css_class("lumi-swatch")
        b.set_focus_on_click(False)
        b.connect("clicked", lambda *_: self._set(colour))
        return b

    def _fill_recent(self):
        if not self._built:
            return
        child = self.recent_row.get_first_child()
        while child:
            self.recent_row.remove(child)
            child = self.recent_row.get_first_child()
        found = colours.recent()
        for colour in found:
            self.recent_row.append(self._swatch(colour, 18))
        self.recent_label.set_visible(bool(found))

    def _typing(self, text):
        """Six digits are used at once."""
        self.hex.remove_css_class("error")
        colour = colours.parse(text, short=False)
        if not self.quiet and colour and colour != self.colour:
            self._set(colour, typing=True)

    def _typed(self, text):
        colour = colours.parse(text)
        if colour is None:
            self.hex.add_css_class("error")
            return
        self._set(colour, remember=True)

    def _copy(self, button):
        self.get_clipboard().set(self.colour)
        button.set_icon_name("object-select-symbolic")
        GLib.timeout_add(1100, lambda: button.set_icon_name("edit-copy-symbolic") or False)

    def _eyedrop(self):
        window = self.get_root()
        self.popdown()
        eyedrop(window, lambda colour: self._set(colour, remember=True))


class ColorWell(Gtk.MenuButton):
    def __init__(self, changed, with_alpha=False, tip="Colour"):
        super().__init__(tooltip_text=tip)
        self.changed = changed
        self.colour, self.alpha = "#ff3b30", 1.0
        self.add_css_class("lumi-well")
        self.area = Gtk.DrawingArea(content_width=46, content_height=20)
        self.area.set_draw_func(self._draw)
        self.set_child(self.area)
        self.popover = ColorPopover(self._chosen, with_alpha)
        self.set_popover(self.popover)

    def _draw(self, _a, cr, w, h):
        markup.rounded(cr, 1, 1, w - 2, h - 2, 6)
        cr.save()
        cr.clip()
        for i in range(0, int(w), 6):
            for j in range(0, int(h), 6):
                v = 0.82 if (i // 6 + j // 6) % 2 else 0.6
                cr.set_source_rgb(v, v, v)
                cr.rectangle(i, j, 6, 6)
                cr.fill()
        cr.set_source_rgba(*markup.rgb(self.colour), self.alpha)
        cr.paint()
        cr.restore()
        markup.rounded(cr, 1.5, 1.5, w - 3, h - 3, 6)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.7)
        cr.set_line_width(1)
        cr.stroke()

    def set_color(self, colour, alpha=1.0):
        self.colour, self.alpha = colour, alpha
        self.area.queue_draw()
        self.popover.set_color(colour, alpha)

    def _chosen(self, colour, alpha):
        self.colour, self.alpha = colour, alpha
        self.area.queue_draw()
        self.changed(colour, alpha)
