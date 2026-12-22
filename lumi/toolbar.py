"""The strip of markup tools on the left, and undo / redo under it."""
import math

from gi.repository import Gtk

TOOLS = (("select", "Select, move, resize  (hold Ctrl with any tool)"), ("pen", "Draw"), ("highlight", "Highlight"), ("line", "Line"),
         ("arrow", "Arrow"), ("rect", "Rectangle"), ("ellipse", "Circle / mark an area"), ("shape", "Special shapes (star, triangle, heart...)"), ("number", "Numbered marker"),
         ("text", "Text (drag a frame)"), ("blur", "Blur"), ("mosaic", "Mosaic"), ("sticker", "Sticker"),
         ("background", "Background"))


def markup_rounded(cr, x, y, w, h, vertical=False):
    r = 1.2
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()
    cr.fill()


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
        elif name == "shape":
            for i in range(10):
                a = -math.pi / 2 + i * math.pi / 5
                d = 7.8 if i % 2 == 0 else 3.4
                (cr.move_to if i == 0 else cr.line_to)(10 + d * math.cos(a), 10.6 + d * math.sin(a))
            cr.close_path()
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
        elif name == "mosaic":
            for row in range(3):
                for col in range(3):
                    if (row + col) % 2 == 0:
                        cr.rectangle(3.5 + col * 4.5, 3.5 + row * 4.5, 4.5, 4.5)
                        cr.fill()
            cr.rectangle(3.5, 3.5, 13.5, 13.5)
            cr.stroke()
        elif name == "background":
            cr.rectangle(3, 3.5, 14, 13)
            cr.stroke()
            path((4, 15.5), (8.5, 10), (11.5, 13.5), (13.5, 11.5), (16, 15.5), close=True)
            cr.fill()
            cr.arc(13, 7.3, 1.6, 0, 2 * math.pi)
            cr.fill()
        elif name.startswith("al-"):                         # text alignment
            for i, (a, b) in enumerate(((3, 17), (6, 14), (3, 17), (7, 13))):
                if name == "al-left":
                    path((3, 4.5 + i * 4), (3 + (b - a) * 0.9, 4.5 + i * 4))
                elif name == "al-centre":
                    path((10 - (b - a) / 2, 4.5 + i * 4), (10 + (b - a) / 2, 4.5 + i * 4))
                else:
                    path((17 - (b - a) * 0.9, 4.5 + i * 4), (17, 4.5 + i * 4))
            cr.stroke()
        elif name.startswith("ly-"):                         # put a layer against the picture's edge / middle
            how = name[3:]
            cr.set_line_width(1.25)
            if how in ("left", "right", "hcentre"):
                guide = {"left": 3.0, "right": 17.0, "hcentre": 10.0}[how]
                path((guide, 3), (guide, 17))
                cr.stroke()
                for y, length in ((6.0, 11.0), (11.0, 7.0)):
                    x0 = {"left": guide + 2, "right": guide - 2 - length, "hcentre": guide - length / 2}[how]
                    markup_rounded(cr, x0, y, length, 3.4)
            else:
                guide = {"top": 3.0, "bottom": 17.0, "vmiddle": 10.0}[how]
                path((3, guide), (17, guide))
                cr.stroke()
                for x, length in ((6.0, 11.0), (11.0, 7.0)):
                    y0 = {"top": guide + 2, "bottom": guide - 2 - length, "vmiddle": guide - length / 2}[how]
                    markup_rounded(cr, x, y0, 3.4, length, vertical=True)
        elif name in ("hdist", "vdist"):
            cr.set_line_width(1.25)
            if name == "hdist":
                path((3, 3), (3, 17))
                path((17, 3), (17, 17))
                cr.stroke()
                markup_rounded(cr, 8.3, 5.5, 3.4, 9)
            else:
                path((3, 3), (17, 3))
                path((3, 17), (17, 17))
                cr.stroke()
                markup_rounded(cr, 5.5, 8.3, 9, 3.4)
        elif name == "snap":
            cr.set_dash([2.2, 2.2])
            path((10, 2.5), (10, 17.5))
            path((2.5, 10), (17.5, 10))
            cr.stroke()
            cr.set_dash([])
            cr.arc(10, 10, 3.2, 0, 2 * math.pi)
            cr.stroke()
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
    def __init__(self, picked, undo, redo, snapped=lambda on: None):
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
        self.snap = Gtk.ToggleButton(child=glyph("snap"), tooltip_text="Snap to edges, middles and equal gaps (hold Shift to move freely)",
                                     active=True)
        self.snap.add_css_class("flat")
        self.snap.set_focus_on_click(False)
        self.snap.connect("toggled", lambda b: snapped(b.get_active()))
        self.append(self.snap)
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

    def _extra(self, glyphs, run):
        group = Gtk.Box(spacing=2)
        group.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4, margin_top=6,
                                   margin_bottom=6))
        for name, tip, arg in glyphs:
            b = Gtk.Button(child=glyph(name), tooltip_text=tip)
            b.add_css_class("flat")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, a=arg: run(a))
            group.append(b)
        self.append(group)
        return group

    def add_groups(self, text_align, layer_align):
        self.text_group = self._extra((("al-left", "Text: align left", 0), ("al-centre", "Text: centre", 1),
                                       ("al-right", "Text: align right", 2)), text_align)
        self.layer_group = self._extra((("ly-left", "Put at the left edge", "left"),
                                        ("ly-hcentre", "Centre horizontally", "hcentre"),
                                        ("ly-right", "Put at the right edge", "right"),
                                        ("ly-top", "Put at the top", "top"),
                                        ("ly-vmiddle", "Centre vertically", "vmiddle"),
                                        ("ly-bottom", "Put at the bottom", "bottom"),
                                        ("hdist", "Spread evenly, left to right (3 or more)", "hdist"),
                                        ("vdist", "Spread evenly, top to bottom (3 or more)", "vdist")), layer_align)
        self.show_context(False, False)

    def show_context(self, text, layer):
        self.text_group.set_visible(text)
        self.layer_group.set_visible(layer)
