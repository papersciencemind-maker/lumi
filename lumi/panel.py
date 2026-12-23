"""The panel on the right: the editing tools, with the file's details folded in."""
from gi.repository import Gdk, Gtk, Pango

from . import edit, info
from .graphs import Curve, Histogram
from .markpanel import MarkPanel
from .panel_parts import section
from .switch import Toggle
from .tips import explain, tip_for

RATIOS = ("Free", "Original", "1:1", "4:3", "3:2", "16:9", "5:4")


def plain_button(text=None, icon=None, tip=None, clicked=None):
    b = Gtk.Button(label=text, tooltip_text=tip) if text else Gtk.Button(icon_name=icon, tooltip_text=tip)
    b.set_focus_on_click(False)
    if clicked:
        b.connect("clicked", lambda *_: clicked())
    return b


class Panel(Gtk.Box):
    """`owner` is the window: it keeps the edit and draws the result."""

    def __init__(self, owner):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("lumi-side")
        self.owner = owner
        self.loading = False
        self.sliders = {}

        head = Gtk.Box(spacing=8, margin_top=10, margin_bottom=6, margin_start=14, margin_end=12)
        self.title = Gtk.Label(xalign=0, hexpand=True)
        self.title.add_css_class("lumi-title")
        head.append(self.title)
        self.append(head)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=2, margin_bottom=14,
                       margin_start=14, margin_end=14)
        self.details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        body.append(self.details)
        self.tools = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.append(self.tools)
        self.marks = MarkPanel(owner)
        body.append(self.marks)
        self.advanced = Toggle("Advanced editing", active=bool(info.load_settings().get("advanced")))
        self.advanced.connect("toggled", self._advanced_toggled)
        self.tools.append(self.advanced)
        self.histogram = Histogram()
        self.tools.append(self.histogram)
        for title, keys in (("Light", edit.LIGHT), ("Colour", edit.COLOUR)):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8)
            for key, label in keys:
                box.append(self._main_slider(key, label, -100, 100, 1))
            self.tools.append(section(title, box))
        effects = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8)
        for key, label in edit.EFFECTS:
            effects.append(self._main_slider(key, label, 0 if key in ("grain", "sharpen", "denoise") else -100, 100, 1))
        self.tools.append(section("Effects", effects))
        self.curve_section = section("Curve", self._curve())
        self.hsl_section = section("HSL", self._hsl())
        self.tools.append(self.curve_section)
        self.tools.append(self.hsl_section)
        self.tools.append(section("Crop and turn", self._geometry()))
        self._show_advanced()
        scroller = Gtk.ScrolledWindow(child=body, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      overlay_scrolling=False)
        self.append(scroller)

        self.footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=12,
                              margin_start=14, margin_end=14)
        self.footer.add_css_class("lumi-foot")
        row = self.compare_row = Gtk.Box(spacing=8, homogeneous=True)
        compare = plain_button("Hold: original", tip="Hold to see the picture as it was (B)")
        press = Gtk.GestureClick()
        press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        press.connect("pressed", lambda *_: owner.compare(True))
        press.connect("released", lambda *_: owner.compare(False))
        press.connect("cancel", lambda *_: owner.compare(False))
        compare.add_controller(press)
        self.reset_button = plain_button("Reset", tip="Undo all changes to this picture", clicked=owner.reset_edit)
        self.side_button = Gtk.ToggleButton(label="Side by side", tooltip_text="Original and edited together (Y)")
        self.side_button.set_focus_on_click(False)
        self.side_button.connect("toggled", lambda b: self.loading or owner.side_by_side(b.get_active()))
        row.append(compare)
        row.append(self.side_button)
        row2 = Gtk.Box(spacing=8, homogeneous=True)
        self.save_button = plain_button("Save copy", tip="Save next to the original (Ctrl+S)", clicked=owner.save_copy)
        self.save_button.add_css_class("suggested-action")
        self.save_as_button = plain_button("Save as…", clicked=owner.save_as)
        row2.append(self.reset_button)
        row2.append(self.save_as_button)
        self.footer.append(row)
        self.footer.append(row2)
        self.footer.append(self.save_button)
        self.append(self.footer)
        explain(self)

    def _main_slider(self, key, label, low, high, step):
        def changed(v):
            self.owner.set_value(key, v)
        box, self.sliders[key] = self._slider(key, label, low, high, step, changed)
        return box

    def _show_advanced(self):
        on = self.advanced.get_active()
        for widget in (self.histogram, self.curve_section, self.hsl_section):
            widget.set_visible(on)

    def _advanced_toggled(self, *_):
        info.save_setting("advanced", self.advanced.get_active())
        self._show_advanced()
        self.owner.refresh()                       # the histogram needs a picture to count

    def set_histogram(self, histogram):
        self.histogram.set_histogram(histogram)
        self.curve.set_histogram(histogram)

    def _curve(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        row = Gtk.Box(homogeneous=True)
        row.add_css_class("linked")
        first = None
        self.curve = Curve(lambda channel, points: self.loading or self.owner.set_curve(channel, points))
        for channel, label in zip(edit.CHANNELS, ("All", "Red", "Green", "Blue")):
            b = Gtk.ToggleButton(label=label, active=channel == "rgb")
            b.set_focus_on_click(False)
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", lambda b, c=channel: b.get_active() and self.curve.set_channel(c))
            row.append(b)
        box.append(row)
        box.append(self.curve)
        box.set_tooltip_text("Click to add a point, drag to bend. Right-click a point to remove it")
        return box

    def _hsl(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8)
        dots = Gtk.Box(homogeneous=True)
        self.band = edit.BANDS[0][0]
        self.hsl_values = {}
        self.dots = {}
        first = None
        for name, _centre, colour in edit.BANDS:
            b = Gtk.ToggleButton(tooltip_text=name.capitalize(), halign=Gtk.Align.CENTER, active=first is None)
            b.add_css_class("lumi-dot")
            b.add_css_class("lumi-" + name)
            b.set_focus_on_click(False)
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", lambda b, n=name: b.get_active() and self._pick_band(n))
            dots.append(b)
            self.dots[name] = b
        box.append(dots)
        self.band_label = Gtk.Label(xalign=0, margin_top=4)
        self.band_label.add_css_class("lumi-key")
        self.band_label.add_css_class("dim-label")
        box.append(self.band_label)
        self.hsl_sliders = []
        for i, label in enumerate(("Hue", "Saturation", "Luminance")):
            def changed(v, i=i):
                values = list(self.hsl_values.get(self.band, (0, 0, 0)))
                values[i] = v
                values = tuple(values)
                if any(values):
                    self.hsl_values[self.band] = values
                else:
                    self.hsl_values.pop(self.band, None)
                self._mark_dots()
                self.owner.set_hsl(dict(self.hsl_values))
            row, scale = self._slider("hsl", label, -100, 100, 1, changed)
            box.append(row)
            self.hsl_sliders.append(scale)
        self._pick_band(self.band)
        return box

    def _pick_band(self, name):
        self.band = name
        self.band_label.set_label(name.capitalize() + " tones")
        was, self.loading = self.loading, True
        for scale, v in zip(self.hsl_sliders, self.hsl_values.get(name, (0, 0, 0))):
            scale.set_value(v)
        self.loading = was

    def _mark_dots(self):
        for name, dot in self.dots.items():
            (dot.add_css_class if name in self.hsl_values else dot.remove_css_class)("changed")

    def _slider(self, key, label, low, high, step, on_change):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        top = Gtk.Box()
        name = Gtk.Label(label=label, xalign=0, hexpand=True)
        value = Gtk.Label(label="0", xalign=1)
        value.add_css_class("dim-label")
        value.add_css_class("numeric")
        top.append(name)
        top.append(value)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, step)
        scale.set_draw_value(False)
        scale.set_has_origin(False)
        scale.set_value(0)
        scale.add_css_class("lumi-scale")

        def changed(*_):
            v = round(scale.get_value(), 1)
            v = int(v) if key != "angle" else v
            value.set_label(f"{v:+}°" if key == "angle" and v else f"{v:+}" if v else "0")
            if not self.loading:
                on_change(v)
        scale.connect("value-changed", changed)
        twice = Gtk.GestureClick()                       # double-click the name: back to zero
        twice.connect("pressed", lambda _g, n, *_: n == 2 and scale.set_value(0))
        top.add_controller(twice)
        top.set_tooltip_text((tip_for(label) + "\n" if tip_for(label) else "") + "Double-click the name to reset")
        # double-click on the slider itself: back to zero
        knob = Gtk.GestureClick()
        knob.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def pressed(gesture, n, *_):
            if n == 2:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                scale.set_value(0)
        knob.connect("pressed", pressed)
        scale.add_controller(knob)

        # the wheel: small even steps (GTK's own jumps ten at a time, a fresh picture for each)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        turned = [0.0]

        def scrolled(ctl, dx, dy):
            notches = (dx if abs(dx) > abs(dy) else -dy)
            if ctl.get_unit() == Gdk.ScrollUnit.SURFACE:
                notches /= 30.0
            turned[0] += notches
            whole = int(turned[0])
            if whole:
                turned[0] -= whole
                scale.set_value(scale.get_value() + whole * (0.5 if key == "angle" else 2))
            return True
        wheel.connect("scroll", scrolled)
        scale.add_controller(wheel)
        box.set_tooltip_text(top.get_tooltip_text())
        box.append(top)
        box.append(scale)
        return box, scale

    def _geometry(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        turns = Gtk.Box(spacing=6, homogeneous=True)
        turns.append(plain_button(icon="object-rotate-left-symbolic", tip="Turn left",
                                  clicked=lambda: self.owner.turn(-1)))
        turns.append(plain_button(icon="object-rotate-right-symbolic", tip="Turn right",
                                  clicked=lambda: self.owner.turn(1)))
        turns.append(plain_button(icon="object-flip-horizontal-symbolic", tip="Flip left ↔ right",
                                  clicked=lambda: self.owner.flip(True)))
        turns.append(plain_button(icon="object-flip-vertical-symbolic", tip="Flip top ↔ bottom",
                                  clicked=lambda: self.owner.flip(False)))
        box.append(turns)
        box.append(self._main_slider("angle", "Straighten", -45, 45, 0.5))
        row = Gtk.Box(spacing=6)
        self.ratio = Gtk.DropDown.new_from_strings(list(RATIOS))
        self.ratio.set_hexpand(True)
        self.ratio.set_tooltip_text("Shape of the crop frame: free, as the original, or a fixed ratio")
        self.ratio.connect("notify::selected", lambda *_: self.loading or self.owner.set_ratio())
        self.swap = Gtk.ToggleButton(icon_name="object-rotate-right-symbolic", tooltip_text="Portrait / landscape")
        self.swap.set_icon_name("view-refresh-symbolic")
        self.swap.set_focus_on_click(False)
        self.swap.connect("toggled", lambda *_: self.loading or self.owner.set_ratio())
        row.append(self.ratio)
        row.append(self.swap)
        box.append(row)
        self.crop_button = Gtk.ToggleButton(label="Crop")
        self.crop_button.set_focus_on_click(False)
        self.crop_button.connect("toggled", lambda b: self.loading or self.owner.crop_mode(b.get_active()))
        box.append(self.crop_button)
        return box

    # ---- called by the window
    def ratio_name(self):
        return RATIOS[self.ratio.get_selected()]

    def load(self, values):
        """Show the settings of the picture now on screen."""
        self.loading = True
        for key, scale in self.sliders.items():
            scale.set_value(values[key])
        self.curve.show_curves(values["curve"])
        self.hsl_values = dict(values["hsl"])
        self._mark_dots()
        self._pick_band(self.band)
        self.loading = False

    def set_side_state(self, on):
        self.loading = True
        self.side_button.set_active(on)
        self.loading = False

    def set_crop_state(self, on, fresh=False):
        self.loading = True
        self.crop_button.set_active(on)
        self.crop_button.set_label("Done cropping" if on else "Crop")
        if fresh:
            self.ratio.set_selected(0)
            self.swap.set_active(False)
        self.loading = False

    def fill_details(self, path, picture):
        child = self.details.get_first_child()
        while child:
            self.details.remove(child)
            child = self.details.get_first_child()
        for label, value in (info.details(path, picture) if path else []):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            key = Gtk.Label(label=label, xalign=0)
            key.add_css_class("dim-label")
            key.add_css_class("lumi-key")
            text = Gtk.Label(label=value, xalign=0, selectable=True, wrap=True, max_width_chars=22,
                             width_chars=22, wrap_mode=Pango.WrapMode.WORD_CHAR)
            text.set_can_focus(False)
            row.append(key)
            row.append(text)
            self.details.append(row)
