"""The side panel's content while marking up: style, stickers, background and the layer list."""
import os

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from . import markup
from .panel_parts import section

SIZES = {"text": ("text_size", 0.05, 0.0025), "number": ("number_size", 0.05, 0.0025),
         "sticker": ("sticker_size", 0.14, 0.0025)}      # style key, default, value of one slider step
COLOURED = markup.STROKES + markup.ENDS + ("rect", "ellipse", "text", "number")


def _slider(label, changed, low=1, high=100):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    name = Gtk.Label(label=label, xalign=0)
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
    scale.set_draw_value(False)
    scale.add_css_class("lumi-scale")
    scale.connect("value-changed", lambda s: changed(s.get_value()))
    box.append(name)
    box.append(scale)
    box.scale = scale
    return box


def _swatch(paint, tip, clicked, width=30, height=24):
    area = Gtk.DrawingArea(content_width=width, content_height=height)

    def draw(_a, cr, w, h):
        markup.rounded(cr, 1, 1, w - 2, h - 2, 6)
        cr.save()
        cr.clip()
        paint(cr, w, h)
        cr.restore()
        markup.rounded(cr, 1.5, 1.5, w - 3, h - 3, 6)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.6)
        cr.set_line_width(1)
        cr.stroke()
    area.set_draw_func(draw)
    b = Gtk.Button(child=area, tooltip_text=tip)
    b.add_css_class("flat")
    b.add_css_class("lumi-swatch")
    b.set_focus_on_click(False)
    b.connect("clicked", lambda *_: clicked())
    return b


def _grid(columns=6):
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=columns,
                       max_children_per_line=12, homogeneous=True, column_spacing=0, row_spacing=0)


