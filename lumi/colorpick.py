"""Choosing a colour: a field to drag in, a box for the hex code, an eyedropper for the screen, and the colours used last.

The same file in GlassDeck, MacMint, WaveDock and Lumi: keep the copies alike. It needs nothing of the program around
it; the colours used last are shared between them. A program with translations puts its own function in colorpick.tr.
ColorButton stands in for Gtk.ColorButton. Run as a program it is the eyedropper alone and prints the colour: for Lumi,
whose GTK 4 cannot cover the screen (colorpick.py [the hint under the colour])."""
import colorsys
import json
import math
import os
import re
import weakref

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, GObject, Gtk, Pango, PangoCairo

COLORS = ("#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00c7be", "#0a84ff", "#5e5ce6", "#bf5af2", "#ff2d55",
          "#ffffff", "#e5e5ea", "#aeaeb2", "#8e8e93", "#636366", "#3a3a3c", "#1c1c1e", "#000000", "#a2845e")
KEEP = 8                            # how many colours are remembered
_panels = weakref.WeakSet()         # those on screen show a new colour at once
_styled = []


def tr(text):
    return text


def _tr(text):
    return tr(text)                 # looked up when used: the program may have put in its own


# ------------------------------------------------------------- colour codes
def rgb(code):
    return tuple(int(code[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def to_hex(r, g, b):
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def parse(text, short=True):
    """What was typed or pasted as "#rrggbb", or None. short: also #rgb, which on the way to six digits is not meant."""
    text = text.strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", text)
    if m:
        return "#" + m.group(1).lower()
    m = re.fullmatch(r"#?([0-9a-fA-F]{3})", text)
    if m and short:
        return "#" + "".join(c * 2 for c in m.group(1).lower())
    m = re.fullmatch(r"rgba?\(?\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*(?:[,/ ][^)]*)?\)", text)
    if m and all(int(v) < 256 for v in m.groups()):
        return "#%02x%02x%02x" % tuple(int(v) for v in m.groups())
    return None


# ----------------------------------------------------- the colours used last
def _store():
    return os.path.join(GLib.get_user_data_dir(), "macmint-colors.json")


def recent():
    try:
        with open(_store()) as f:
            found = [parse(c) for c in json.load(f) if isinstance(c, str)]
    except (OSError, ValueError, TypeError):
        return []
    return [c for c in found if c][:KEEP]


def remember(code):
    code = parse(code)
    old = recent()
    if not code or old[:1] == [code]:
        return
    path = _store()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w") as f:
            json.dump(([code] + [c for c in old if c != code])[:KEEP], f)
        os.replace(path + ".new", path)
    except OSError:
        return
    for panel in list(_panels):
        panel.show_recent()


# ----------------------------------------------------------------- drawing
def _round_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    for cx, cy, a in ((x + w - r, y + r, -0.5), (x + w - r, y + h - r, 0), (x + r, y + h - r, 0.5), (x + r, y + r, 1)):
        cr.arc(cx, cy, r, a * math.pi, (a + 0.5) * math.pi)
    cr.close_path()


def draw_dropper(cr, cx, cy, r):
    """An eyedropper around (cx, cy), in the colour that is set."""
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(math.pi / 4)
    cr.set_line_width(1.6)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    _round_rect(cr, -r * 0.34, -r * 1.25, r * 0.68, r * 0.95, r * 0.34)     # the bulb
    cr.fill()
    cr.move_to(-r * 0.62, -r * 0.3)                                         # its collar
    cr.line_to(r * 0.62, -r * 0.3)
    cr.stroke()
    cr.move_to(-r * 0.3, -r * 0.3)                                          # the glass
    cr.line_to(-r * 0.3, r * 0.75)
    cr.line_to(0, r * 1.2)
    cr.line_to(r * 0.3, r * 0.75)
    cr.line_to(r * 0.3, -r * 0.3)
    cr.stroke()
    cr.restore()


def _style():
    if _styled:
        return
    _styled.append(True)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    .cp-btn, .cp-btn:hover, .cp-btn:active, .cp-btn:focus { padding: 0; margin: 0; min-width: 0; min-height: 0; border: none;
        background: none; box-shadow: none; outline: none; }
    entry.cp-entry { background: #101013; color: #ffffff; caret-color: #ffffff; border: 1px solid #55555c; border-radius: 8px;
        padding: 0 8px; min-height: 28px; box-shadow: none; font-family: monospace; }
    entry.cp-entry selection { background: #0a84ff; color: #ffffff; }
    entry.cp-entry:focus { border-color: #0a84ff; }
    .cp-light entry.cp-entry { background: #ffffff; color: #1c1c1e; caret-color: #1c1c1e; border-color: #b9b9c0; }
    entry.cp-entry.wrong { border-color: #ff453a; }
    .cp-label { color: rgba(255,255,255,0.72); font-size: 9pt; font-weight: 600; }
    .cp-light .cp-label { color: rgba(0,0,0,0.62); }
    popover.cp-pop, popover.cp-pop.background { background: #1c1c21; border: 1px solid #48484f; border-radius: 14px;
        padding: 8px 4px; }
    popover.cp-pop.cp-light, popover.cp-pop.cp-light.background { background: #f7f7f9; border-color: #c4c4cb; }
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 40)


def shy(entry):
    """A box that takes the keyboard only when it is clicked, never because it happens to be the first in the window."""
    entry.set_can_focus(False)

    def press(*_):
        entry.set_can_focus(True)
        return False

    def left(*_):
        GLib.idle_add(lambda: (entry.is_focus() or entry.set_can_focus(False), False)[1])
        return False
    entry.connect("button-press-event", press)
    entry.connect("focus-out-event", left)


class _Button(Gtk.Button):
    """A small button that is drawn: an icon, or a round spot of colour."""

    def __init__(self, tip, paint, on_click, size=30):
        super().__init__()
        self.get_style_context().add_class("cp-btn")
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_can_focus(False)
        self.set_valign(Gtk.Align.CENTER)
        self.set_size_request(size, size)
        self.set_tooltip_text(tip)
        self.get_accessible().set_name(tip)
        self.paint = paint
        self.connect("draw", self._draw)
        self.connect("clicked", lambda *_: on_click())

    def _draw(self, _w, cr):
        self.paint(cr, self.get_allocated_width(), self.get_allocated_height(),
                   bool(self.get_state_flags() & Gtk.StateFlags.PRELIGHT))
        return True


class _Field(Gtk.DrawingArea):
    """Saturation and brightness in a square, the hue in a bar below."""
    PAD, HIGH = 8, 104

    def __init__(self, on_change, on_begin, on_end):
        super().__init__()
        self.h, self.s, self.v = 0.0, 1.0, 1.0
        self.on_change, self.on_begin, self.on_end = on_change, on_begin, on_end
        self.mode = None
        self.set_size_request(224, self.HIGH + 28)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        self.connect("motion-notify-event", self._move)

    def code(self):
        return to_hex(*colorsys.hsv_to_rgb(self.h, self.s, self.v))

    def show_code(self, code):
        if code != self.code():             # the same colour: keep the hue, which black and grey do not have
            h, s, v = colorsys.rgb_to_hsv(*rgb(code))
            self.h, self.s, self.v = (h if s and v else self.h), s, v
        self.queue_draw()

    def _press(self, _w, ev):
        if ev.button != 1 or ev.type != Gdk.EventType.BUTTON_PRESS:
            return True
        self.mode = "sv" if ev.y < self.HIGH + 5 else "h"
        self.on_begin()
        return self._move(None, ev)

    def _release(self, *_):
        if self.mode:
            self.mode = None
            self.on_end()
        return True

    def _move(self, _w, ev):
        if not self.mode:
            return True
        x = min(max((ev.x - self.PAD) / (self.get_allocated_width() - 2 * self.PAD), 0), 1)
        if self.mode == "sv":
            self.s, self.v = x, 1 - min(max(ev.y / self.HIGH, 0), 1)
        else:
            self.h = min(x, 0.9999)         # the far end is red again, but stays where it is
        self.on_change(self.code())
        self.queue_draw()
        return True

    def _draw(self, _w, cr):
        x0, wide, high = self.PAD, self.get_allocated_width() - 2 * self.PAD, self.HIGH
        pure = colorsys.hsv_to_rgb(self.h, 1, 1)
        cr.save()
        _round_rect(cr, x0, 0, wide, high, 9)
        cr.clip()
        across = cairo.LinearGradient(x0, 0, x0 + wide, 0)
        across.add_color_stop_rgb(0, 1, 1, 1)
        across.add_color_stop_rgb(1, *pure)
        cr.set_source(across)
        cr.paint()
        down = cairo.LinearGradient(0, 0, 0, high)
        down.add_color_stop_rgba(0, 0, 0, 0, 0)
        down.add_color_stop_rgba(1, 0, 0, 0, 1)
        cr.set_source(down)
        cr.paint()
        cr.restore()
        px, py = x0 + self.s * wide, (1 - self.v) * high
        px, py = min(max(px, x0 + 3), x0 + wide - 3), min(max(py, 7), high - 3)
        cr.arc(px, py, 6, 0, 2 * math.pi)
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(2)
        cr.stroke()
        cr.arc(px, py, 7.5, 0, 2 * math.pi)
        cr.set_source_rgba(0, 0, 0, 0.45)
        cr.set_line_width(1)
        cr.stroke()
        by = high + 16
        _round_rect(cr, x0, by - 5, wide, 10, 5)
        bar = cairo.LinearGradient(x0, 0, x0 + wide, 0)
        for i in range(7):
            bar.add_color_stop_rgb(i / 6, *colorsys.hsv_to_rgb(i / 6, 1, 1))
        cr.set_source(bar)
        cr.fill()
        hx = x0 + self.h * wide
        cr.arc(hx, by, 8, 0, 2 * math.pi)
        cr.set_source_rgb(1, 1, 1)
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.3)
        cr.stroke()
        cr.arc(hx, by, 5.5, 0, 2 * math.pi)
        cr.set_source_rgb(*pure)
        cr.fill()
        return True


class ColorPanel(Gtk.Box):
    """on_change(code): the colour while it changes. on_begin(): before the first change of a stroke or a word typed.
    on_done(): the keyboard is free again. dropper(done): opens an eyedropper of the program's own; done(code). timid: the
    box for the code takes the keyboard only when it is clicked."""

    def __init__(self, on_change, on_begin=None, on_done=None, dropper=None, dark=True, timid=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        _style()
        if not dark:
            self.get_style_context().add_class("cp-light")
        self.on_change, self.on_begin, self.on_done = on_change, on_begin, on_done
        self.dropper = dropper or (lambda done: Dropper(done))
        self.ink = (1, 1, 1) if dark else (0.11, 0.11, 0.12)
        self.now, self.typed, self.begun, self.quiet, self.copied = "#ff0000", False, False, False, 0
        self.field = _Field(self._from_field, self._begin, lambda: remember(self.now))
        self.pack_start(self.field, False, False, 0)
        row = Gtk.Box(spacing=6)
        row.set_margin_start(8)
        row.set_margin_end(8)
        row.pack_start(_Button(_tr("Pick a color from the screen"), self._paint_dropper, self.pick), False, False, 0)
        chip = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
        chip.set_size_request(28, 28)
        chip.connect("draw", self._paint_chip)
        row.pack_start(chip, False, False, 0)
        self.chip = chip
        self.entry = Gtk.Entry()
        self.entry.get_style_context().add_class("cp-entry")
        self.entry.set_width_chars(8)
        self.entry.set_max_length(32)
        self.entry.set_tooltip_text(_tr("Color code, such as #0a84ff"))
        self.entry.get_accessible().set_name(_tr("Color code, such as #0a84ff"))
        self.entry.connect("changed", self._typing)
        self.entry.connect("activate", self._typed)
        self.entry.connect("focus-out-event", self._left)
        self.entry.connect("key-press-event", self._key)
        if timid:
            shy(self.entry)
        row.pack_start(self.entry, True, True, 0)
        self.copy_btn = _Button(_tr("Copy the color code"), self._paint_copy, self._copy)
        row.pack_start(self.copy_btn, False, False, 0)
        self.pack_start(row, False, False, 0)
        self.last = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        label = Gtk.Label(label=_tr("Recent"), xalign=0)
        label.get_style_context().add_class("cp-label")
        label.set_margin_start(8)
        self.last.pack_start(label, False, False, 0)
        self.dots = Gtk.Box(spacing=2)
        self.dots.set_margin_start(5)
        self.last.pack_start(self.dots, False, False, 0)
        self.pack_start(self.last, False, False, 0)
        self.show_all()
        self.last.set_no_show_all(True)
        _panels.add(self)
        self.show_recent()
        self.set_hex(self.now)

    # what the panel shows; on_change is not called for it
    def set_hex(self, code):
        self.now = parse(code) or self.now
        self.field.show_code(self.now)
        self._write()
        self.chip.queue_draw()

    def _write(self):
        if self.entry.has_focus() and self.typed:
            return                          # do not write over what is being typed
        self.quiet = True
        self.entry.set_text(self.now)
        self.quiet = False
        self.entry.get_style_context().remove_class("wrong")

    def _begin(self):
        if self.on_begin:
            self.on_begin()

    def _done(self):
        if self.on_done:
            self.on_done()

    def _use(self, code):
        """A colour that was chosen in one go."""
        self._begin()
        self.typed = False
        self.set_hex(code)
        self.on_change(self.now)
        remember(self.now)

    def _from_field(self, code):
        self.now = code
        self.typed = False
        self._write()
        self.chip.queue_draw()
        self.on_change(code)

    # --- the box for the code
    def _typing(self, *_):
        if self.quiet:
            return
        self.entry.get_style_context().remove_class("wrong")
        code = parse(self.entry.get_text(), short=False)
        if code and code != self.now:
            if not self.begun:              # one step to undo, however often it changes while typing
                self._begin()
            self.typed = self.begun = True
            self.now = code
            self.field.show_code(code)
            self.chip.queue_draw()
            self.on_change(code)
        else:
            self.typed = self.typed or code is None

    def _typed(self, *_):
        code = parse(self.entry.get_text())
        if code is None:
            self.entry.get_style_context().add_class("wrong")
            return
        if code != self.now:
            self._use(code)
        self._left()
        self._done()

    def _left(self, *_):
        if self.typed and parse(self.entry.get_text()) == self.now:
            remember(self.now)
        self.typed = self.begun = False
        self._write()
        return False

    def _key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self._left()
            self._done()
            return self.on_done is not None         # nobody waits for it: it may close what the panel is in
        return False

    # --- buttons
    def pick(self):
        def done(code):
            if code:
                self._use(code)
            self._done()
        self.dropper(done)

    def _copy(self):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clip.set_text(self.now, -1)
        clip.store()
        if self.copied:
            GLib.source_remove(self.copied)
        button = self.copy_btn

        def back():
            self.copied = 0
            button.queue_draw()
            return False
        self.copied = GLib.timeout_add(1100, back)
        button.queue_draw()

    def show_recent(self):
        for child in self.dots.get_children():
            child.destroy()
        colours = recent()
        for code in colours:
            self.dots.pack_start(_Button(code, lambda cr, w, h, hover, c=code: self._paint_dot(cr, w, h, hover, c),
                                         lambda c=code: self._use(c), 24), False, False, 0)
        self.dots.show_all()
        self.last.set_visible(bool(colours))

    def _back(self, cr, w, h, hover):
        _round_rect(cr, 0, 0, w, h, 8)
        cr.set_source_rgba(*self.ink, 0.24 if hover else 0.13)
        cr.fill()
        cr.set_source_rgb(*self.ink)

    def _paint_dropper(self, cr, w, h, hover):
        self._back(cr, w, h, hover)
        draw_dropper(cr, w / 2, h / 2, 7.4)

    def _paint_copy(self, cr, w, h, hover):
        self._back(cr, w, h, hover)
        cr.set_line_width(1.6)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if self.copied:                     # a tick: it is in the clipboard
            cr.move_to(w * 0.3, h * 0.52)
            cr.line_to(w * 0.44, h * 0.66)
            cr.line_to(w * 0.71, h * 0.36)
            cr.stroke()
            return
        _round_rect(cr, w * 0.42, h * 0.24, w * 0.32, h * 0.38, 2)
        cr.stroke()
        cr.move_to(w * 0.42, h * 0.38)
        cr.line_to(w * 0.28, h * 0.38)
        cr.line_to(w * 0.28, h * 0.76)
        cr.line_to(w * 0.6, h * 0.76)
        cr.line_to(w * 0.6, h * 0.62)
        cr.stroke()

    def _paint_chip(self, _w, cr):
        _round_rect(cr, 0.5, 0.5, 27, 27, 8)
        cr.set_source_rgb(*rgb(self.now))
        cr.fill_preserve()
        cr.set_source_rgba(*self.ink, 0.35)
        cr.set_line_width(1)
        cr.stroke()
        return True

    def _paint_dot(self, cr, w, h, hover, code):
        cr.arc(w / 2, h / 2, 8.5, 0, 2 * math.pi)
        cr.set_source_rgb(*rgb(code))
        cr.fill_preserve()
        cr.set_source_rgba(*self.ink, 0.35)
        cr.set_line_width(1)
        cr.stroke()
        if hover:
            cr.arc(w / 2, h / 2, 11, 0, 2 * math.pi)
            cr.set_source_rgba(*self.ink, 0.45)
            cr.set_line_width(1.5)
            cr.stroke()


class ColorButton(Gtk.Button):
    """In place of Gtk.ColorButton, with the same get_rgba(), set_rgba() and "color-set": the colour, and under it the
    panel. "color-set" comes when the colour has come to rest, not for every step of a drag."""
    __gsignals__ = {"color-set": (GObject.SignalFlags.RUN_FIRST, None, ())}
    REST = 200                      # ms

    def __init__(self, rgba=None, use_alpha=False, **props):
        super().__init__(**props)
        _style()
        self.get_style_context().add_class("cp-btn")
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_valign(Gtk.Align.CENTER)
        self.set_size_request(46, 26)
        self.code, self.wait, self.pop, self.panel = "#000000", 0, None, None
        if rgba is not None:
            self.set_rgba(rgba)
        self.connect("draw", self._draw)
        self.connect("clicked", lambda *_: self._open())
        self.connect("destroy", lambda *_: self._stop())

    def get_rgba(self):
        c = Gdk.RGBA()
        c.red, c.green, c.blue, c.alpha = (*rgb(self.code), 1.0)
        return c

    def set_rgba(self, c):
        self.code = to_hex(*(min(max(v, 0), 1) for v in (c.red, c.green, c.blue)))
        if self.panel is not None and not self.wait:
            self.panel.set_hex(self.code)
        self.queue_draw()

    def set_use_alpha(self, _on):
        pass

    def _stop(self):
        if self.wait:
            GLib.source_remove(self.wait)
            self.wait = 0
            return True
        return False

    def _changed(self, code):
        self.code = code
        self.queue_draw()
        self._stop()
        self.wait = GLib.timeout_add(self.REST, self._tell)

    def _tell(self):
        self.wait = 0
        self.emit("color-set")
        return False

    def _open(self):
        c = self.get_toplevel().get_style_context().get_color(Gtk.StateFlags.NORMAL)
        dark = 0.299 * c.red + 0.587 * c.green + 0.114 * c.blue > 0.5       # light letters: a dark window
        pop = self.pop = Gtk.Popover(relative_to=self, position=Gtk.PositionType.BOTTOM)
        pop.get_style_context().add_class("cp-pop")
        if not dark:
            pop.get_style_context().add_class("cp-light")
        panel = self.panel = ColorPanel(self._changed, dark=dark)
        panel.set_hex(self.code)
        panel.entry.connect("activate", lambda e: parse(e.get_text()) and pop.popdown())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = Gtk.Grid(column_spacing=1, row_spacing=1, halign=Gtk.Align.CENTER)
        for i, code in enumerate(COLORS):
            grid.attach(_Button(code, lambda cr, w, h, hover, c=code: panel._paint_dot(cr, w, h, hover, c),
                                lambda c=code: self._preset(c), 24), i % 9, i // 9, 1, 1)
        box.pack_start(grid, False, False, 0)
        box.pack_start(panel, False, False, 0)
        box.show_all()
        pop.add(box)
        pop.connect("closed", self._closed)
        pop.popup()
        panel.entry.grab_focus()
        panel.entry.select_region(0, -1)

    def _preset(self, code):
        self.panel.typed = False
        self.panel.set_hex(code)
        self._changed(code)

    def _closed(self, pop):
        if self._stop():
            self.emit("color-set")
        if self.pop is pop:
            self.pop = self.panel = None
        GLib.timeout_add(400, lambda: (pop.destroy(), False)[1])            # once it has faded

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        flags = self.get_state_flags()
        ink = self.get_toplevel().get_style_context().get_color(Gtk.StateFlags.NORMAL)
        alpha = 0.35 if flags & Gtk.StateFlags.INSENSITIVE else 1
        _round_rect(cr, 1.5, 1.5, w - 3, h - 3, 7)
        cr.set_source_rgba(*rgb(self.code), alpha)
        cr.fill_preserve()
        strong = 0.8 if flags & (Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.FOCUSED) else 0.35
        cr.set_source_rgba(ink.red, ink.green, ink.blue, strong * alpha)
        cr.set_line_width(1.5 if strong > 0.5 else 1)
        cr.stroke()
        return True


# -------------------------------------------------------------- eyedropper
def _screen():
    """The screen as it is now: (pixbuf, pixels per unit)."""
    screen = Gdk.Screen.get_default()
    root = screen.get_root_window()
    return Gdk.pixbuf_get_from_window(root, 0, 0, screen.get_width(), screen.get_height()), root.get_scale_factor()


class Dropper(Gtk.Window):
    """The screen stands still under a magnifying glass: a click takes the colour in its middle, Esc or the right button
    leaves. done(code), or done(None). shot: (pixbuf or surface, pixels per unit) to pick from in place of the screen."""
    CELL, ROW = 12, 11                  # the glass shows ROW x ROW pixels, each CELL large

    def __init__(self, done, shot=None):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.done, self.over = done, False
        source, self.sc = shot or _screen()
        if source is None:
            self.over = True
            GLib.idle_add(lambda: (done(None), False)[1])
            return
        self.pw, self.ph = source.get_width(), source.get_height()
        self.img = cairo.ImageSurface(cairo.FORMAT_RGB24, self.pw, self.ph)
        cr = cairo.Context(self.img)
        if isinstance(source, cairo.Surface):
            cr.set_source_surface(source, 0, 0)
        else:
            Gdk.cairo_set_source_pixbuf(cr, source, 0, 0)
        cr.paint()
        self.img.flush()
        self.data, self.stride = self.img.get_data(), self.img.get_stride()
        self.wide, self.high = self.pw / self.sc, self.ph / self.sc
        # Cinnamon keeps the mouse for its desklets, also under a window without a type; it lets go for a menu's
        self.set_type_hint(Gdk.WindowTypeHint.COMBO)
        self.set_keep_above(True)
        self.set_app_paintable(True)
        self.set_default_size(int(self.wide), int(self.high))
        self.set_title("Eyedropper")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        _s, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        self.x, self.y = 0, 0           # in pixels of the picture
        self._go(x * self.sc, y * self.sc)
        self.held, self.tries, self.seat = False, 0, None
        self.connect("draw", self._draw)
        self.connect("motion-notify-event", self._move)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        self.connect("key-press-event", self._key)
        self.connect("map-event", lambda *_: GLib.idle_add(self._take) and False)
        self.move(0, 0)
        self.show_all()

    def _take(self):
        """The mouse and the keyboard are the eyedropper's until it is done."""
        win = self.get_window()
        if self.over or win is None:
            return False
        self.grab_add()                 # a menu of the program that is open does not get the clicks
        blank = Gdk.Cursor.new_for_display(Gdk.Display.get_default(), Gdk.CursorType.BLANK_CURSOR)
        seat = Gdk.Display.get_default().get_default_seat()
        if seat.grab(win, Gdk.SeatCapabilities.ALL, True, blank, None, None, None) != Gdk.GrabStatus.SUCCESS:
            self.tries += 1
            if self.tries < 20:
                GLib.timeout_add(100, self._take)
            else:
                self._end(None)
            return False
        self.seat = seat
        win.set_cursor(blank)
        return False

    def _end(self, code):
        if self.over:
            return
        self.over = True
        if self.seat is not None:
            self.seat.ungrab()
        self.grab_remove()
        done, self.done = self.done, None
        self.data = None
        self.destroy()
        self.img = None
        GLib.idle_add(lambda: (done(code), False)[1])

    def code(self):
        o = self.y * self.stride + self.x * 4
        b, g, r = self.data[o], self.data[o + 1], self.data[o + 2]
        return "#%02x%02x%02x" % (r, g, b)

    # --- moving
    def _box(self):
        """What the glass and its label may cover."""
        x, y = self.x / self.sc, self.y / self.sc
        return int(x - 270), int(y - 160), 540, 320      # beside an edge the label moves to one side

    def _go(self, x, y):
        old = self._box()
        self.x, self.y = int(min(max(x, 0), self.pw - 1)), int(min(max(y, 0), self.ph - 1))
        for box in (old, self._box()):
            self.queue_draw_area(*box)

    def _move(self, _w, ev):
        self._go(ev.x * self.sc, ev.y * self.sc)
        return True

    def _press(self, _w, ev):
        if ev.type == Gdk.EventType.BUTTON_PRESS and ev.button in (1, 3):
            self.held = True
            self._move(None, ev)
        return True

    def _release(self, _w, ev):         # on letting go: what is below must not get half a click
        if self.held:
            self._end(self.code() if ev.button == 1 else None)
        return True

    def _key(self, _w, ev):
        step = 10 if ev.state & Gdk.ModifierType.SHIFT_MASK else 1
        way = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}.get(ev.keyval)
        if way:
            self._go(self.x + way[0] * step, self.y + way[1] * step)
        elif ev.keyval == Gdk.KEY_Escape:
            self._end(None)
        elif ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self._end(self.code())
        return True

    # --- drawing
    def _draw(self, _w, cr):
        if self.over:
            return True
        cr.save()
        cr.scale(1 / self.sc, 1 / self.sc)
        cr.set_source_surface(self.img, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.restore()
        cell, half = self.CELL, self.ROW // 2
        cx, cy = (self.x + 0.5) / self.sc, (self.y + 0.5) / self.sc
        rad = cell * self.ROW / 2
        code = self.code()
        cr.arc(cx, cy, rad + 7, 0, 2 * math.pi)
        cr.set_source_rgba(0, 0, 0, 0.35)
        cr.fill()
        cr.save()
        cr.arc(cx, cy, rad, 0, 2 * math.pi)
        cr.clip()
        cr.set_source_rgb(0.12, 0.12, 0.14)             # past the edge of the screen
        cr.paint()
        left, top = cx - cell / 2 - half * cell, cy - cell / 2 - half * cell
        cr.save()
        cr.translate(left, top)
        cr.scale(cell, cell)
        cr.set_source_surface(self.img, half - self.x, half - self.y)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.restore()
        cr.set_line_width(0.5)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.35)
        for i in range(1, self.ROW):
            cr.move_to(left + i * cell, top)
            cr.line_to(left + i * cell, top + self.ROW * cell)
            cr.move_to(left, top + i * cell)
            cr.line_to(left + self.ROW * cell, top + i * cell)
        cr.stroke()
        cr.restore()
        for grow, col in ((1.5, (0, 0, 0)), (0, (1, 1, 1))):        # the one that is taken
            cr.rectangle(cx - cell / 2 - grow, cy - cell / 2 - grow, cell + 2 * grow, cell + 2 * grow)
            cr.set_source_rgb(*col)
            cr.set_line_width(1.5)
            cr.stroke()
        cr.arc(cx, cy, rad + 2.5, 0, 2 * math.pi)
        cr.set_source_rgb(*rgb(code))
        cr.set_line_width(5)
        cr.stroke()
        for r in (rad, rad + 5.5):
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.set_line_width(1.2)
            cr.stroke()
        self._label(cr, cx, cy, rad, code)
        return True

    def _label(self, cr, cx, cy, rad, code):
        big, small = PangoCairo.create_layout(cr), PangoCairo.create_layout(cr)
        big.set_font_description(Pango.FontDescription("Monospace Bold 12"))
        big.set_text(code, -1)
        small.set_font_description(Pango.FontDescription("Sans 8"))
        small.set_text(_tr("Click to pick  ·  Esc to cancel"), -1)
        (bw, bh), (sw, sh) = big.get_pixel_size(), small.get_pixel_size()
        w, h = max(bw + 24, sw) + 20, bh + sh + 12
        g = Gdk.Display.get_default().get_monitor_at_point(int(cx), int(cy)).get_geometry()
        y = cy + rad + 14
        if y + h > g.y + g.height - 4:
            y = cy - rad - 14 - h
        x = min(max(cx - w / 2, g.x + 4), g.x + g.width - w - 4)
        _round_rect(cr, x, y, w, h, 10)
        cr.set_source_rgba(0.08, 0.08, 0.1, 0.92)
        cr.fill()
        bx = x + (w - bw - 24) / 2
        _round_rect(cr, bx, y + 5 + (bh - 16) / 2, 16, 16, 5)
        cr.set_source_rgb(*rgb(code))
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.5)
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(bx + 24, y + 5)
        PangoCairo.show_layout(cr, big)
        cr.set_source_rgba(1, 1, 1, 0.7)
        cr.move_to(x + (w - sw) / 2, y + 6 + bh)
        PangoCairo.show_layout(cr, small)


def main(args):
    global tr
    if args:
        hint = args[0]
        tr = lambda _text: hint                                 # noqa: E731
    found = []
    Dropper(lambda code: (found.append(code), Gtk.main_quit()))
    Gtk.main()
    if found[0]:
        print(found[0])
    return 0 if found[0] else 3                                 # 3: left without a colour; 1 would be a fault


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
