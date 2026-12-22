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


def _swatch(paint, tip, clicked, width=30, height=24, chosen=None):
    area = Gtk.DrawingArea(content_width=width, content_height=height)

    def draw(widget, cr, w, h):
        markup.rounded(cr, 3, 3, w - 6, h - 6, 7)
        cr.save()
        cr.clip()
        paint(cr, w, h)
        cr.restore()
        markup.rounded(cr, 3.5, 3.5, w - 7, h - 7, 7)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.55)
        cr.set_line_width(1)
        cr.stroke()
        if chosen and chosen():
            markup.rounded(cr, 1, 1, w - 2, h - 2, 9)
            c = widget.get_color()
            cr.set_source_rgb(0.04, 0.52, 1.0)
            cr.set_line_width(2)
            cr.stroke()
    area.set_draw_func(draw)
    b = Gtk.Button(child=area, tooltip_text=tip)
    b.add_css_class("flat")
    b.add_css_class("lumi-swatch")
    b.set_focus_on_click(False)
    b.connect("clicked", lambda *_: clicked())
    b.area = area
    return b


def _grid(columns=6):
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=columns,
                       max_children_per_line=12, homogeneous=True, column_spacing=0, row_spacing=0)


def _heading(text):
    label = Gtk.Label(label=text, xalign=0, margin_top=4)
    label.add_css_class("lumi-subtitle")
    return label


def _toggle(label, tip, changed, icon=False):
    b = Gtk.ToggleButton(label=label, tooltip_text=tip)
    b.set_focus_on_click(False)
    b.connect("toggled", lambda b: changed(b.get_active()))
    return b


