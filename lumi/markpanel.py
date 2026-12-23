"""The side panel's content while marking up: style, stickers, background and the layer list."""
import os
import re

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from . import gradient as gradients, markup
from .colorwell import ColorWell
from .fontpicker import FontPicker
from .panel_parts import section
from .switch import Toggle
from .tips import tip_for

SIZES = {"text": ("text_size", 0.035, 0.0025), "number": ("number_size", 0.05, 0.0025),
         "sticker": ("sticker_size", 0.14, 0.0025)}      # style key, default, value of one slider step
COLOURED = markup.STROKES + markup.ENDS + ("rect", "ellipse", "text", "number")


def _slider(label, changed, low=1, high=100, shown=None):
    """A named slider that also shows its number (so settings can be matched by eye)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, tooltip_text=tip_for(label))
    head = Gtk.Box()
    name = Gtk.Label(label=label, xalign=0, hexpand=True)
    value = Gtk.Entry(xalign=1, width_chars=5, max_width_chars=6, has_frame=False)   # the number can be typed
    value.set_input_purpose(Gtk.InputPurpose.DIGITS)          # a Vietnamese / Chinese input method must not touch digits
    value.set_input_hints(Gtk.InputHints.NO_EMOJI | Gtk.InputHints.NO_SPELLCHECK)
    value.add_css_class("lumi-value")
    value.add_css_class("dim-label")
    head.append(name)
    head.append(value)
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
    scale.set_draw_value(False)
    scale.add_css_class("lumi-scale")

    def moved(s):
        text = shown(s.get_value()) if shown else "%d" % round(s.get_value())
        if value.get_text() != text and not value.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN:     # never rewrite what is being typed
            value.set_text(text)
        changed(s.get_value())
    scale.connect("value-changed", moved)

    def typed(*_, grab=False):
        found = re.search(r"-?\d+(?:\.\d+)?", value.get_text())
        if found:
            number = float(found.group())
            show = shown or (lambda v: "%d" % round(v))
            best = min(range(int(low), int(high) + 1), key=lambda v: abs(
                float(re.search(r"-?\d+(?:\.\d+)?", show(v)).group()) - number))
            scale.set_value(best)
        value.set_text(shown(scale.get_value()) if shown else "%d" % round(scale.get_value()))
        if grab:
            scale.grab_focus()
    value.connect("activate", lambda *_: typed(grab=True))
    def digits(_c, keyval, _code, state):
        """Digits go straight in, so an input method (Telex, VNI...) never sees them and cannot double them."""
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        char = chr(Gdk.keyval_to_unicode(keyval)) if Gdk.keyval_to_unicode(keyval) else ""
        if not char or not char.isprintable():
            return False                                   # Backspace, arrows, Return, Tab...
        if char in "0123456789.-%":
            if value.get_selection_bounds():
                a, b = value.get_selection_bounds()
                value.delete_text(a, b)
                value.set_position(a)
            pos = value.get_position()
            value.set_position(value.insert_text(char, -1, pos))
        return True                                        # letters are not numbers: nothing to type
    keys = Gtk.EventControllerKey()
    keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", digits)
    value.add_controller(keys)
    focus = Gtk.EventControllerFocus()
    focus.connect("leave", typed)
    focus.connect("enter", lambda *_: GLib.idle_add(value.select_region, 0, -1))   # typing replaces the number
    value.add_controller(focus)
    press = Gtk.GestureClick()                       # a click puts the caret down: select it all again
    press.connect("released", lambda *_: GLib.idle_add(value.select_region, 0, -1))
    value.add_controller(press)
    box.append(head)
    box.append(scale)
    box.scale = scale
    box.name_label = name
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
        self.picks = []
        self.strength_kind = "blur"

        # ---- style
        self.style_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
        self.colours = _grid()
        for colour in markup.PALETTE:
            def paint(cr, w, h, c=colour):
                cr.set_source_rgb(*markup.rgb(c))
                cr.paint()
            self.colours.append(_swatch(paint, colour, lambda c=colour: owner.set_style("color", c), 24, 24))
        self.recent = None                                       # the last colour picked with the wheel

        def paint_recent(cr, w, h):
            cr.set_source_rgb(*markup.rgb(self.recent or "#888888"))
            cr.paint()
        self.recent_swatch = _swatch(paint_recent, "Last custom colour",
                                     lambda: owner.set_style("color", self.recent), 24, 24)
        self.recent_swatch.set_visible(False)
        self.colours.append(self.recent_swatch)
        self.colours.append(_swatch(self._paint_wheel, "Any colour…", self._pick_colour, 24, 24))
        drop = Gtk.Button(icon_name="color-select-symbolic", tooltip_text="Pick a colour from the picture")
        drop.add_css_class("flat")
        drop.set_focus_on_click(False)
        drop.connect("clicked", lambda *_: owner.begin_pick(self._picked))
        self.colours.append(drop)
        self.custom = self.colours
        self.style_box.append(self.colours)

        # text
        self.text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.font = FontPicker(lambda family: self.loading or owner.set_style("font", family))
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
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=2)
        self.text_colour = ColorWell(lambda c, a: owner.set_style("text_color", c), tip="Text colour")
        text_row = Gtk.Box(spacing=8)
        text_row.append(Gtk.Label(label="Text", xalign=0, hexpand=True))
        text_row.append(self.text_colour)
        grid.append(text_row)
        self.box_colour = ColorWell(lambda c, a: owner.set_style("box_color", c), tip="Box colour")
        self.box_fill = Toggle("Box behind the text", extra=self.box_colour)
        self.box_fill.connect("toggled", lambda b: self.loading or owner.set_style("box", b.get_active()))
        grid.append(self.box_fill)
        self.border_colour = ColorWell(lambda c, a: owner.set_style("outline_color", c), tip="Border colour")
        self.outline = Toggle("Border", extra=self.border_colour)
        self.outline.connect("toggled", lambda b: self.loading or owner.set_style("outline", b.get_active()))
        grid.append(self.outline)
        self.shadow = Toggle("Shadow")
        self.shadow.connect("toggled", lambda b: self.loading or owner.set_style("shadow", b.get_active()))
        grid.append(self.shadow)
        row = grid
        self.text_box.append(row)
        self.style_box.append(self.text_box)

        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label="Line", xalign=0, hexpand=True))
        self.dash = Gtk.DropDown.new_from_strings(["Solid", "Dashed", "Dotted", "Dash-dot", "Hearts", "Stars"])
        self.dash.connect("notify::selected", lambda d, _p: self.loading or owner.set_style(
            "dash", markup.DASHES[d.get_selected()]))
        row.append(self.dash)
        self.dash_row = row
        self.gap = _slider("Spacing", lambda v: self.loading or owner.set_style("gap", v / 50.0), 10, 200,
                           lambda v: "%d%%" % round(v * 2))
        self.marker = Toggle("Highlighter (see-through, wide)")
        self.marker.connect("toggled", lambda b: self.loading or owner.set_style("marker", b.get_active()))
        self.thickness = _slider("Thickness", lambda v: self.loading or owner.set_style("width", v * 0.0004))
        self.effect_row = Gtk.Box(spacing=8, tooltip_text="Draw a shape, then turn it into a blur or a mosaic")
        self.effect_row.append(Gtk.Label(label="Effect", xalign=0, hexpand=True))
        self.effect = Gtk.DropDown.new_from_strings(["None", "Blur", "Mosaic"])
        self.effect.connect("notify::selected", lambda d, _p: self.loading or owner.set_effect(
            (None, "blur", "mosaic")[d.get_selected()]))
        self.effect_row.append(self.effect)
        self.form_row = Gtk.Box(spacing=8)
        self.form_row.append(Gtk.Label(label="Shape", xalign=0, hexpand=True))
        self.form = Gtk.DropDown.new_from_strings([name for _k, name in markup.FORMS])
        self.form.connect("notify::selected", lambda d, _p: self.loading or owner.set_style(
            "form", markup.FORMS[d.get_selected()][0]))
        self.form_row.append(self.form)
        self.blur_shape_row = Gtk.Box(spacing=8)
        self.blur_shape_row.append(Gtk.Label(label="Shape", xalign=0, hexpand=True))
        self.blur_shape = Gtk.DropDown.new_from_strings(["Rectangle", "Ellipse"])
        self.blur_shape.connect("notify::selected", lambda d, _p: self.loading or owner.set_style(
            "oval", d.get_selected() == 1))
        self.blur_shape_row.append(self.blur_shape)
        self.corners = _slider("Corners  (sharp ↔ round)", lambda v: self.loading or owner.set_style("round", v / 200.0),
                               0, 100)
        self.opacity = _slider("Opacity", lambda v: self.loading or owner.set_style("opacity", v / 100.0), 10, 100)
        self.clip = Toggle("Only show inside the picture")
        self.clip.connect("toggled", lambda b: self.loading or owner.set_style("clip", b.get_active()))
        self.size = _slider("Size", self._size_changed)
        self.strength = _slider("Blur strength", self._strength_changed)
        self._build_shape_box(owner)
        self.squircle_row = Gtk.Box(spacing=8, tooltip_text="Smooth squircle corners (on) or ordinary round ones (off), "
                                    "for the background, the picture and every shape")
        self.squircle_row.append(Gtk.Label(label="Squircle corners", xalign=0, hexpand=True))
        self.squircle = Gtk.Switch(valign=Gtk.Align.CENTER, active=markup.SQUIRCLE)
        self.squircle.connect("notify::active", lambda sw, _p: self.loading or owner.set_squircle(sw.get_active()))
        self.squircle_row.append(self.squircle)
        self.style_box.append(self.squircle_row)
        for w in (self.effect_row, self.opacity, self.thickness, self.form_row, self.blur_shape_row, self.dash_row, self.gap, self.corners, self.marker, self.size, self.strength,
                  self.shape_box, self.shape_box.join_row, self.shape_box.cap_row, self.clip):
            self.style_box.append(w)
        self.no_style = Gtk.Label(label="Choose a tool or a layer to style it.", xalign=0, wrap=True)
        self.no_style.add_css_class("dim-label")
        self.style_box.append(self.no_style)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=False,
                                      propagate_natural_height=False, min_content_height=430, max_content_height=430,
                                      overlay_scrolling=False)     # the bar gets its own strip, not on top of the switches
        scroller.set_child(self.style_box)
        self.style_section = section("Style", scroller)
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
        self.fold = Gtk.Button(icon_name="pan-down-symbolic", tooltip_text="Fold or unfold the settings (the background stays)")
        self.fold.add_css_class("flat")
        self.fold.add_css_class("lumi-small")
        self.fold.connect("clicked", lambda *_: self._fold())
        row.prepend(self.fold)
        left.append(row)
        self.bg_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.bg_reveal = Gtk.Revealer(child=self.bg_body, reveal_child=True, transition_duration=150)
        self.bg_reveal.set_hexpand(False)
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
        more = Gtk.Button(label="Choose background…")
        more.connect("clicked", lambda *_: owner.choose_background())
        self.bg_body.append(more)

        self.bg_body.append(_heading("Background dimension"))
        self.dimension = Gtk.Label(xalign=0)
        self.dimension.add_css_class("dim-label")
        self.bg_body.append(self.dimension)
        self.shapes = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=4,
                                  max_children_per_line=4, homogeneous=True, column_spacing=4, row_spacing=4)
        for name, _ratio in markup.RATIOS:
            b = Gtk.Button(label=name)
            b.add_css_class("lumi-chip")
            b.set_focus_on_click(False)
            b.connect("clicked", lambda _b, n=name: owner.set_backdrop({"ratio": n}))
            self.shapes.append(b)
        self.bg_body.append(self.shapes)
        self.long_side = 1000
        self.margin_x = _slider("Margin left and right", lambda v: self.loading or owner.set_backdrop(
            {"l": v / self.long_side, "r": v / self.long_side}), 0, 400)
        self.margin_y = _slider("Margin above and below", lambda v: self.loading or owner.set_backdrop(
            {"t": v / self.long_side, "b": v / self.long_side}), 0, 400)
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
        self.bg_body.append(_heading("Title"))
        self.title = Gtk.Entry(placeholder_text="Above the picture")
        self.title.connect("changed", lambda e: self.loading or owner.set_backdrop({"title": e.get_text()}))
        self.bg_body.append(self.title)
        self.bg_body.append(_heading("Caption"))
        self.caption = Gtk.Entry(placeholder_text="Under the picture")
        self.caption.connect("changed", lambda e: self.loading or owner.set_backdrop({"caption": e.get_text()}))
        self.bg_body.append(self.caption)
        reset = Gtk.Button(label="Reset the background settings", margin_top=6)
        reset.connect("clicked", lambda *_: owner.set_backdrop({"reset": True}))
        self.bg_body.append(reset)
        hint = Gtk.Label(label="Move the picture: use the pointer tool, or hold Ctrl and drag (or Ctrl + arrow keys). "
                               "Drag the edges to resize the background.", xalign=0, wrap=True, max_width_chars=1,
                         hexpand=True)
        hint.add_css_class("dim-label")
        self.bg_body.append(hint)
        left.append(self.bg_reveal)

        # ---- layers, the top one first
        self.layer_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=8)
        self.append(section("Layers", self.layer_list))

    def _fold(self):
        on = not self.bg_reveal.get_reveal_child()
        self.bg_reveal.set_reveal_child(on)
        self.fold.set_icon_name("pan-down-symbolic" if on else "pan-end-symbolic")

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

    @staticmethod
    def _paint_wheel(cr, w, h):
        import math
        import colorsys
        cx, cy, radius = w / 2, h / 2, min(w, h) / 2
        for i in range(24):
            r, g, b = colorsys.hsv_to_rgb(i / 24, 0.85, 1)
            cr.set_source_rgb(r, g, b)
            cr.move_to(cx, cy)
            cr.arc(cx, cy, radius, i / 24 * 2 * math.pi, (i + 1.3) / 24 * 2 * math.pi)
            cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.arc(cx, cy, radius * 0.28, 0, 2 * math.pi)
        cr.fill()

    def _picked(self, colour):
        self.recent = colour
        self.recent_swatch.set_visible(True)
        self.recent_swatch.area.queue_draw()
        self.owner.set_style("color", colour)

    def _pick_colour(self):
        dialog = Gtk.ColorDialog(with_alpha=False)

        def chosen(d, result):
            try:
                c = d.choose_rgba_finish(result)
            except GLib.Error:
                return
            self.recent = "#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue))
            self.recent_swatch.set_visible(True)
            self.recent_swatch.area.queue_draw()
            self.owner.set_style("color", self.recent)
        dialog.choose_rgba(self.owner, None, None, chosen)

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

    def _choice(self, label, key, options, tip):
        """A row of linked toggle buttons (Inkscape-style stroke settings): exactly one is on."""
        row = Gtk.Box(spacing=8, tooltip_text=tip)
        row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
        group = Gtk.Box()
        group.add_css_class("linked")
        first = None
        row.buttons = {}
        for value, text in options:
            b = Gtk.ToggleButton(label=text, focus_on_click=False)
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", lambda b, v=value: b.get_active() and not self.loading and self.owner.set_style(key, v))
            row.buttons[value] = b
            group.append(b)
        row.append(group)
        return row

    def _build_shape_box(self, owner):
        """Outline (own colour, drawn inside / on / outside the edge) and fill (a colour or a gradient)."""
        self.current_colour = markup.PALETTE[0]
        self.shape_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.stroke_well = ColorWell(lambda c, a: owner.set_style("color", c), tip="Outline colour")
        self.stroke_check = Toggle("Outline", extra=self.stroke_well)
        self.stroke_check.connect("toggled", lambda b: self.loading or owner.set_style("stroke", b.get_active()))
        grid.append(self.stroke_check)
        self.stroke_align = Gtk.DropDown.new_from_strings(["Inside", "Centre", "Outside"])
        self.stroke_align.connect("notify::selected", lambda d, _p: self.loading or owner.set_style(
            "stroke_align", ("inside", "center", "outside")[d.get_selected()]))
        align_row = Gtk.Box(spacing=8)
        align_row.append(Gtk.Label(label="Outline sits", xalign=0, hexpand=True))
        self.stroke_align.set_tooltip_text("Whether the outline is inside, on, or outside the shape's edge")
        align_row.append(self.stroke_align)
        grid.append(align_row)
        self.fill_well = ColorWell(lambda c, a: owner.set_style("fill_color", c), tip="Fill colour")
        self.fill_check = Toggle("Fill", extra=self.fill_well)
        self.fill_check.connect("toggled", lambda b: self.loading or owner.set_styles(
            {"fill": b.get_active(), "stroke": self.stroke_check.get_active()}))
        grid.append(self.fill_check)
        self.shape_box.append(grid)
        self.shape_box.join_row = self._choice("Join", "join", (("miter", "Miter"), ("round", "Round"), ("bevel", "Bevel")),
                                           "Corners of the line")
        self.shape_box.cap_row = self._choice("Cap", "cap", (("butt", "Butt"), ("round", "Round"), ("square", "Square")),
                                           "Ends of dashes and lines")
        self.order_row = self._choice("Order", "order", (("fill_first", "Fill, line"), ("stroke_first", "Line, fill")),
                                      "What is painted first")
        self.shape_box.append(self.order_row)
        self.fill_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label="Fill with", xalign=0, hexpand=True))
        self.fill_kind = Gtk.DropDown.new_from_strings(["One colour", "Gradient"])
        self.fill_kind.connect("notify::selected", self._fill_kind_changed)
        row.append(self.fill_kind)
        self.fill_box.append(row)
        self.same_colour = Toggle("Same colour as the outline", active=True)
        self.same_colour.connect("toggled", self._same_colour_changed)
        self.fill_box.append(self.same_colour)
        self.fill_palette = Gtk.Box()                        # kept for older code: the fill colour well does the job
        # the gradient
        self.grad_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.bar = gradients.GradientBar(lambda g: self.loading or owner.set_style("gradient", g),
                                         lambda i: self._load_stop())
        self.grad_box.append(self.bar)
        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label="This colour", xalign=0, hexpand=True))
        self.stop_well = ColorWell(self._stop_colour_changed, with_alpha=True, tip="Colour of the chosen handle")
        row.append(self.stop_well)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add a colour")
        add.connect("clicked", lambda *_: self.bar.add())
        row.append(add)
        remove = Gtk.Button(icon_name="list-remove-symbolic", tooltip_text="Remove this colour")
        remove.connect("clicked", lambda *_: self.bar.remove())
        row.append(remove)
        self.grad_box.append(row)
        self.stop_pos = _slider("Position", lambda v: self.loading or self.bar.edit(pos=v / 100.0), 0, 100)
        self.angle = _slider("Direction (0° → right, 90° ↓)", lambda v: self.loading or self._angle_changed(v), 0, 360,
                             lambda v: "%d°" % round(v))
        self.grad_box.append(self.stop_pos)
        self.grad_box.append(self.angle)
        presets = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=6, max_children_per_line=6,
                              homogeneous=True, column_spacing=2, row_spacing=2)
        for name, stops in gradients.PRESETS:
            def paint(cr, w, h, st=stops):
                markup_stops = [(p, c, a) for p, c, a in st]
                cr.set_source(markup.gradient_pattern(markup_stops, 0, 0, w, 0))
                cr.paint()
            presets.append(_swatch(paint, name, lambda st=stops: self._preset(st), 34, 22))
        self.grad_box.append(Gtk.Label(label="Presets", xalign=0))
        self.grad_box.append(presets)
        self.fill_box.append(self.grad_box)
        self.shape_box.append(self.fill_box)

    def _preset(self, stops):
        g = {"angle": self.bar.angle, "stops": tuple(stops)}
        self.owner.set_style("gradient", g)

    def _fill_kind_changed(self, dropdown, _p):
        if self.loading:
            return
        if dropdown.get_selected() == 1:
            self.owner.set_style("gradient", gradients.default(self.current_colour))
        else:
            self.owner.set_style("gradient", None)

    def _same_colour_changed(self, button):
        if not self.loading:
            self.owner.set_style("fill_color", None if button.get_active() else self.current_colour)

    def _load_stop(self):
        was, self.loading = self.loading, True
        pos, colour, alpha = self.bar.stops[self.bar.index]
        self.stop_well.set_color(colour, alpha)
        self.stop_pos.scale.set_value(pos * 100)
        self.loading = was

    def _stop_colour_changed(self, colour, alpha):
        if not self.loading:
            self.bar.edit(colour=colour, alpha=round(alpha, 3))

    def _angle_changed(self, value):
        g = self.bar.value()
        g["angle"] = round(value)
        self.bar.angle = g["angle"]
        self.owner.set_style("gradient", g)

    def _strength_changed(self, value):
        if not self.loading:
            self.owner.set_style("cell" if self.strength_kind == "mosaic" else "strength", value * 0.0004)

    def _size_changed(self, value):
        if not self.loading:
            key, _default, step = SIZES[self.size_kind]
            self.owner.set_style(key, value * step)

    # ---- called by the window
    def refresh(self, tool, layers, selected, backdrop, style, size=None, picture=None):
        self.loading = True
        self.squircle.set_active(markup.SQUIRCLE)
        layer = layers[selected] if selected is not None and selected < len(layers) else None
        kind = layer["kind"] if layer else tool
        self.form_row.set_visible(kind == "ellipse" and bool(layer) or kind == "shape")
        self.effect_row.set_visible(bool(layer) and kind in ("rect", "ellipse", "blur", "mosaic") and not layer.get("form"))
        self.effect.set_selected({"blur": 1, "mosaic": 2}.get(kind, 0))
        if kind == "shape":
            kind = "ellipse"
        shapes = markup.STROKES + markup.ENDS + ("rect", "ellipse")
        self.no_style.set_visible(not (kind in COLOURED or kind in ("blur", "mosaic", "sticker", "number")))
        self.colours.set_visible(kind in COLOURED and kind not in ("rect", "ellipse", "text"))
        self.text_box.set_visible(kind == "text")
        self.thickness.set_visible(kind in shapes)
        lined = kind in ("pen", "line", "arrow", "rect", "ellipse")
        self.dash_row.set_visible(lined)
        self.marker.set_visible(lined)
        self.gap.set_visible(lined)
        blurry = kind in ("blur", "mosaic")
        boxed = kind == "text" and bool(layer and (layer.get("fill") or layer.get("outline")) or
                                        not layer and (style.get("box") or style.get("outline")))
        self.corners.set_visible(kind == "rect" or blurry or boxed)
        self.blur_shape_row.set_visible(blurry)
        self.shape_box.set_visible(kind in ("rect", "ellipse") or blurry)
        for w in (self.fill_check, self.fill_well, self.fill_box):
            w.set_visible(not blurry)
        self.thickness.set_visible(kind in shapes or blurry)
        self.dash_row.set_visible(lined or blurry)
        self.gap.set_visible(lined or blurry)
        self.strength_kind = kind
        self.strength.set_visible(kind in ("blur", "mosaic"))
        self.strength.name_label.set_text("Block size" if kind == "mosaic" else "Blur strength")
        self.opacity.set_visible(kind in COLOURED or kind == "sticker")
        self.clip.set_visible(kind in COLOURED or kind == "sticker")
        self.size.set_visible(kind in SIZES)

        def value(key, default, name=None):
            return layer[key] if layer and key in layer else style.get(name or key, default)
        width = value("width", 0.006)
        if layer and layer["kind"] == "highlight":
            width /= 4
        self.thickness.scale.set_value(width / 0.0004)
        self.corners.scale.set_value(value("round", 0.0 if kind in ("blur", "mosaic") else
                                           0.15 if kind == "text" else 0.08) * 200)
        self.blur_shape.set_selected(1 if value("oval", False) else 0)
        forms = [k for k, _n in markup.FORMS]
        wanted = value("form", "star" if tool == "shape" and not layer else "ellipse")
        self.form.set_selected(forms.index(wanted) if wanted in forms else 0)
        for key, row, default in (("join", self.shape_box.join_row, "miter" if kind == "rect" else "round"),
                                  ("cap", self.shape_box.cap_row, "butt"), ("order", self.order_row, "fill_first")):
            row.buttons[value(key, default)].set_active(True)
        self.order_row.set_visible(kind in ("rect", "ellipse"))
        self.shape_box.join_row.set_visible(lined or blurry)
        self.shape_box.cap_row.set_visible(lined or blurry)
        self.opacity.scale.set_value(value("opacity", 1.0) * 100)
        self.dash.set_selected(markup.DASHES.index(value("dash", "solid")))
        self.gap.scale.set_value(value("gap", 1.0) * 50)
        self.marker.set_active(bool(value("marker", False)))
        fill = bool(value("fill", False))
        self.fill_check.set_active(fill)
        self.stroke_check.set_active(bool(layer.get("stroke", not fill and kind != "blur" and kind != "mosaic"))
                                     if layer else style.get("stroke", True))
        self.current_colour = value("color", markup.PALETTE[0])
        grad = value("gradient", None)
        self.fill_box.set_visible(fill)
        self.fill_kind.set_selected(1 if grad else 0)
        same = not value("fill_color", None)
        self.same_colour.set_active(same)
        self.same_colour.set_visible(not grad)
        self.fill_well.set_visible(not grad and not same)
        self.stroke_well.set_color(value("color", markup.PALETTE[0]))
        self.fill_well.set_color(value("fill_color", None) or value("color", markup.PALETTE[0]))
        self.stroke_align.set_selected(("inside", "center", "outside").index(
            layer.get("stroke_align", "center") if layer else style.get("stroke_align", "inside")))
        tcolour = value("color", markup.PALETTE[0], "text_color")
        self.text_colour.set_color(tcolour)
        light = markup.is_light(tcolour)
        self.box_colour.set_color(value("box_color", None) or ("#1c1c1e" if light else "#ffffff"))
        self.border_colour.set_color(value("outline_color", None) or ("#000000" if light else "#ffffff"))
        self.clip.set_active(bool(value("clip", False)))
        self.grad_box.set_visible(bool(grad))
        if grad:
            self.bar.load(grad)
            self._load_stop()
            self.angle.scale.set_value(grad.get("angle", 0))
        self.box_fill.set_active(bool(value("fill", False, "box")))
        self.shadow.set_active(bool(value("shadow", True)))
        self.outline.set_active(bool(value("outline", False)))
        self.bold.set_active(bool(value("bold", True)))
        self.italic.set_active(bool(value("italic", False)))
        self.aligns[int(value("align", 1))].set_active(True)
        self.font.set_family(value("font", "Sans"))
        self.strength.scale.set_value(value("strength", 0.02 if kind == "mosaic" else 0.012,
                                            "cell" if kind == "mosaic" else "strength") / 0.0004)
        if kind in SIZES:
            self.size_kind = kind
            key, default, step = SIZES[kind]
            self.size.scale.set_value((layer["size"] if layer else style.get(key, default)) / step)
        self.sticker_section.set_visible(tool == "sticker" or kind == "sticker")
        self.backdrop = backdrop
        self.bg_switch.set_active(bool(backdrop))
        self.bg_body.set_sensitive(bool(backdrop))
        if backdrop:
            if size:
                self.dimension.set_text("%d × %d px" % size)
            for entry, key in ((self.title, "title"), (self.caption, "caption")):
                if entry.get_text() != backdrop.get(key, ""):
                    entry.set_text(backdrop.get(key, ""))
            self.bg_corner.scale.set_value(backdrop.get("bg_radius", 0) * 1000)
            self.radius.scale.set_value(backdrop["radius"] * 1000)
            self.round_switch.set_active(backdrop["radius"] > 0)
            self.shadow_switch.set_active(backdrop["shadow"] > 0)
            self.shadow_alpha.scale.set_value(max(1, backdrop["shadow"]))
            self.shadow_size.scale.set_value(backdrop.get("shadow_size", 0.015) * 1000)
            L = max(picture) if picture else 1000
            self.long_side = L
            for slider, a, b in ((self.margin_x, "l", "r"), (self.margin_y, "t", "b")):
                slider.scale.set_range(0, max(200, round(L * 0.5)))
                slider.scale.set_value(round((backdrop[a] + backdrop[b]) / 2 * L))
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
    def _rename(self, i, label):
        pop = Gtk.Popover()
        entry = Gtk.Entry(text=label.get_text(), width_chars=18, placeholder_text="Layer name")
        pop.set_child(entry)
        pop.set_parent(label)

        def done(*_):
            name = entry.get_text()
            pop.popdown()
            self.owner.layer_rename(i, name)
        entry.connect("activate", done)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()
        entry.grab_focus()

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
            if layer.get("form"):
                name = dict(markup.FORMS).get(layer["form"], name)
            if layer["kind"] == "text":
                name = "“%s”" % layer["text"]
            elif layer["kind"] == "number":
                name = f"Number {layer['number']}"
            elif layer.get("emoji"):
                name = "Sticker " + layer["emoji"]
            name = layer.get("name") or name
            row = Gtk.Box(spacing=2)
            row.add_css_class("lumi-layer")
            if i in self.picks:
                row.add_css_class("chosen")
            eye = Gtk.CheckButton(active=not layer.get("hidden"), tooltip_text="Show / hide")
            eye.connect("toggled", lambda b, i=i: self.owner.layer_hidden(i, not b.get_active()))
            label = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END, hexpand=True, margin_start=4)
            click = Gtk.GestureClick()
            click.connect("pressed", lambda g, n, x, y, i=i: self.owner.layer_select(i, bool(
                g.get_current_event_state() & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK))))
            label.add_controller(click)
            if layer.get("locked"):
                label.add_css_class("dim-label")
            label.set_tooltip_text("Double-click to rename")
            rename = Gtk.GestureClick()
            rename.connect("pressed", lambda g, n, x, y, i=i, lab=label: n == 2 and self._rename(i, lab))
            label.add_controller(rename)
            drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
            drag.connect("prepare", lambda _s, _x, _y, i=i: Gdk.ContentProvider.new_for_value("lumi-layer:%d" % i))
            drag.connect("drag-begin", lambda s, _d, row=row: s.set_icon(Gtk.WidgetPaintable.new(row), 10, 10))
            row.add_controller(drag)
            drop = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
            drop.connect("enter", lambda _t, _x, _y, row=row: (row.add_css_class("drop"), Gdk.DragAction.MOVE)[1])
            drop.connect("leave", lambda _t, row=row: row.remove_css_class("drop"))
            drop.connect("drop", lambda _t, text, _x, _y, i=i: text.startswith("lumi-layer:") and
                         (self.owner.layer_reorder(int(text.split(":")[1]), i), True)[1])
            row.add_controller(drop)
            row.append(eye)
            row.append(label)
            lock = Gtk.ToggleButton(icon_name="changes-prevent-symbolic" if layer.get("locked") else
                                    "changes-allow-symbolic", active=bool(layer.get("locked")),
                                    tooltip_text="Locked: can't be picked or dragged on the picture")
            lock.add_css_class("flat")
            lock.add_css_class("lumi-small")
            lock.set_focus_on_click(False)
            lock.connect("toggled", lambda b, i=i: self.owner.layer_locked(i, b.get_active()))
            row.append(lock)
            row.append(button("go-up-symbolic", "Bring forward", lambda i=i: self.owner.layer_move(i, 1),
                              i < len(layers) - 1))
            row.append(button("go-down-symbolic", "Send back", lambda i=i: self.owner.layer_move(i, -1), i > 0))
            row.append(button("user-trash-symbolic", "Delete", lambda i=i: self.owner.layer_delete(i)))
            self.layer_list.append(row)