class MarkPanel(Gtk.Box):
    """`owner` is the window: style(key, value), sticker(dict), backdrop(changes or None), and the layer list."""

    def __init__(self, owner):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.owner = owner
        self.loading = False

        # ---- style
        self.style_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
        self.colours = _grid()
        for colour in markup.PALETTE:
            def paint(cr, w, h, c=colour):
                cr.set_source_rgb(*markup.rgb(c))
                cr.paint()
            self.colours.append(_swatch(paint, colour, lambda c=colour: owner.set_style("color", c), 24, 24))
        self.custom = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), tooltip_text="Any colour")
        self.custom.connect("notify::rgba", self._custom_colour)
        self.style_box.append(self.colours)
        self.style_box.append(self.custom)
        self.thickness = _slider("Thickness", lambda v: self.loading or owner.set_style("width", v * 0.0004))
        self.size = _slider("Size", self._size_changed)
        self.strength = _slider("Blur strength", lambda v: self.loading or owner.set_style("strength", v * 0.0004))
        self.fill = Gtk.CheckButton(label="Filled")
        self.fill.connect("toggled", lambda b: self.loading or owner.set_style("fill", b.get_active()))
        for w in (self.thickness, self.size, self.strength, self.fill):
            self.style_box.append(w)
        self.style_section = section("Style", self.style_box)
        self.append(self.style_section)

        # ---- stickers
        self.stickers = _grid()
        for emoji in markup.STICKERS:
            b = Gtk.Button(label=emoji)
            b.add_css_class("flat")
            b.add_css_class("lumi-emoji")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, e=emoji: owner.set_sticker({"emoji": e}))
            self.stickers.append(b)
        for path in markup.sticker_files():
            self._add_sticker_file(path)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
        box.append(self.stickers)
        mine = Gtk.Button(label="Picture as sticker…",
                          tooltip_text="Files in Pictures/Lumi Stickers are listed here too")
        mine.connect("clicked", lambda *_: owner.choose_file("Choose a sticker",
                                                             lambda p: owner.set_sticker({"image": p})))
        box.append(mine)
        self.sticker_section = section("Stickers", box)
        self.append(self.sticker_section)

        # ---- background
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
        grid = _grid(5)
        none = Gtk.Button(label="✕", tooltip_text="No background")
        none.add_css_class("flat")
        none.connect("clicked", lambda *_: owner.set_backdrop(None))
        grid.append(none)
        for ident in [a[0] for a in markup.ABSTRACT] + [p[0] for p in markup.PLAIN]:
            def paint(cr, w, h, k=ident):
                markup.paint_background(cr, w, h, dict(markup.NEW_BACKDROP, bg=k))
            grid.append(_swatch(paint, ident.title(), lambda k=ident: owner.set_backdrop({"bg": k}), 38, 28))
        for path in markup.backdrop_images():
            def paint(cr, w, h, p=path):
                markup.paint_background(cr, w, h, dict(markup.NEW_BACKDROP, bg="image", image=p))
            grid.append(_swatch(paint, os.path.basename(path),
                                lambda p=path: owner.set_backdrop({"bg": "image", "image": p}), 38, 28))
        box.append(grid)
        more = Gtk.Button(label="Choose picture…")
        more.connect("clicked", lambda *_: owner.choose_file(
            "Choose a background", lambda p: owner.set_backdrop({"bg": "image", "image": p}),
            (markup.backdrop_folders() + ["/usr/share/backgrounds"])[0]))
        box.append(more)
        self.backdrop_more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.pad = _slider("Margin", lambda v: self.loading or owner.set_backdrop({"pad": v / 400}), 0, 100)
        self.radius = _slider("Picture corners", lambda v: self.loading or owner.set_backdrop({"radius": v / 1000}), 0, 80)
        self.shadow = _slider("Shadow", lambda v: self.loading or owner.set_backdrop({"shadow": v}), 0, 90)
        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label="Shape", xalign=0, hexpand=True))
        self.ratio = Gtk.DropDown.new_from_strings([r[0] for r in markup.RATIOS])
        self.ratio.connect("notify::selected", lambda *_: self.loading or owner.set_backdrop(
            {"ratio": markup.RATIOS[self.ratio.get_selected()][0]}))
        row.append(self.ratio)
        for w in (self.pad, self.radius, self.shadow, row):
            self.backdrop_more.append(w)
        box.append(self.backdrop_more)
        self.backdrop_section = section("Background", box)
        self.append(self.backdrop_section)

        # ---- layers, the top one first
        self.layer_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=8)
        self.append(section("Layers", self.layer_list))

    def _add_sticker_file(self, path):
        image = Gtk.Image.new_from_file(path)
        image.set_pixel_size(26)
        b = Gtk.Button(child=image, tooltip_text=os.path.basename(path))
        b.add_css_class("flat")
        b.set_focus_on_click(False)
        b.connect("clicked", lambda *_: self.owner.set_sticker({"image": path}))
        self.stickers.append(b)

    def _custom_colour(self, button, _p):
        if not self.loading:
            c = button.get_rgba()
            self.owner.set_style("color", "#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue)))

    def _size_changed(self, value):
        if not self.loading:
            key, _default, step = SIZES[self.size_kind]
            self.owner.set_style(key, value * step)

    # ---- called by the window
    def refresh(self, tool, layers, selected, backdrop, style):
        self.loading = True
        layer = layers[selected] if selected is not None and selected < len(layers) else None
        kind = layer["kind"] if layer else tool
        self.style_section.set_visible(kind in COLOURED or kind in ("blur", "sticker"))
        self.colours.set_visible(kind in COLOURED)
        self.custom.set_visible(kind in COLOURED)
        self.thickness.set_visible(kind in markup.STROKES + markup.ENDS + ("rect", "ellipse"))
        self.fill.set_visible(kind in ("rect", "ellipse", "text"))
        self.strength.set_visible(kind == "blur")
        self.size.set_visible(kind in SIZES)

        def value(key, default, name=None):
            return layer[key] if layer and key in layer else style.get(name or key, default)
        width = value("width", 0.006)
        if layer and layer["kind"] == "highlight":
            width /= 4
        self.thickness.scale.set_value(width / 0.0004)
        self.fill.set_active(bool(value("fill", False)))
        colour = Gdk.RGBA()
        colour.parse(value("color", markup.PALETTE[0]))
        self.custom.set_rgba(colour)
        self.strength.scale.set_value(value("strength", 0.012) / 0.0004)
        if kind in SIZES:
            self.size_kind = kind
            key, default, step = SIZES[kind]
            self.size.scale.set_value((layer["size"] if layer else style.get(key, default)) / step)
        self.sticker_section.set_visible(tool == "sticker" or kind == "sticker")
        self.backdrop_section.set_visible(tool == "background")
        self.backdrop_more.set_visible(bool(backdrop))
        if backdrop:
            self.pad.scale.set_value(backdrop["pad"] * 400)
            self.radius.scale.set_value(backdrop["radius"] * 1000)
            self.shadow.scale.set_value(backdrop["shadow"])
            self.ratio.set_selected([r[0] for r in markup.RATIOS].index(backdrop["ratio"]))
        self._fill_layers(layers, selected)
        self.loading = False

    def _fill_layers(self, layers, selected):
        child = self.layer_list.get_first_child()
        while child:
            self.layer_list.remove(child)
            child = self.layer_list.get_first_child()
        if not layers:
            empty = Gtk.Label(label="Nothing drawn yet", xalign=0)
            empty.add_css_class("dim-label")
            self.layer_list.append(empty)

        def button(icon, tip, run, sensitive=True):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, sensitive=sensitive)
            b.add_css_class("flat")
            b.add_css_class("lumi-small")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda *_: run())
            return b
        for i in range(len(layers) - 1, -1, -1):
            layer = layers[i]
            name = markup.NAMES[layer["kind"]]
            if layer["kind"] == "text":
                name = "“%s”" % layer["text"]
            elif layer["kind"] == "number":
                name = f"Number {layer['number']}"
            elif layer.get("emoji"):
                name = "Sticker " + layer["emoji"]
            row = Gtk.Box(spacing=2)
            row.add_css_class("lumi-layer")
            if i == selected:
                row.add_css_class("chosen")
            eye = Gtk.CheckButton(active=not layer.get("hidden"), tooltip_text="Show / hide")
            eye.connect("toggled", lambda b, i=i: self.owner.layer_hidden(i, not b.get_active()))
            label = Gtk.Button(child=Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END), hexpand=True)
            label.add_css_class("flat")
            label.set_focus_on_click(False)
            label.connect("clicked", lambda _b, i=i: self.owner.layer_select(i))
            row.append(eye)
            row.append(label)
            row.append(button("go-up-symbolic", "Bring forward", lambda i=i: self.owner.layer_move(i, 1),
                              i < len(layers) - 1))
            row.append(button("go-down-symbolic", "Send back", lambda i=i: self.owner.layer_move(i, -1), i > 0))
            row.append(button("user-trash-symbolic", "Delete", lambda i=i: self.owner.layer_delete(i)))
            self.layer_list.append(row)