class MarkPanel(Gtk.Box):
    """`owner` is the window: set_style(key, value), set_sticker(dict), set_backdrop(changes or None), layer_*."""

    def __init__(self, owner):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.owner = owner
        self.loading = False
        self.backdrop = None
        self.swatches = []
        self.size_kind = "text"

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

        # text
        self.text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.font = Gtk.FontDialogButton(dialog=Gtk.FontDialog(), level=Gtk.FontLevel.FAMILY, use_font=True,
                                         hexpand=True)
        self.font.connect("notify::font-desc", lambda b, _p: self.loading or owner.set_style(
            "font", b.get_font_desc().get_family() or "Sans"))
        self.text_box.append(self.font)
        row = Gtk.Box(spacing=4, homogeneous=True)
        self.bold = _toggle("B", "Bold", lambda on: self.loading or owner.set_style("bold", on))
        self.italic = _toggle("I", "Italic", lambda on: self.loading or owner.set_style("italic", on))
        self.bold.add_css_class("lumi-bold")
        self.italic.add_css_class("lumi-italic")
        row.append(self.bold)
        row.append(self.italic)
        self.aligns = []
        for i, (mark, tip) in enumerate((("⯇", "Align left"), ("≡", "Centre"), ("⯈", "Align right"))):
            b = _toggle(mark, tip, lambda on, i=i: on and not self.loading and owner.set_style("align", i))
            if self.aligns:
                b.set_group(self.aligns[0])
            self.aligns.append(b)
            row.append(b)
        self.text_box.append(row)
        row = Gtk.Box(spacing=12)
        self.shadow = Gtk.CheckButton(label="Shadow")
        self.shadow.connect("toggled", lambda b: self.loading or owner.set_style("shadow", b.get_active()))
        self.outline = Gtk.CheckButton(label="Border")
        self.outline.connect("toggled", lambda b: self.loading or owner.set_style("outline", b.get_active()))
        self.box_fill = Gtk.CheckButton(label="Box")
        self.box_fill.connect("toggled", lambda b: self.loading or owner.set_style("fill", b.get_active()))
        for w in (self.shadow, self.outline, self.box_fill):
            row.append(w)
        self.text_box.append(row)
        self.style_box.append(self.text_box)

        self.thickness = _slider("Thickness", lambda v: self.loading or owner.set_style("width", v * 0.0004))
        self.corners = _slider("Corners  (sharp ↔ round)", lambda v: self.loading or owner.set_style("round", v / 200.0),
                               0, 100)
        self.opacity = _slider("Opacity", lambda v: self.loading or owner.set_style("opacity", v / 100.0), 10, 100)
        self.size = _slider("Size", self._size_changed)
        self.strength = _slider("Blur strength", lambda v: self.loading or owner.set_style("strength", v * 0.0004))
        self.fill = Gtk.CheckButton(label="Filled")
        self.fill.connect("toggled", lambda b: self.loading or owner.set_style("fill", b.get_active()))
        for w in (self.opacity, self.thickness, self.corners, self.size, self.strength, self.fill):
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

        # ---- background: its own panel on the left, laid out like GlassDeck's snip editor
        self.left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                            margin_start=12, margin_end=12)
        left = self.left

        def switch_row(label, changed):
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            sw = Gtk.Switch(valign=Gtk.Align.CENTER)
            sw.connect("notify::active", lambda s, _p: self.loading or changed(s.get_active()))
            row.append(sw)
            return row, sw
        row, self.bg_switch = switch_row("Background", lambda on: owner.set_backdrop({} if on else None))
        left.append(row)
        self.bg_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = _grid(4)
        for ident in [a[0] for a in markup.ABSTRACT]:
            self._swatch_to(grid, ident, ident.title(), {"bg": ident}, lambda b, k=ident: b["bg"] == k, 54, 40)
        self.bg_body.append(grid)
        self.bg_body.append(_heading("Plain"))
        grid = _grid(4)
        for ident, colour in markup.PLAIN:
            def paint(cr, w, h, c=colour):
                cr.set_source_rgb(*markup.rgb(c))
                cr.paint()
            grid.append(_swatch(paint, ident.title(), lambda k=ident: owner.set_backdrop({"bg": k}), 54, 40,
                                lambda k=ident: self.backdrop and self.backdrop["bg"] == k))
        grid.append(_swatch(lambda cr, w, h: self._paint_gear(cr, w, h), "Any colour", self._pick_background_colour,
                            54, 40, lambda: self.backdrop and self.backdrop["bg"] == "color"))
        grid.append(_swatch(self._paint_checker, "Transparent", lambda: owner.set_backdrop({"bg": "none"}), 54, 40,
                            lambda: self.backdrop and self.backdrop["bg"] == "none"))
        self.bg_body.append(grid)
        pictures = markup.backdrop_images()
        if pictures:
            self.bg_body.append(_heading("Pictures"))
            grid = _grid(4)
            for path in pictures:
                def paint(cr, w, h, p=path):
                    markup.paint_background(cr, w, h, dict(markup.NEW_BACKDROP, bg="image", image=p))
                grid.append(_swatch(paint, os.path.basename(path),
                                    lambda p=path: owner.set_backdrop({"bg": "image", "image": p}), 54, 40,
                                    lambda p=path: self.backdrop and self.backdrop.get("image") == p and
                                    self.backdrop["bg"] == "image"))
            self.bg_body.append(grid)
        more = Gtk.Button(label="Choose background…")
        more.connect("clicked", lambda *_: owner.choose_file(
            "Choose a background", lambda p: owner.set_backdrop({"bg": "image", "image": p}),
            (markup.backdrop_folders() + ["/usr/share/backgrounds"])[0]))
        self.bg_body.append(more)

        self.bg_body.append(_heading("Picture shape"))
        self.shapes = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=4,
                                  max_children_per_line=4, homogeneous=True, column_spacing=4, row_spacing=4)
        for name, _ratio in markup.RATIOS:
            b = Gtk.Button(label=name)
            b.add_css_class("lumi-chip")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, n=name: owner.set_backdrop({"ratio": n}))
            self.shapes.append(b)
        self.bg_body.append(self.shapes)
        self.margin_x = _slider("Margin left and right", lambda v: self.loading or owner.set_backdrop(
            {"l": v / 400, "r": v / 400}), 0, 100)
        self.margin_y = _slider("Margin above and below", lambda v: self.loading or owner.set_backdrop(
            {"t": v / 400, "b": v / 400}), 0, 100)
        self.bg_body.append(self.margin_x)
        self.bg_body.append(self.margin_y)
        self.bg_body.append(_heading("Picture position"))
        align = Gtk.Grid(row_spacing=2, column_spacing=2, halign=Gtk.Align.START)
        for i, (ax, ay) in enumerate(markup.ALIGNS):
            b = Gtk.Button(label=("◤", "▲", "◥", "◀", "●", "▶", "◣", "▼", "◢")[i],
                           tooltip_text="Align here" if i != 4 else "Centre")
            b.add_css_class("lumi-align")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, a=(ax, ay): owner.set_backdrop({"align": a}))
            align.attach(b, i % 3, i // 3, 1, 1)
        self.bg_body.append(align)
        row, self.round_switch = switch_row("Rounded corners", lambda on: owner.set_backdrop(
            {"radius": 0.015 if on else 0.0}))
        self.bg_body.append(row)
        self.radius = _slider("Picture corners", lambda v: self.loading or owner.set_backdrop({"radius": v / 1000}), 0, 80)
        self.bg_body.append(self.radius)
        row, self.shadow_switch = switch_row("Shadow", lambda on: owner.set_backdrop({"shadow": 35 if on else 0}))
        self.bg_body.append(row)
        self.shadow_size = _slider("Shadow size", lambda v: self.loading or owner.set_backdrop(
            {"shadow_size": v / 1000}), 1, 60)
        self.shadow_size.scale.set_value(15)
        self.shadow_alpha = _slider("Shadow opacity", lambda v: self.loading or owner.set_backdrop({"shadow": v}), 1, 90)
        self.bg_corner = _slider("Background corners", lambda v: self.loading or owner.set_backdrop(
            {"bg_radius": v / 1000}), 0, 80)
        for w in (self.shadow_size, self.shadow_alpha, self.bg_corner):
            self.bg_body.append(w)
        hint = Gtk.Label(label="Drag the edges, or the picture, on the image.", xalign=0, wrap=True, max_width_chars=1,
                         hexpand=True)
        hint.add_css_class("dim-label")
        self.bg_body.append(hint)
        left.append(self.bg_body)
        self.backdrop_section = self.left

        # ---- layers, the top one first
        self.layer_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=8)
        self.append(section("Layers", self.layer_list))

    def _swatch_to(self, grid, ident, tip, changes, chosen, w, h):
        def paint(cr, w, h, k=ident):
            markup.paint_background(cr, w, h, dict(markup.NEW_BACKDROP, bg=k))
        b = _swatch(paint, tip, lambda: self.owner.set_backdrop(changes), w, h,
                    lambda: bool(self.backdrop) and chosen(self.backdrop))
        grid.append(b)
        self.swatches.append(b)

    def _paint_gear(self, cr, w, h):
        colour = (self.backdrop or {}).get("color", "#5e5ce6") if (self.backdrop or {}).get("bg") == "color" else "#0a84ff"
        cr.set_source_rgb(*markup.rgb(colour))
        cr.paint()
        cr.set_source_rgb(1, 1, 1)
        cr.arc(w / 2, h / 2, 7, 0, 6.2832)
        cr.set_line_width(3)
        cr.stroke()
        for i in range(8):
            cr.save()
            cr.translate(w / 2, h / 2)
            cr.rotate(i * 0.7854)
            cr.rectangle(-1.5, -10, 3, 4)
            cr.fill()
            cr.restore()

    @staticmethod
    def _paint_checker(cr, w, h):
        for i in range(0, int(w) + 8, 8):
            for j in range(0, int(h) + 8, 8):
                v = 0.62 if (i // 8 + j // 8) % 2 else 0.84
                cr.set_source_rgb(v, v, v)
                cr.rectangle(i, j, 8, 8)
                cr.fill()

    def _pick_background_colour(self):
        dialog = Gtk.ColorDialog(with_alpha=False)

        def chosen(d, result):
            try:
                c = d.choose_rgba_finish(result)
            except GLib.Error:
                return
            self.owner.set_backdrop({"bg": "color", "color": "#%02x%02x%02x" % tuple(
                round(v * 255) for v in (c.red, c.green, c.blue))})
        dialog.choose_rgba(self.owner, None, None, chosen)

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
        shapes = markup.STROKES + markup.ENDS + ("rect", "ellipse")
        self.style_section.set_visible(kind in COLOURED or kind in ("blur", "sticker"))
        self.colours.set_visible(kind in COLOURED)
        self.custom.set_visible(kind in COLOURED)
        self.text_box.set_visible(kind == "text")
        self.thickness.set_visible(kind in shapes)
        self.corners.set_visible(kind == "rect")
        self.fill.set_visible(kind in ("rect", "ellipse"))
        self.strength.set_visible(kind == "blur")
        self.opacity.set_visible(kind in COLOURED or kind == "sticker")
        self.size.set_visible(kind in SIZES)

        def value(key, default, name=None):
            return layer[key] if layer and key in layer else style.get(name or key, default)
        width = value("width", 0.006)
        if layer and layer["kind"] == "highlight":
            width /= 4
        self.thickness.scale.set_value(width / 0.0004)
        self.corners.scale.set_value(value("round", 0.08) * 200)
        self.opacity.scale.set_value(value("opacity", 1.0) * 100)
        self.fill.set_active(bool(value("fill", False)))
        self.box_fill.set_active(bool(value("fill", False)))
        self.shadow.set_active(bool(value("shadow", True)))
        self.outline.set_active(bool(value("outline", False)))
        self.bold.set_active(bool(value("bold", True)))
        self.italic.set_active(bool(value("italic", False)))
        self.aligns[int(value("align", 1))].set_active(True)
        self.font.set_font_desc(__import__("gi").repository.Pango.FontDescription.from_string(
            value("font", "Sans")))
        colour = Gdk.RGBA()
        colour.parse(value("color", markup.PALETTE[0]))
        self.custom.set_rgba(colour)
        self.strength.scale.set_value(value("strength", 0.012) / 0.0004)
        if kind in SIZES:
            self.size_kind = kind
            key, default, step = SIZES[kind]
            self.size.scale.set_value((layer["size"] if layer else style.get(key, default)) / step)
        self.sticker_section.set_visible(tool == "sticker" or kind == "sticker")
        self.backdrop = backdrop
        self.bg_switch.set_active(bool(backdrop))
        self.bg_body.set_sensitive(bool(backdrop))
        if backdrop:
            self.bg_corner.scale.set_value(backdrop.get("bg_radius", 0) * 1000)
            self.radius.scale.set_value(backdrop["radius"] * 1000)
            self.round_switch.set_active(backdrop["radius"] > 0)
            self.shadow_switch.set_active(backdrop["shadow"] > 0)
            self.shadow_alpha.scale.set_value(max(1, backdrop["shadow"]))
            self.shadow_size.scale.set_value(backdrop.get("shadow_size", 0.015) * 1000)
            self.margin_x.scale.set_value(min(100, (backdrop["l"] + backdrop["r"]) / 2 * 400))
            self.margin_y.scale.set_value(min(100, (backdrop["t"] + backdrop["b"]) / 2 * 400))
        child = self.bg_body.get_first_child()
        while child:                                      # redraw every swatch: the ring moves
            grid = child
            if isinstance(grid, Gtk.FlowBox):
                item = grid.get_first_child()
                while item:
                    button = item.get_child()
                    if hasattr(button, "area"):
                        button.area.queue_draw()
                    item = item.get_next_sibling()
            child = child.get_next_sibling()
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
