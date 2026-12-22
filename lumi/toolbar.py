"""The strip of markup tools on the left, and undo / redo under it."""
import math

from gi.repository import Gtk

TOOLS = (("select", "Select and move"), ("pen", "Draw"), ("highlight", "Highlight"), ("line", "Line"),
         ("arrow", "Arrow"), ("rect", "Rectangle"), ("ellipse", "Circle / mark an area"), ("number", "Numbered marker"),
         ("text", "Text"), ("blur", "Blur"), ("sticker", "Sticker"), ("background", "Background"))


def glyph(name):
    """A small line icon drawn here, so it does not depend on the icon theme."""
    area = Gtk.DrawingArea(content_width=22, content_height=22)

    def draw(widget, cr, w, h):
        cr.scale(w / 20.0, h / 20.0)
        c = widget.get_color()
        cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        cr.set_line_width(1.25)
        cr.set_line_cap(1)
        cr.set_line_join(1)

        def path(*points, close=False):
            cr.move_to(*points[0])
            for p in points[1:]:
                cr.line_to(*p)
            if close:
                cr.close_path()
        if name == "select":
            path((5, 3), (5, 16), (8.5, 12.8), (11, 17.5), (13.2, 16.4), (10.8, 12), (15, 11.6), close=True)
            cr.stroke()
        elif name == "pen":
            path((4, 16), (5, 12.5), (13.5, 4), (16, 6.5), (7.5, 15), close=True)
            cr.stroke()
        elif name == "highlight":
            path((6, 12), (12.5, 4), (16, 7), (9.5, 15), close=True)
            cr.stroke()
            cr.set_line_width(3)
            path((4, 17.5), (14, 17.5))
            cr.stroke()
        elif name == "line":
            path((4, 16), (16, 4))
            cr.stroke()
        elif name == "arrow":
            path((4, 16), (16, 4))
            path((8.5, 4), (16, 4), (16, 11.5))
            cr.stroke()
        elif name == "rect":
            cr.rectangle(3.5, 5, 13, 10)
            cr.stroke()
        elif name == "ellipse":
            cr.save()
            cr.translate(10, 10)
            cr.scale(7.5, 6)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.stroke()
        elif name == "number":
            cr.arc(10, 10, 7.5, 0, 2 * math.pi)
            cr.stroke()
            path((8.5, 7.5), (10.5, 6), (10.5, 14))
            cr.stroke()
        elif name == "text":
            path((4, 6.5), (4, 4.5), (16, 4.5), (16, 6.5))
            path((10, 4.5), (10, 16))
            path((7.5, 16), (12.5, 16))
            cr.stroke()
        elif name == "blur":
            for row, y in enumerate((5, 10, 15)):
                for col, x in enumerate((5, 10, 15)):
                    cr.arc(x, y, 2.0 if (row + col) % 2 == 0 else 1.2, 0, 2 * math.pi)
                    cr.fill()
        elif name == "sticker":
            cr.arc(10, 10, 7.5, 0, 2 * math.pi)
            cr.stroke()
            for x in (7.3, 12.7):
                cr.arc(x, 8.3, 1.1, 0, 2 * math.pi)
                cr.fill()
            cr.arc(10, 10.5, 3.8, 0.15 * math.pi, 0.85 * math.pi)
            cr.stroke()
        elif name == "background":
            cr.rectangle(3, 3.5, 14, 13)
            cr.stroke()
            path((4, 15.5), (8.5, 10), (11.5, 13.5), (13.5, 11.5), (16, 15.5), close=True)
            cr.fill()
            cr.arc(13, 7.3, 1.6, 0, 2 * math.pi)
            cr.fill()
        elif name in ("undo", "redo"):
            if name == "redo":
                cr.translate(20, 0)
                cr.scale(-1, 1)
            path((7.5, 4), (4, 7.5), (7.5, 11))
            cr.stroke()
            cr.move_to(4, 7.5)
            cr.line_to(12, 7.5)
            cr.arc(12, 11.5, 4, -math.pi / 2, math.pi / 2)
            cr.line_to(9, 15.5)
            cr.stroke()
    area.set_draw_func(draw)
    return area


class Toolbar(Gtk.Box):
    def __init__(self, picked, undo, redo):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
        self.add_css_class("lumi-toolpill")
        self.buttons = {}
        self.loading = False
        first = None
        for name, tip in TOOLS:
            b = Gtk.ToggleButton(child=glyph(name), tooltip_text=tip)
            b.add_css_class("flat")
            b.set_halign(Gtk.Align.CENTER)
            b.set_focus_on_click(False)
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", lambda b, n=name: b.get_active() and not self.loading and picked(n))
            self.buttons[name] = b
            self.append(b)
        self.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4, margin_top=6, margin_bottom=6))
        for name, tip, run in (("undo", "Undo (Ctrl+Z)", undo), ("redo", "Redo (Ctrl+Shift+Z)", redo)):
            b = Gtk.Button(child=glyph(name), tooltip_text=tip)
            b.add_css_class("flat")
            b.set_halign(Gtk.Align.CENTER)
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, f=run: f())
            self.buttons[name] = b
            self.append(b)

    def show_tool(self, name):
        self.loading = True
        self.buttons[name].set_active(True)
        self.loading = False
