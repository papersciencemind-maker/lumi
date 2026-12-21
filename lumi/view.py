"""The picture itself. The graphics card does the scaling: the widget only says where the texture goes."""
import math

from gi.repository import Gdk, GLib, GObject, Graphene, Gsk, Gtk

from .loader import texture_from
from .model import MAX_ZOOM, MIN_ZOOM, clamp_offset, fit_zoom, move_crop, zoom_at

CROP_ROOM = 28          # space left around the picture so the crop handles can be reached


def rgba(r, g, b, a):
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


class Shown:
    """A preview: a small texture standing for a picture of width x height."""

    def __init__(self, path, texture, width, height):
        self.path, self.texture, self.width, self.height, self.animation = path, texture, width, height, None


class ImageView(Gtk.Widget):
    __gsignals__ = {"zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "crop-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "moved": (GObject.SignalFlags.RUN_FIRST, None, ())}     # another part is on screen now

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, focusable=True)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.picture = self.texture = None
        self.detail = None             # (texture, x0, y0, x1, y1): a sharp part laid over a small preview
        self.anchor_from = (1.0, 0.0, 0.0)     # zoom and offset when the current zooming began
        self._no_drag = False
        self.twin = None               # a view that shows the original beside this one
        self.lead = None               # set on that twin: it follows the zoom and position of this one
        self.turns = 0                 # quarter turns, view only
        self.fit = True
        self.crop = self.crop_lock = None      # crop frame in fractions, and locked width/height of those
        self._handle = None
        self.zoom = self.target = 1.0  # screen pixels per picture pixel
        self.ox = self.oy = 0.0        # picture middle minus view middle, in widget units
        self.pointer = (0.0, 0.0)
        self.anchor = (0.0, 0.0)
        self._tick = 0
        self._last = None
        self._anim = self._anim_iter = None

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._motion)
        self.add_controller(motion)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", self._drag_end)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("pressed", self._pressed)
        self.add_controller(click)
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_: setattr(self, "_pinch0", self.zoom))
        pinch.connect("scale-changed", self._pinch)
        self.add_controller(pinch)

    def _redraw(self):
        self.queue_draw()
        if self.twin:
            self.twin.queue_draw()

    def _follow(self):
        lead = self.lead
        self.turns = lead.turns
        same = lead.picture and (lead.picture.width, lead.picture.height) == (self.picture.width, self.picture.height)
        self.zoom = lead.zoom if same else self._fit_zoom()
        self.ox, self.oy = (lead.ox, lead.oy) if same else (0.0, 0.0)

    # ---- what is shown
    def show_picture(self, picture):
        self._stop_animation()
        self.picture = picture
        self.texture = picture.texture if picture else None
        self.detail = None
        self.turns = 0
        self.ox = self.oy = 0.0
        self.fit = True
        self._stop_zoom()
        if picture:
            self.zoom = self.target = self._fit_zoom()
            if picture.animation:
                self._anim_iter = picture.animation.get_iter(None)
                self._next_frame()
        self._redraw()
        self.emit("zoom-changed")

    def set_preview(self, path, texture, width, height, detail=None):
        """Swap what is drawn, keeping zoom and position when the size is the same."""
        same = self.picture and (self.picture.width, self.picture.height) == (width, height)
        self._stop_animation()
        self.picture = Shown(path, texture, width, height)
        self.texture = texture
        self.detail = detail
        if not same:
            self._stop_zoom()
            self.ox = self.oy = 0.0
            self.fit = True
            self.zoom = self.target = self._fit_zoom()
            self.emit("zoom-changed")
        self._redraw()

    def set_crop(self, rect, lock=None):
        entering = self.crop is None
        self.detail = None
        self.crop, self.crop_lock = (list(rect), lock) if rect else (None, None)
        if self.picture and (entering if rect else not entering):
            self._stop_zoom()
            self.ox = self.oy = 0.0
            self.fit = True
            self.zoom = self.target = self._fit_zoom()
            self.emit("zoom-changed")
        self._redraw()

    def _next_frame(self):
        delay = self._anim_iter.get_delay_time()
        if delay < 0:
            return

        def step():
            self._anim_iter.advance(None)
            self.texture = texture_from(self._anim_iter.get_pixbuf().copy())
            self._redraw()
            self._next_frame()
            return False
        self._anim = GLib.timeout_add(max(20, delay), step)

    def _stop_animation(self):
        if self._anim:
            GLib.source_remove(self._anim)
        self._anim = self._anim_iter = None

    # ---- geometry
    def _unit(self):
        return 1.0 / max(1, self.get_scale_factor())   # widget units per screen pixel

    def _size(self):
        w, h = self.picture.width, self.picture.height
        return (h, w) if self.turns % 2 else (w, h)

    def _fit_zoom(self):
        w, h = self._size()
        u = self._unit()
        room = 2 * CROP_ROOM if self.crop else 0
        return fit_zoom(w, h, (self.get_width() - room) / u, (self.get_height() - room) / u)

    def _clamp(self):
        w, h = self._size()
        s = self.zoom * self._unit()
        self.ox = clamp_offset(self.ox, w * s, self.get_width())
        self.oy = clamp_offset(self.oy, h * s, self.get_height())

    def can_pan(self):
        if not self.picture:
            return False
        w, h = self._size()
        s = self.zoom * self._unit()
        return w * s > self.get_width() + 0.5 or h * s > self.get_height() + 0.5

    def do_size_allocate(self, width, height, baseline):
        child = self.get_first_child()
        while child:                                   # the right-click menu hangs on this widget
            if isinstance(child, Gtk.Popover):
                child.present()
            child = child.get_next_sibling()
        if self.picture:
            if self.fit:
                self.zoom = self.target = self._fit_zoom()
                GLib.idle_add(lambda: self.emit("zoom-changed"))
            GLib.idle_add(lambda: self.emit("moved"))
            self._clamp()

    # ---- zooming: the wheel sets a target, each frame moves part of the way there
    def zoom_to(self, zoom, at=None, fit=False, smooth=True):
        if not self.picture or self.crop:
            return
        self.fit = fit
        self.target = self._fit_zoom() if fit else max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        self.anchor = at or (0.0, 0.0)
        self.anchor_from = (self.zoom, self.ox, self.oy)
        if not smooth:
            self._stop_zoom()
            self._set_zoom(self.target)
        elif not self._tick:
            self._last = None
            self._tick = self.add_tick_callback(self._animate)

    def zoom_by(self, factor, at=None):
        self.zoom_to((self.target if self._tick else self.zoom) * factor, at)

    def fit_to_window(self):
        self.zoom_to(1.0, fit=True)

    def _animate(self, _w, clock):
        now = clock.get_frame_time()
        dt = 1 / 60 if self._last is None else (now - self._last) / 1e6
        self._last = now
        k = 1.0 - math.exp(-dt / 0.045)
        z = self.zoom * (self.target / self.zoom) ** k
        done = abs(math.log(self.target / z)) < 0.002
        self._set_zoom(self.target if done else z)
        if done:
            self._tick = 0
            return False
        return True

    def _stop_zoom(self):
        if self._tick:
            self.remove_tick_callback(self._tick)
        self._tick = 0

    def _set_zoom(self, zoom):
        z0, ox0, oy0 = self.anchor_from
        self.ox = zoom_at(ox0, self.anchor[0], z0, zoom)
        self.oy = zoom_at(oy0, self.anchor[1], z0, zoom)
        self.zoom = zoom
        self._clamp()
        self._redraw()
        self.emit("zoom-changed")
        self.emit("moved")

    def visible_part(self):
        """((x0, y0, x1, y1) of the picture on screen, screen pixels per picture pixel)."""
        px, py, pw, ph = self._picture_box()
        region = (max(0.0, -px / pw), max(0.0, -py / ph),
                  min(1.0, (self.get_width() - px) / pw), min(1.0, (self.get_height() - py) / ph))
        return region, self.zoom

    def rotate(self):
        if self.picture and not self.crop:
            self.turns = (self.turns + 1) % 4
            self.ox = self.oy = 0.0
            self.fit_to_window()
            self._set_zoom(self.target)

    # ---- drawing
    def do_snapshot(self, snapshot):
        if not self.texture:
            return
        if self.lead:
            self._follow()
        s = self.zoom * self._unit()
        w, h = self.picture.width * s, self.picture.height * s
        u = self._unit()
        sw, sh = self._size()
        # keep the picture's edge on a whole screen pixel, so that 100 % is sharp
        left = round((self.get_width() / 2 + self.ox - sw * s / 2) / u) * u
        top = round((self.get_height() / 2 + self.oy - sh * s / 2) / u) * u
        snapshot.save()
        snapshot.translate(Graphene.Point().init(left + sw * s / 2, top + sh * s / 2))
        snapshot.rotate(90 * self.turns)
        def how(texture_pixels_wide, part_wide):
            ratio = part_wide / texture_pixels_wide / u      # screen pixels per texture pixel
            if self.zoom >= 4:
                return Gsk.ScalingFilter.NEAREST      # show the pixels
            if ratio < 0.7:
                return Gsk.ScalingFilter.TRILINEAR    # mipmaps: no shimmer when small
            return Gsk.ScalingFilter.LINEAR
        snapshot.append_scaled_texture(self.texture, how(self.texture.get_width(), w),
                                       Graphene.Rect().init(-w / 2, -h / 2, w, h))
        if self.detail:
            texture, x0, y0, x1, y1 = self.detail
            snapshot.append_scaled_texture(texture, how(texture.get_width(), w * (x1 - x0)),
                                           Graphene.Rect().init(-w / 2 + x0 * w, -h / 2 + y0 * h,
                                                                (x1 - x0) * w, (y1 - y0) * h))
        snapshot.restore()
        if self.crop:
            self._snapshot_crop(snapshot)

    def _picture_box(self):
        s = self.zoom * self._unit()
        w, h = self._size()
        return (self.get_width() / 2 + self.ox - w * s / 2, self.get_height() / 2 + self.oy - h * s / 2, w * s, h * s)

    def _crop_box(self):
        px, py, pw, ph = self._picture_box()
        x, y, w, h = self.crop
        return px + x * pw, py + y * ph, w * pw, h * ph

    def _snapshot_crop(self, snapshot):
        px, py, pw, ph = self._picture_box()
        x, y, w, h = self._crop_box()

        def box(colour, bx, by, bw, bh):
            if bw > 0 and bh > 0:
                snapshot.append_color(colour, Graphene.Rect().init(bx, by, bw, bh))

        dim, white, faint = rgba(0, 0, 0, 0.55), rgba(1, 1, 1, 0.95), rgba(1, 1, 1, 0.35)
        box(dim, px, py, pw, y - py)
        box(dim, px, y + h, pw, py + ph - y - h)
        box(dim, px, y, x - px, h)
        box(dim, x + w, y, px + pw - x - w, h)
        for i in (1, 2):                                  # thirds
            box(faint, x + w * i / 3, y, 1, h)
            box(faint, x, y + h * i / 3, w, 1)
        for edge in ((x, y, w, 1.5), (x, y + h - 1.5, w, 1.5), (x, y, 1.5, h), (x + w - 1.5, y, 1.5, h)):
            box(white, *edge)
        n = min(18, w / 3, h / 3)
        for cx, sx in ((x - 2, 1), (x + w + 2, -1)):      # corner grips
            for cy, sy in ((y - 2, 1), (y + h + 2, -1)):
                box(white, cx if sx > 0 else cx - n, cy if sy > 0 else cy - 4, n, 4)
                box(white, cx if sx > 0 else cx - 4, cy if sy > 0 else cy - n, 4, n)

    def _hit(self, px, py):
        x, y, w, h = self._crop_box()
        near = 16
        if not (x - near <= px <= x + w + near and y - near <= py <= y + h + near):
            return None
        handle = ("l" if abs(px - x) <= near else "r" if abs(px - x - w) <= near else "") + \
                 ("t" if abs(py - y) <= near else "b" if abs(py - y - h) <= near else "")
        return handle or "move"

    # ---- pointer
    def _from_middle(self, x, y):
        return x - self.get_width() / 2, y - self.get_height() / 2

    def _motion(self, _c, x, y):
        self.pointer = (x, y)
        if self.crop and self._handle is None:
            names = {"l": "ew-resize", "r": "ew-resize", "t": "ns-resize", "b": "ns-resize", "lt": "nwse-resize",
                     "rb": "nwse-resize", "rt": "nesw-resize", "lb": "nesw-resize", "move": "move"}
            hit = self._hit(x, y)
            self.set_cursor(Gdk.Cursor.new_from_name(names[hit]) if hit else None)

    def _scroll(self, ctl, dx, dy):
        if self.crop:
            return True
        state = ctl.get_current_event_state()
        smooth = ctl.get_unit() == Gdk.ScrollUnit.SURFACE
        if smooth and not state & Gdk.ModifierType.CONTROL_MASK:   # two fingers on a touchpad move the picture
            self.ox -= dx
            self.oy -= dy
            self._clamp()
            self._redraw()
            self.emit("moved")
            return True
        step = dy / 100.0 if smooth else dy
        self.zoom_by(1.2 ** -step, self._from_middle(*self.pointer))
        return True

    def _drag_begin(self, _g, x, y):
        if self.crop:
            self._handle, self._crop0 = self._hit(x, y), list(self.crop)
            return
        self._drag0 = (self.ox, self.oy)
        if self.can_pan():
            self.set_cursor(Gdk.Cursor.new_from_name("grabbing"))

    def _drag_update(self, _g, dx, dy):
        if self.crop:
            if self._handle:
                _x, _y, pw, ph = self._picture_box()
                self.crop = move_crop(self._crop0, self._handle, dx / pw, dy / ph, self.crop_lock)
                self._redraw()
                self.emit("crop-changed")
            return
        # a hand that trembles during a double-click must not drag the picture back to where it was
        if self.picture and not self._no_drag and not self._tick and abs(dx) + abs(dy) > 3:
            self.ox, self.oy = self._drag0[0] + dx, self._drag0[1] + dy
            self._clamp()
            self._redraw()
            self.emit("moved")

    def _drag_end(self, *_):
        self._handle = None
        self._no_drag = False
        self.set_cursor(None)

    def _pressed(self, _g, n, x, y):
        self.grab_focus()
        if n >= 2:
            self._no_drag = True
        if n == 2 and self.picture and not self.crop:
            if self.fit:
                self.zoom_to(1.0 if self.zoom < 0.999 else 2.0, self._from_middle(x, y))
            else:
                self.fit_to_window()

    def _pinch(self, gesture, scale):
        if self.crop:
            return
        ok, x, y = gesture.get_bounding_box_center()
        self.zoom_to(self._pinch0 * scale, self._from_middle(x, y) if ok else None, smooth=False)
