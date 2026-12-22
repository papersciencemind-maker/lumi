"""A colour you can see and change: a small swatch that opens a palette, any colour (with a hex box) and opacity."""
import math

from gi.repository import Gdk, Gio, GLib, Gtk

from . import markup

RECENT = []                       # colours picked with the colour dialog or the hex box, newest first (shared)


def _remember(colour):
    if colour in RECENT:
        RECENT.remove(colour)
    RECENT.insert(0, colour)
    del RECENT[10:]


class ColorWell(Gtk.MenuButton):
    def __init__(self, changed, with_alpha=False, tip="Colour"):
        super().__init__(tooltip_text=tip)
        self.changed = changed
        self.with_alpha = with_alpha
        self.colour, self.alpha = "#ff3b30", 1.0
        self.quiet = False
        self.add_css_class("lumi-well")
        area = Gtk.DrawingArea(content_width=46, content_height=20)
        area.set_draw_func(self._draw)
        self.area = area
        self.set_child(area)
        self.popover = Gtk.Popover()
        self.set_popover(self.popover)
        self.popover.connect("show", lambda *_: self._build())
        self._built = False

    # ---- what is shown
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
        if self._built:
            self.quiet = True
            self.hex.set_text(colour)
            if self.with_alpha:
                self.opacity.set_value(round(alpha * 100))
            self.quiet = False

    def _set(self, colour=None, alpha=None, remember=False):
        if colour is not None:
            self.colour = colour
        if alpha is not None:
            self.alpha = alpha
        if remember:
            _remember(self.colour)
        self.area.queue_draw()
        self.quiet = True
        self.hex.set_text(self.colour)
        self.quiet = False
        self.changed(self.colour, self.alpha)

    # ---- the popover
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
        self.recent_row = Gtk.Box(spacing=4)
        box.append(self.recent_row)
        row = Gtk.Box(spacing=6)
        self.hex = Gtk.Entry(max_width_chars=9, width_chars=9, hexpand=True, placeholder_text="#rrggbb")
        self.hex.set_text(self.colour)
        self.hex.connect("activate", lambda e: self._typed(e.get_text()))
        row.append(self.hex)
        more = Gtk.Button(label="Any colour…")
        more.connect("clicked", lambda *_: self._dialog())
        row.append(more)
        drop = Gtk.Button(icon_name="color-select-symbolic", tooltip_text="Pick a colour from the picture")
        drop.connect("clicked", lambda *_: self._eyedrop())
        row.append(drop)
        box.append(row)
        if self.with_alpha:
            self.opacity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            self.opacity.set_draw_value(True)
            self.opacity.set_value(round(self.alpha * 100))
            self.opacity.connect("value-changed", lambda s: self.quiet or self._set(alpha=s.get_value() / 100))
            box.append(Gtk.Label(label="Opacity", xalign=0))
            box.append(self.opacity)
        self.popover.set_child(box)
        self._fill_recent()

    def _swatch(self, colour):
        area = Gtk.DrawingArea(content_width=26, content_height=22)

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
        for colour in RECENT[:7]:
            self.recent_row.append(self._swatch(colour))

    def _typed(self, text):
        text = text.strip()
        if not text.startswith("#"):
            text = "#" + text
        if len(text) == 4:                                   # #f80 -> #ff8800
            text = "#" + "".join(c * 2 for c in text[1:])
        if len(text) == 7:
            try:
                int(text[1:], 16)
            except ValueError:
                return
            self._set(text.lower(), remember=True)

    def _eyedrop(self):
        self.popover.popdown()
        window = self.get_root()
        if hasattr(window, "begin_pick"):
            window.begin_pick(lambda colour: self._set(colour, remember=True))

    def _dialog(self):
        dialog = Gtk.ColorDialog(with_alpha=False)
        start = Gdk.RGBA()
        start.parse(self.colour)

        def chosen(d, result):
            try:
                c = d.choose_rgba_finish(result)
            except GLib.Error:
                return
            self._set("#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue)), remember=True)
            self._fill_recent()
        dialog.choose_rgba(self.get_root(), start, None, chosen)
