"""The picture itself. The graphics card does the scaling: the widget only says where the texture goes."""
import math

import cairo
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageFilter

from gi.repository import Gdk, GLib, GObject, Graphene, Gsk, Gtk

from . import markup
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


BLUR_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lumi-blur")


class ImageView(Gtk.Widget):
    __gsignals__ = {"zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "crop-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "moved": (GObject.SignalFlags.RUN_FIRST, None, ()),     # another part is on screen now
                    "drawn": (GObject.SignalFlags.RUN_FIRST, None, ()),     # the user changed the layers
                    "picked": (GObject.SignalFlags.RUN_FIRST, None, ()),    # another layer is selected
                    "backdrop-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),   # its edges or place were dragged
                    "text-wanted": (GObject.SignalFlags.RUN_FIRST, None, (float, float, int))}

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, focusable=True)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.picture = self.texture = None
        self.detail = None             # (texture, x0, y0, x1, y1): a sharp part laid over a small preview
        self.anchor_from = (1.0, 0.0, 0.0)     # zoom and offset when the current zooming began
        self.layers, self.backdrop = (), None  # drawings on the picture and around it
        self.hide_markup = False
        self.tool = None                       # None: not marking up
        self.style = {}                        # colour, sizes... for what is drawn next
        self.picks = []                        # indices of the chosen layers, the last one is the main one
        self.marquee = None
        self._pixels = (None, None, {})        # the picture's pixels, for mosaic
        self._blurs = (None, {}, set())        # blurred parts ready to draw: texture they are from, parts, being made
        self.space = False
        self.lite = False                      # blur and mosaic drawn as plain shapes while they are being changed
        self.ctrl = False                      # Ctrl is held: layers can be grabbed, whatever the tool
        self._hover = None
        self.picker = None                     # set while an eyedropper waits for a click on the picture
        self.snap = True                       # dragged layers click onto edges, middles and equal gaps
        self.guides = []
        self._free = False
        self.editing = False                   # a text layer is being typed: show its frame
        self.typing = None                     # while typing on the picture: index, caret, tentative text
        self.im = Gtk.IMMulticontext()         # input methods (Vietnamese, accents...) type through this
        self.im.set_client_widget(self)
        self.im.connect("commit", lambda _c, text: self._insert(text))
        self.im.connect("preedit-changed", self._preedit_changed)
        self._caret_on = True
        self._mode = None                      # what the current drag does while marking up
        self._frame_texture = (None, None)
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
        middle = Gtk.GestureDrag(button=2)          # the middle button moves the picture while drawing
        middle.connect("drag-begin", lambda *_: setattr(self, "_pan0", (self.ox, self.oy)))
        middle.connect("drag-update", lambda _g, dx, dy: self._pan_to(self._pan0[0] + dx, self._pan0[1] + dy))
        self.add_controller(middle)
        click = Gtk.GestureClick()
        click.connect("pressed", self._pressed)
        self.add_controller(click)
        typing = Gtk.EventControllerKey()
        typing.set_im_context(self.im)
        typing.connect("key-pressed", self._type_key)
        self.add_controller(typing)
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
        self.layers, self.backdrop, self.picks, self._mode = (), None, [], None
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

    def _frame(self):
        return self.backdrop if self.backdrop and not self.crop and not self.hide_markup else None

    def _size(self):
        """Everything that is shown (backdrop included), in picture pixels, as it is turned."""
        w, h = markup.canvas(self.picture.width, self.picture.height, self._frame())[:2]
        return (h, w) if self.turns % 2 else (w, h)

    def _picture_size(self):
        w, h = self.picture.width, self.picture.height
        return (h, w) if self.turns % 2 else (w, h)

    def _fit_zoom(self):
        w, h = self._size()
        u = self._unit()
        room = 2 * CROP_ROOM if self.crop or (self.tool and self.backdrop) else 0
        return fit_zoom(w, h, (self.get_width() - room) / u, (self.get_height() - room) / u)

    def _clamp(self):
        w, h = self._size()
        s = self.zoom * self._unit()
        room = 2 * CROP_ROOM if self.crop else 0
        self.ox = clamp_offset(self.ox, w * s + room, self.get_width())
        self.oy = clamp_offset(self.oy, h * s + room, self.get_height())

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
        if not self.picture:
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
        sw, sh = self._picture_size()
        # keep the picture's edge on a whole screen pixel, so that 100 % is sharp
        dx, dy = self._shift()
        left = round((self.get_width() / 2 + self.ox + dx - sw * s / 2) / u) * u
        top = round((self.get_height() / 2 + self.oy + dy - sh * s / 2) / u) * u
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
        def picture():
            snapshot.append_scaled_texture(self.texture, how(self.texture.get_width(), w),
                                           Graphene.Rect().init(-w / 2, -h / 2, w, h))
            if self.detail:
                texture, x0, y0, x1, y1 = self.detail
                snapshot.append_scaled_texture(texture, how(texture.get_width(), w * (x1 - x0)),
                                               Graphene.Rect().init(-w / 2 + x0 * w, -h / 2 + y0 * h,
                                                                    (x1 - x0) * w, (y1 - y0) * h))
        frame = self._frame()
        if frame:
            self._snapshot_frame(snapshot, frame, s)
            clip = Gsk.RoundedRect()
            clip.init_from_rect(Graphene.Rect().init(-w / 2, -h / 2, w, h), frame["radius"] * max(w, h))
            snapshot.push_rounded_clip(clip)
            picture()
            snapshot.pop()
        else:
            picture()
        if frame and self.tool in ("background", "select"):
            self._snapshot_grips(snapshot, frame, s)
        if not self.crop and not self.hide_markup and (self.layers or self.picks):
            self._snapshot_layers(snapshot, picture, s, left + sw * s / 2, top + sh * s / 2)
        snapshot.restore()
        if self.crop:
            self._snapshot_crop(snapshot)

    def _snapshot_frame(self, snapshot, frame, s):
        """Backdrop and shadow, painted once into a texture and reused while nothing about them changes."""
        width, height = self.picture.width, self.picture.height
        cw, ch, x, y = markup.canvas(width, height, frame)
        key = (tuple(sorted(frame.items())), width, height)
        if self._frame_texture[0] != key:
            k = min(1.0, 1600 / max(cw, ch))
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, round(cw * k)), max(1, round(ch * k)))
            cr = cairo.Context(surf)
            cr.scale(k, k)
            cr.translate(x, y)
            markup.paint_frame(cr, width, height, frame)
            surf.flush()
            self._frame_texture = (key, Gdk.MemoryTexture.new(
                surf.get_width(), surf.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
                GLib.Bytes.new(bytes(surf.get_data())), surf.get_stride()))
        snapshot.append_texture(self._frame_texture[1],
                                Graphene.Rect().init(-width * s / 2 - x * s, -height * s / 2 - y * s, cw * s, ch * s))

    def _canvas_box(self):
        """The finished result's rectangle in widget coordinates, unturned."""
        px, py, pw, ph = self._picture_box()
        s = pw / self.picture.width
        cw, ch, x, y = markup.canvas(self.picture.width, self.picture.height, self.backdrop)
        return px - x * s, py - y * s, cw * s, ch * s

    def _snapshot_grips(self, snapshot, frame, s):
        width, height = self.picture.width, self.picture.height
        cw, ch, x, y = markup.canvas(width, height, frame)
        x0, y0 = -width * s / 2 - x * s, -height * s / 2 - y * s
        w, h = cw * s, ch * s
        blue, white = rgba(0.04, 0.52, 1.0, 1), rgba(1, 1, 1, 1)
        edge = Gsk.RoundedRect()
        edge.init_from_rect(Graphene.Rect().init(x0, y0, w, h), 0)
        snapshot.append_border(edge, [1.5] * 4, [blue] * 4)
        for gx, gy, gw, gh in ((x0 + w / 2 - 14, y0 - 3, 28, 6), (x0 + w / 2 - 14, y0 + h - 3, 28, 6),
                               (x0 - 3, y0 + h / 2 - 14, 6, 28), (x0 + w - 3, y0 + h / 2 - 14, 6, 28)):
            grip = Gsk.RoundedRect()
            grip.init_from_rect(Graphene.Rect().init(gx, gy, gw, gh), 3)
            snapshot.push_rounded_clip(grip)
            snapshot.append_color(white, Graphene.Rect().init(gx, gy, gw, gh))
            snapshot.pop()
            snapshot.append_border(grip, [1.2] * 4, [blue] * 4)

    def _snapshot_layers(self, snapshot, picture, s, middle_x, middle_y):
        width, height = self.picture.width, self.picture.height
        # only what is on screen gets a drawing surface, however far the picture is zoomed in
        a, b = -middle_x, -middle_y
        c, d = a + self.get_width(), b + self.get_height()
        for _ in range(self.turns % 4):                  # undo the view's quarter turns
            a, b, c, d = b, -c, d, -a
        area = Graphene.Rect().init(a, b, max(1, c - a), max(1, d - b))

        def paint(layers, selected=()):
            cr = snapshot.append_cairo(area)
            cr.translate(-width * s / 2, -height * s / 2)
            cr.scale(s, s)
            for layer in layers:
                markup.paint_layer(cr, layer, width, height)
            for layer in selected:
                self._paint_selection(cr, layer, s, len(selected) == 1)
            if self.ctrl and self._hover is not None and self._hover < len(self.layers) and \
                    self._hover not in self.picks and self.layers[self._hover] not in selected:
                self._paint_selection(cr, self.layers[self._hover], s, not selected)       # what a click would take
            if selected or self.ctrl:
                self._paint_guides(cr, s)

        waiting = []
        for layer in self.layers:
            if layer.get("hidden"):
                continue
            if layer["kind"] not in ("blur", "mosaic"):
                waiting.append(layer)
                continue
            if waiting:
                paint(waiting)
                waiting = []
            (x, y, bw, bh), radius = markup.blur_area(layer, width, height)
            border = markup.border_of(layer)
            if self.lite:                                # the plain shape stands in while it is being changed
                waiting.append(self._plain(layer))
                continue
            if bw * s >= 1 and bh * s >= 1:
                ready = self._effect(layer, x, y, bw, bh, radius)
                if ready:                                # the shape is baked into the texture: no clip is needed
                    snapshot.append_scaled_texture(ready, Gsk.ScalingFilter.LINEAR, Graphene.Rect().init(
                        -width * s / 2 + x * s, -height * s / 2 + y * s, bw * s, bh * s))
                else:                                    # still being made (on another thread): the plain shape stands in
                    waiting.append(self._plain(layer))
                    continue
            if border:
                waiting.append(border)
        chosen = []
        if self.tool == "select" or self.editing or self.ctrl or self._mode in ("move", "shape", "round", "rotate", "marquee"):
            chosen = [self.layers[i] for i in self.picks if i < len(self.layers)]
        if waiting or chosen or (self.ctrl and self._hover is not None):
            paint(waiting, chosen)

    @staticmethod
    def _plain(layer):
        """A blur or mosaic layer as an ordinary tinted shape."""
        return dict(layer, kind="ellipse" if layer.get("oval") else "rect", fill=True, fill_color="#4f86e6",
                    gradient=None, opacity=0.4, stroke=bool(layer.get("stroke")),
                    stroke_align=layer.get("stroke_align", "inside"))

    def _push_shape_clip(self, snapshot, layer, rect):
        """Clip to a blur or mosaic layer's shape: a (rounded) rectangle or an ellipse."""
        w, h = rect.get_width(), rect.get_height()
        if layer.get("radii") and not layer.get("oval"):
            m = min(w, h)
            sizes = [Graphene.Size().init(*(min(f * m, w / 2, h / 2),) * 2) for f in layer["radii"]]
            if max(f for f in layer["radii"]) * m <= 0.5:
                snapshot.push_clip(rect)
            else:
                rr = Gsk.RoundedRect().init(rect, *sizes)
                rr.normalize()
                snapshot.push_rounded_clip(rr)
            return
        if layer.get("oval"):
            radii = (w / 2, h / 2)
        else:
            r = min(min(w, h) * layer.get("round", 0.0) * markup.corner_k(), w / 2, h / 2)
            radii = (r, r)
        if radii[0] <= 0.5 and radii[1] <= 0.5:
            snapshot.push_clip(rect)
            return
        size = Graphene.Size().init(*radii)
        snapshot.push_rounded_clip(Gsk.RoundedRect().init(rect, size, size, size, size))

    def _pixel_array(self):
        """The picture's pixels (height, width, 3), kept for as long as the texture is the same."""
        if self._pixels[0] is not self.texture:
            data = Gdk.TextureDownloader.new(self.texture)
            data.set_format(Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED)
            raw, stride = data.download_bytes()
            a = np.frombuffer(raw.get_data(), np.uint8).reshape(self.texture.get_height(), stride // 4, 4)
            self._pixels = (self.texture, a[:, :self.texture.get_width(), :3], {})
        return self._pixels[1]

    def _effect(self, layer, x, y, bw, bh, radius):
        """The texture of a blur or mosaic layer, its shape already cut out of it, once it is made (on another
        thread, so the window never waits for it), else None."""
        if not self.texture or bw < 1 or bh < 1:
            return None
        if self._blurs[0] is not self.texture:
            self._blurs = (self.texture, {}, set())
        _t, ready, making = self._blurs
        key = (layer["kind"], layer["pts"], layer["strength"], bool(layer.get("oval")), layer.get("round", 0.0),
               layer.get("radii"), markup.SQUIRCLE)
        if key in ready:
            return ready[key]
        if key not in making and not self.lite:
            making.add(key)
            try:
                pixels = self._pixel_array()
                k = self.texture.get_width() / self.picture.width
                pad = int(radius * k * 2) + 1 if layer["kind"] == "blur" else 0
                ax0, ay0 = int(x * k), int(y * k)
                ax1, ay1 = max(ax0 + 1, int(round((x + bw) * k))), max(ay0 + 1, int(round((y + bh) * k)))
                px0, py0 = max(0, ax0 - pad), max(0, ay0 - pad)
                px1, py1 = min(pixels.shape[1], ax1 + pad), min(pixels.shape[0], ay1 + pad)
                if px1 <= px0 or py1 <= py0:
                    raise ValueError("outside the picture")
                piece = np.ascontiguousarray(pixels[py0:py1, px0:px1])          # a copy: the thread owns it
                BLUR_WORKER.submit(self._effect_job, self.texture, key, dict(layer), piece, (px0, py0, ax0, ay0, ax1, ay1),
                                   radius * k, bw, bh, k)
            except Exception:
                ready[key] = None
                making.discard(key)
        return None

    def _effect_job(self, texture, key, layer, piece, where, radius, bw, bh, k):
        """On the worker thread: only Pillow, numpy and cairo here, nothing of GTK."""
        try:
            px0, py0, ax0, ay0, ax1, ay1 = where
            w, h = ax1 - ax0, ay1 - ay0
            if layer["kind"] == "blur":
                im = Image.fromarray(piece).filter(ImageFilter.GaussianBlur(radius))
                im = im.crop((ax0 - px0, ay0 - py0, ax1 - px0, ay1 - py0))
            else:
                im = Image.fromarray(piece)
                blocks = max(2.0, radius)                      # for a mosaic the "radius" is the block size
                small = im.resize((max(1, round(w / blocks)), max(1, round(h / blocks))), Image.BOX)
                im = small.resize((w, h), Image.NEAREST)
            mask = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            cr = cairo.Context(mask)
            cr.scale(w / bw, h / bh)
            markup.blur_shape(cr, layer, 0, 0, bw, bh)
            cr.set_source_rgb(1, 1, 1)
            cr.fill()
            mask.flush()
            alpha = np.frombuffer(mask.get_data(), np.uint8).reshape(h, mask.get_stride() // 4, 4)[:, :w, 3]
            rgb = np.asarray(im, np.uint16)
            out = np.empty((h, w, 4), np.uint8)
            out[:, :, :3] = (rgb * alpha[:, :, None].astype(np.uint16) + 127) // 255      # premultiplied
            out[:, :, 3] = alpha
            done = (w, h, out.tobytes())
        except Exception:
            done = None
        GLib.idle_add(self._effect_done, texture, key, done)

    def _effect_done(self, texture, key, done):
        if self._blurs[0] is not texture:
            return False
        _t, ready, making = self._blurs
        making.discard(key)
        if done is None:
            ready[key] = None
        else:
            w, h, data = done
            if len(ready) > 8:
                ready.clear()
            ready[key] = Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED,
                                               GLib.Bytes.new(data), w * 4)
        self._redraw()
        return False

    def sample(self, px, py):
        """The colour of the picture at picture pixel (px, py) as #rrggbb, or None outside it."""
        if not self.texture or not (0 <= px < self.picture.width and 0 <= py < self.picture.height):
            return None
        pixels = self._pixel_array()
        k = self.texture.get_width() / self.picture.width
        r, g, b = (int(v) for v in pixels[min(pixels.shape[0] - 1, int(py * k)), min(pixels.shape[1] - 1, int(px * k))])
        return "#%02x%02x%02x" % (r, g, b)

    def _paint_guides(self, cr, s):
        self._caret_paint(cr, s)
        cr.set_line_width(1.2 / s)
        cr.set_source_rgb(1.0, 0.18, 0.55)
        for kind, at, a, b in self.guides:                       # snap guides
            if kind == "v":
                cr.move_to(at, a)
                cr.line_to(at, b)
            else:
                cr.move_to(a, at)
                cr.line_to(b, at)
            cr.stroke()
        if self.marquee:
            x0, y0, x1, y1 = self.marquee
            cr.set_source_rgba(0.04, 0.52, 1.0, 0.15)
            cr.rectangle(x0, y0, x1 - x0, y1 - y0)
            cr.fill_preserve()
            cr.set_source_rgb(0.04, 0.52, 1.0)
            cr.stroke()

    def _paint_selection(self, cr, layer, s, with_handles=True):
        width, height = self.picture.width, self.picture.height
        x0, y0, x1, y1 = markup.box(layer, width, height)
        cr.set_line_width(1.5 / s)
        angle = markup.angle_of(layer)
        for colour, offset in (((1, 1, 1), 0), ((0.04, 0.52, 1.0), 5 / s)):
            cr.save()
            if angle:
                cr.translate((x0 + x1) / 2, (y0 + y1) / 2)
                cr.rotate(math.radians(angle))
                cr.translate(-(x0 + x1) / 2, -(y0 + y1) / 2)
            cr.set_source_rgb(*colour)
            cr.set_dash([5 / s], offset)
            cr.rectangle(x0, y0, x1 - x0, y1 - y0)
            cr.stroke()
            cr.restore()
        cr.set_dash([])
        knob = markup.rotate_knob(layer, width, height, 1 / s) if with_handles else None
        if knob:                                      # the turn button, on a short stem above the top edge
            top = markup.turn_point((x0 + x1) / 2, y0, (x0 + x1) / 2, (y0 + y1) / 2, angle)
            cr.set_source_rgb(0.04, 0.52, 1.0)
            cr.move_to(*top)
            cr.line_to(*knob)
            cr.stroke()
            cr.arc(knob[0], knob[1], 6 / s, 0, 2 * math.pi)
            cr.set_source_rgb(0.04, 0.52, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(1, 1, 1)
            cr.stroke()
            cr.arc(knob[0], knob[1], 2.2 / s, 0, 2 * math.pi)
            cr.fill()
        for x, y in (markup.handles(layer, width, height).values() if with_handles else ()):
            cr.arc(x, y, 6 / s, 0, 2 * math.pi)
            cr.set_source_rgb(1, 1, 1)
            cr.fill_preserve()
            cr.set_source_rgb(0.04, 0.52, 1.0)
            cr.stroke()
        if with_handles:                              # round-corner buttons, one for each corner
            for x, y in markup.corner_knobs(layer, width, height, 1 / s).values():
                cr.arc(x, y, 4.5 / s, 0, 2 * math.pi)
                cr.set_source_rgb(1, 1, 1)
                cr.fill_preserve()
                cr.set_source_rgb(1.0, 0.5, 0.0)
                cr.set_line_width(1.5 / s)
                cr.stroke()

    # ---- marking up with the pointer
    def set_markup(self, layers, backdrop):
        sides = ("l", "r", "t", "b")
        resized = ((self.backdrop is None) != (backdrop is None) or
                   (backdrop and self.backdrop and [backdrop[k] for k in sides] != [self.backdrop[k] for k in sides]))
        self.layers, self.backdrop = tuple(layers), backdrop
        self.picks = [i for i in self.picks if i < len(self.layers)]
        if resized and self.picture and not self.crop and self._mode not in ("edge", "slide"):
            self._stop_zoom()
            self.ox = self.oy = 0.0
            self.fit = True
            self.zoom = self.target = self._fit_zoom()
            self.emit("zoom-changed")
            self.emit("moved")
        self._redraw()

    def set_tool(self, tool):
        self.tool = tool
        self._mode = None
        if tool != "select":
            self.selected = None
        if self.picture and not self.crop and self.backdrop and self.fit:     # room around it to grab the edges
            self._stop_zoom()
            self.ox = self.oy = 0.0
            self.fit = True
            self.zoom = self.target = self._fit_zoom()
            self.emit("zoom-changed")
        self.set_cursor(self._tool_cursor())
        self._redraw()
        self.emit("picked")

    def select(self, index):
        self.selected = index
        self._redraw()
        self.emit("picked")

    @property
    def selected(self):
        return self.picks[-1] if self.picks else None

    @selected.setter
    def selected(self, index):
        self.picks = [] if index is None else [index]

    def toggle(self, index):
        """Add a layer to the choice, or take it out again (Shift + click)."""
        if index in self.picks:
            self.picks.remove(index)
        else:
            self.picks.append(index)
        self._redraw()
        self.emit("picked")

    # ---- typing right on the picture
    def begin_typing(self, index, on_text, on_done):
        self.end_typing()
        text = self.layers[index]["text"]
        self.typing = {"index": index, "caret": len(text), "base": text, "pre": "", "on_text": on_text,
                       "on_done": on_done}
        self.editing = True
        self._caret_on = True
        self.grab_focus()
        self.im.focus_in()
        self._blink = GLib.timeout_add(530, self._blink_step, self.typing)
        self._redraw()

    def end_typing(self):
        t, self.typing = self.typing, None
        if not t:
            return
        self.im.reset()
        self.im.focus_out()
        self.editing = False
        t["on_done"]()
        self._redraw()

    def _blink_step(self, t):
        if self.typing is not t:
            return False
        self._caret_on = not self._caret_on
        self.queue_draw()
        return True

    def _show_text(self):
        t = self.typing
        c = t["caret"]
        t["on_text"](t["index"], t["base"][:c] + t["pre"] + t["base"][c:])

    def _insert(self, text):
        t = self.typing
        if not t:
            return
        c = t["caret"]
        t["pre"] = ""
        t["base"] = t["base"][:c] + text + t["base"][c:]
        t["caret"] = c + len(text)
        self._caret_on = True
        self._show_text()

    def _preedit_changed(self, im):
        t = self.typing
        if t:
            t["pre"] = im.get_preedit_string()[0]
            self._show_text()

    def _caret_to(self, index):
        self.typing["caret"] = max(0, min(len(self.typing["base"]), index))
        self._caret_on = True
        self._redraw()

    def _type_key(self, _c, keyval, _code, state):
        t = self.typing
        if not t or t["pre"]:
            return False                                    # the input method is composing: it decides
        name = Gdk.keyval_name(keyval) or ""
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        text, c = t["base"], t["caret"]
        if name in ("Return", "KP_Enter"):
            if shift:
                self._insert("\n")
            else:
                self.end_typing()
            return True
        if name == "Escape":
            self.end_typing()
            return True
        if name == "BackSpace" and c:
            t["base"] = text[:c - 1] + text[c:]
            t["caret"] = c - 1
        elif name == "Delete" and c < len(text):
            t["base"] = text[:c] + text[c + 1:]
        elif name == "Left":
            self._caret_to(c - 1)
            return True
        elif name == "Right":
            self._caret_to(c + 1)
            return True
        elif name == "Home":
            self._caret_to(text.rfind("\n", 0, c) + 1)
            return True
        elif name == "End":
            end = text.find("\n", c)
            self._caret_to(len(text) if end < 0 else end)
            return True
        elif name in ("Up", "Down"):
            layer = dict(self.layers[t["index"]])
            x, y0, y1 = markup.caret_rect(layer, self.picture.width, self.picture.height, c)
            line = y1 - y0
            self._caret_to(markup.index_at(layer, self.picture.width, self.picture.height, x,
                                           y0 - line * 0.5 if name == "Up" else y1 + line * 0.5))
            return True
        elif ctrl and name in ("v", "V"):
            self.get_clipboard().read_text_async(None, lambda cb, r: self._insert(cb.read_text_finish(r) or ""))
            return True
        elif ctrl or name in ("Tab", "F1", "F2"):
            return ctrl                                      # keep the other shortcuts from typing
        else:
            return False
        self._caret_on = True
        self._show_text()
        return True

    def _caret_paint(self, cr, s):
        t = self.typing
        if not t or not self._caret_on or t["index"] >= len(self.layers):
            return
        layer = self.layers[t["index"]]
        c = t["caret"] + len(t["pre"])
        x, y0, y1 = markup.caret_rect(layer, self.picture.width, self.picture.height, c, layer["text"])
        cr.set_source_rgb(0.04, 0.52, 1.0)
        cr.set_line_width(1.6 / s)
        cr.move_to(x, y0)
        cr.line_to(x, y1)
        cr.stroke()

    def select_all(self):
        self.picks = [i for i, l in enumerate(self.layers) if not l.get("hidden") and not l.get("locked")]
        self._redraw()
        self.emit("picked")

    def _to_picture(self, x, y):
        """Widget point -> picture pixel (drawing happens with the view unturned)."""
        px, py, pw, ph = self._picture_box()
        return (x - px) / pw * self.picture.width, (y - py) / ph * self.picture.height

    def _new_layer(self, kind, fx, fy):
        st = self.style
        form = None
        if kind == "shape":                                   # the special-shapes tool: an ellipse-like layer
            kind, form = "ellipse", st.get("form", "star")
        layer = {"kind": kind, "pts": ((fx, fy),), "color": st.get("color", markup.PALETTE[0])}
        if st.get("opacity", 1.0) < 1.0 and kind != "blur":
            layer["opacity"] = st["opacity"]
        if kind in markup.STROKES + markup.ENDS + markup.BOXES:
            layer["pts"] = ((fx, fy), (fx, fy)) if kind not in markup.STROKES else ((fx, fy),)
            layer["width"] = st.get("width", 0.006) * (4 if kind == "highlight" else 1)
            layer["fill"] = st.get("fill", False)
            if form and form != "ellipse":
                layer["form"] = form
            if kind in ("rect", "ellipse"):
                layer.update(stroke=st.get("stroke", True), fill_color=st.get("fill_color"),
                             gradient=st.get("gradient"), stroke_align=st.get("stroke_align", "inside"))
            if st.get("clip"):
                layer["clip"] = True
            if kind in ("pen", "line", "arrow", "rect", "ellipse"):
                layer.update(dash=st.get("dash", "solid"), gap=st.get("gap", 1.0), marker=st.get("marker", False))
            if kind == "rect":
                layer["round"] = st.get("round", 0.08)
            elif kind in ("blur", "mosaic"):
                layer["strength"] = st.get("strength", 0.012) if kind == "blur" else st.get("cell", 0.02)
                layer.update(width=0.004, stroke=False, round=0.0, oval=False, stroke_align="inside",
                             dash="solid", gap=1.0)
            elif kind == "text":
                layer["color"] = st.get("text_color", markup.PALETTE[0])
                layer["fill"] = st.get("box", False)
                layer.update(text="", size=st.get("text_size", 0.035), font=st.get("font", "Sans"),
                             bold=st.get("bold", True), italic=st.get("italic", False), align=st.get("align", 1),
                             shadow=st.get("shadow", True), outline=st.get("outline", False), width=0)
        elif kind == "number":
            layer["size"] = st.get("number_size", 0.05)
            layer["number"] = 1 + max([l.get("number", 0) for l in self.layers if l["kind"] == "number"], default=0)
        elif kind == "sticker":
            layer["size"] = st.get("sticker_size", 0.14)
            layer.update(st.get("sticker") or {"emoji": markup.STICKERS[0]})
        return layer

    def _backdrop_grab(self, x, y):
        """What the pointer is on, if a background is shown: "edge" (with self._sides), "slide" or None."""
        if not self.backdrop:
            return None
        cx, cy, cw, ch = self._canvas_box()
        px, py, pw, ph = self._picture_box()
        grab = 10
        sides = ""
        if abs(y - cy) < grab and cx - grab < x < cx + cw + grab:
            sides += "t"
        elif abs(y - cy - ch) < grab and cx - grab < x < cx + cw + grab:
            sides += "b"
        if abs(x - cx) < grab and cy - grab < y < cy + ch + grab:
            sides += "l"
        elif abs(x - cx - cw) < grab and cy - grab < y < cy + ch + grab:
            sides += "r"
        self._pan0 = (self.ox, self.oy)
        self._start = dict(self.backdrop), (px, py, pw, ph)
        if sides:
            self._sides = sides
            return "edge"
        if px <= x <= px + pw and py <= y <= py + ph:
            return "slide"
        return None

    def _mark_begin(self, x, y, ctrl=False, shift=False):
        self._mode = None
        self._before = self.layers
        self._at = (x, y)
        if not self.picture:
            return
        width, height = self.picture.width, self.picture.height
        px, py = self._to_picture(x, y)
        near = 9 / max(1e-6, self.zoom * self._unit())
        tool = "select" if ctrl else self.tool            # Ctrl: the pointer tool, whatever is chosen
        if tool == "select":
            if len(self.picks) == 1 and self.selected < len(self.layers):
                unit = 1 / max(1e-6, self.zoom * self._unit())
                knob = markup.rotate_knob(self.layers[self.selected], width, height, unit)
                if knob and math.hypot(px - knob[0], py - knob[1]) <= near * 1.4:
                    self._mode = "rotate"
                    return
                for i, (hx, hy) in markup.corner_knobs(self.layers[self.selected], width, height, unit).items():
                    if math.hypot(px - hx, py - hy) <= near:
                        self._mode, self._handle_name = "round", i
                        return
                for name, (hx, hy) in markup.handles(self.layers[self.selected], width, height).items():
                    if math.hypot(px - hx, py - hy) <= near * 1.4:
                        self._mode, self._handle_name = "shape", name
                        return
            index = markup.hit(self.layers, px, py, width, height, near)
            if shift:                                        # Shift: add to the choice, or sweep a frame
                if index is not None:
                    self.toggle(index)
                else:
                    self._mode, self._marq0 = "marquee", (px, py)
                return
            if not (index is not None and index in self.picks and len(self.picks) > 1):
                self.select(index)                           # (else: drag the whole choice)
            if index is not None:
                self._mode = "move"
                self._from = self.layers[index]
                self._group = {i: self.layers[i] for i in self.picks}
            else:
                self._mode = self._backdrop_grab(x, y) or "pan"
                self._pan0 = (self.ox, self.oy)
        elif tool == "background":
            self._mode = self._backdrop_grab(x, y) or "pan"
            self._pan0 = (self.ox, self.oy)
        elif tool is None:
            self._mode, self._pan0 = "pan", (self.ox, self.oy)
        elif tool == "text" and (hit := markup.hit(self.layers, px, py, width, height, near)) is not None \
                and self.layers[hit]["kind"] == "text":
            self.emit("text-wanted", 0.0, 0.0, hit)
        else:
            layer = self._new_layer(tool, px / width, py / height)
            self.layers = self.layers + (layer,)
            self._mode = "place" if tool in ("sticker", "number") else "draw"
            self._redraw()

    def _mark_update(self, dx, dy):
        if not self._mode:
            return
        if self._mode == "pan":
            self._pan_to(self._pan0[0] + dx, self._pan0[1] + dy)
            return
        if self._mode in ("edge", "slide"):
            self._backdrop_drag(dx, dy)
            return
        width, height = self.picture.width, self.picture.height
        px, py = self._to_picture(self._at[0] + dx, self._at[1] + dy)
        layers = list(self.layers)
        self.guides = []
        if self._mode in ("move", "shape", "round", "draw") and not self.lite and any(
                self.layers[i]["kind"] in ("blur", "mosaic") for i in (self.picks if self._mode != "draw" else [len(self.layers) - 1])
                if i < len(self.layers)):
            self.set_lite(True)
        snapping = self.snap and not self._free and self._mode in ("move", "shape") and not (
            self._mode == "shape" and markup.angle_of(self._before[self.selected]))
        if snapping:
            others = [markup.bounds(l, width, height) for i, l in enumerate(self._before)
                      if i not in self.picks and not l.get("hidden")]
            limit = 7 / max(1e-6, self.zoom * self._unit())
        if self._mode == "marquee":
            x0, y0 = self._marq0
            self.marquee = m = (min(x0, px), min(y0, py), max(x0, px), max(y0, py))
            self.picks = [i for i, l in enumerate(self.layers) if not l.get("hidden") and
                          (lambda b: b[0] < m[2] and b[2] > m[0] and b[1] < m[3] and b[3] > m[1])(
                              markup.bounds(l, width, height))]
            self._redraw()
            return
        if self._mode == "move":
            sx, sy = self._to_picture(*self._at)
            mx, my = px - sx, py - sy
            if snapping:
                mine = markup.union_box(self._before, list(self._group), width, height)
                mx, my, self.guides = markup.snap_move(mine, others, width, height, mx, my, limit)
            for i, old in self._group.items():
                layers[i] = markup.moved(old, mx / width, my / height)
        elif self._mode == "rotate":                         # Ctrl: in steps of 15 degrees, as in Illustrator
            layers[self.selected] = markup.turned_to(self._before[self.selected], px, py, width, height,
                                                     15.0 if self.ctrl else 0.0)
        elif self._mode == "round":
            old = self._before[self.selected]
            fractions = list(markup.corner_fractions(old, width, height))
            unit = 1 / max(1e-6, self.zoom * self._unit())
            fractions[self._handle_name] = markup.knob_radius(old, self._handle_name, px, py, width, height, unit)
            layers[self.selected] = dict(old, radii=tuple(fractions))
        elif self._mode == "shape":
            name = self._handle_name
            if snapping and isinstance(name, str) and self._before[self.selected]["kind"] in markup.BOXES:
                if "l" in name or "r" in name:
                    px, target = markup.snap_value(px, others, width, 0, limit)
                    if target is not None:
                        self.guides.append(("v", px, 0, height))
                if "t" in name or "b" in name:
                    py, target = markup.snap_value(py, others, height, 1, limit)
                    if target is not None:
                        self.guides.append(("h", py, 0, width))
            layers[self.selected] = markup.reshaped(self._before[self.selected], name, px, py, width, height)
        else:
            layer, point = layers[-1], (px / width, py / height)
            if self._mode == "place":
                layers[-1] = dict(layer, pts=(point,))
            elif layer["kind"] in markup.STROKES:
                lx, ly = layer["pts"][-1]
                if math.hypot((point[0] - lx) * width, (point[1] - ly) * height) * self.zoom * self._unit() >= 2:
                    layers[-1] = dict(layer, pts=layer["pts"] + (point,))
            else:
                (ax, ay) = layer["pts"][0]
                if getattr(self, "_square", False) and self._mode == "draw":
                    # Ctrl: a square or circle, or a line at a multiple of 45 degrees
                    ddx, ddy = (point[0] - ax) * width, (point[1] - ay) * height
                    if layer["kind"] in markup.ENDS:
                        reach = math.hypot(ddx, ddy)
                        angle = round(math.atan2(ddy, ddx) / (math.pi / 4)) * (math.pi / 4)
                        ddx, ddy = reach * math.cos(angle), reach * math.sin(angle)
                    else:
                        side = max(abs(ddx), abs(ddy))
                        ddx, ddy = math.copysign(side, ddx), math.copysign(side, ddy)
                    point = (ax + ddx / width, ay + ddy / height)
                layers[-1] = dict(layer, pts=(layer["pts"][0], point))
        self.layers = tuple(layers)
        self._redraw()

    def _backdrop_drag(self, dx, dy):
        """Drag an edge of the result (the picture stays where it is on screen) or slide the picture in it."""
        start, (px, py, pw, ph) = self._start
        k = pw / self.picture.width                         # screen units per picture pixel
        unit = k * max(self.picture.width, self.picture.height)
        b = dict(start)
        if self._mode == "slide":
            move = max(-start["l"], min(start["r"], dx / unit))
            b["l"], b["r"] = start["l"] + move, start["r"] - move
            move = max(-start["t"], min(start["b"], dy / unit))
            b["t"], b["b"] = start["t"] + move, start["b"] - move
        else:
            for side, sign, d in (("l", -1, dx), ("r", 1, dx), ("t", -1, dy), ("b", 1, dy)):
                if side in self._sides:
                    b[side] = max(0.0, min(1.0, start[side] + sign * d / unit))
        self.backdrop = b
        if self._mode == "edge":                            # keep the picture still on screen
            nx, ny, _w, _h = self._picture_box()
            self.ox += px - nx
            self.oy += py - ny
        self._redraw()

    def _mark_end(self):
        mode, self._mode = self._mode, None
        self.set_lite(False)
        if mode == "marquee":
            self.marquee = None
            self._redraw()
            self.emit("picked")
            return
        if self.guides:
            self.guides = []
            self._redraw()
        if mode in (None, "pan"):
            return
        if mode in ("edge", "slide"):
            if self.backdrop != self._start[0]:
                self.emit("backdrop-changed")
            self._stop_zoom()
            self.ox = self.oy = 0.0
            self.fit = True
            self.zoom = self.target = self._fit_zoom()
            self.emit("zoom-changed")
            self._redraw()
            return
        if mode == "draw":
            layer = self.layers[-1]
            W, H = self.picture.width, self.picture.height
            (ax, ay), (bx, by) = layer["pts"] if len(layer["pts"]) > 1 else (layer["pts"][0],) * 2
            if layer["kind"] == "text":
                if max(abs(bx - ax) * W, abs(by - ay) * H) * self.zoom * self._unit() < 6:    # a click: a usual frame
                    side = max(W, H)
                    self.layers = self.layers[:-1] + (dict(layer, pts=((ax, ay), (ax + 0.3 * side / W, ay +
                                                                                   layer["size"] * 2.6 * side / H))),)
            else:
                x0, y0, x1, y1 = markup.box(dict(layer, width=0), W, H)
                if max(x1 - x0, y1 - y0) * self.zoom * self._unit() < 4:      # a click, not a shape
                    self.layers = self._before
                    self._redraw()
                    return
        if self.layers != self._before:
            self.emit("drawn")
            if mode == "place" and self.layers[-1]["kind"] == "sticker":
                self.emit("picked")

    def _pan_to(self, ox, oy):
        self.ox, self.oy = ox, oy
        if self._mode != "edge":
            self._clamp()
        self._redraw()
        self.emit("moved")

    def _shift(self):
        """How far the picture's middle is from the middle of what is shown (they differ when the margins do)."""
        frame = self._frame()
        if not frame:
            return 0.0, 0.0
        W, H = self.picture.width, self.picture.height
        cw, ch, x, y = markup.canvas(W, H, frame)
        s = self.zoom * self._unit()
        sx, sy = (x + W / 2 - cw / 2) * s, (y + H / 2 - ch / 2) * s
        return ((sx, sy), (-sy, sx), (-sx, -sy), (sy, -sx))[self.turns % 4]

    def _picture_box(self):
        s = self.zoom * self._unit()
        w, h = self._picture_size()
        dx, dy = self._shift()
        return (self.get_width() / 2 + self.ox + dx - w * s / 2, self.get_height() / 2 + self.oy + dy - h * s / 2,
                w * s, h * s)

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

    def set_lite(self, on):
        if bool(on) != self.lite:
            self.lite = bool(on)
            self._redraw()

    def set_space(self, on):
        """Space held while marking up: a drag moves the canvas, whatever the tool."""
        on = bool(on)
        if on == self.space:
            return
        self.space = on
        if not self._mode:
            self.set_cursor(Gdk.Cursor.new_from_name("grab") if on else (self._tool_cursor() if self.tool else None))

    def set_ctrl(self, on):
        """Ctrl pressed or let go: the pointer tool is on loan, with its handles and cursors."""
        on = bool(on)
        if on == self.ctrl:
            return
        self.ctrl = on
        self._hover = None
        self._cursor_for(*self.pointer)
        self._redraw()

    def _tool_cursor(self):
        return Gdk.Cursor.new_from_name("crosshair") if self.tool not in (None, "select", "background") else None

    def _cursor_for(self, x, y):
        """While Ctrl is held: a move cross over a layer, resize arrows over its handles."""
        if self.crop or self.picker or self._mode or not self.picture or not self.tool:
            return
        if not self.ctrl:
            if self._hover is not None:
                self._hover = None
                self._redraw()
            self.set_cursor(self._tool_cursor())
            return
        width, height = self.picture.width, self.picture.height
        px, py = self._to_picture(x, y)
        near = 9 / max(1e-6, self.zoom * self._unit())
        name = None
        if len(self.picks) == 1 and self.selected is not None and self.selected < len(self.layers):
            unit = 1 / max(1e-6, self.zoom * self._unit())
            for hx, hy in markup.corner_knobs(self.layers[self.selected], width, height, unit).values():
                if math.hypot(px - hx, py - hy) <= near:
                    name = "pointer"
            for key, (hx, hy) in () if name else markup.handles(self.layers[self.selected], width, height).items():
                if math.hypot(px - hx, py - hy) <= near * 1.4:
                    name = {"tl": "nwse-resize", "br": "nwse-resize", "tr": "nesw-resize", "bl": "nesw-resize",
                            "t": "ns-resize", "b": "ns-resize", "l": "ew-resize", "r": "ew-resize"}.get(key, "crosshair")
                    break
        hover = markup.hit(self.layers, px, py, width, height, near)
        if name is None:
            name = "move" if hover is not None else "default"
        if hover != self._hover:
            self._hover = hover
            self._redraw()
        self.set_cursor(Gdk.Cursor.new_from_name(name))

    def _motion(self, _c, x, y):
        self.pointer = (x, y)
        if self.ctrl:
            self._cursor_for(x, y)
        if self.crop and self._handle is None:
            names = {"l": "ew-resize", "r": "ew-resize", "t": "ns-resize", "b": "ns-resize", "lt": "nwse-resize",
                     "rb": "nwse-resize", "rt": "nesw-resize", "lb": "nesw-resize", "move": "move"}
            hit = self._hit(x, y)
            self.set_cursor(Gdk.Cursor.new_from_name(names[hit]) if hit else None)

    def _scroll(self, ctl, dx, dy):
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

    def _drag_begin(self, g, x, y):
        if self.picker and self.picture:
            px, py = self._to_picture(x, y)
            colour = self.sample(px, py)
            if colour:
                done, self.picker = self.picker, None
                self.set_cursor(None)
                self._mode = None
                done(colour)
            return
        self._spacepan = bool(self.space and self.picture and (self.crop or not self.tool))
        if self._spacepan:                                    # Space held: move the picture, even over the crop frame
            self._handle = None
            self._drag0 = (self.ox, self.oy)
            self.set_cursor(Gdk.Cursor.new_from_name("grabbing"))
            return
        if self.crop:
            self._handle, self._crop0 = self._hit(x, y), list(self.crop)
            self._drag0 = (self.ox, self.oy)           # a drag that misses the frame moves the zoomed picture
            return
        if self.tool:
            if self.typing and self.picture:
                px, py = self._to_picture(x, y)
                x0, y0, x1, y1 = markup.box(self.layers[self.typing["index"]], self.picture.width, self.picture.height)
                if x0 <= px <= x1 and y0 <= py <= y1:
                    self._mode = None
                    return
            if self.space and self.picture:
                self._before, self._at = self.layers, (x, y)
                self._mode, self._pan0 = "pan", (self.ox, self.oy)
                self.set_cursor(Gdk.Cursor.new_from_name("grabbing"))
                return
            state = g.get_current_event_state()
            self._mark_begin(x, y, bool(state & Gdk.ModifierType.CONTROL_MASK), bool(state & Gdk.ModifierType.SHIFT_MASK))
            return
        self._drag0 = (self.ox, self.oy)
        if self.can_pan():
            self.set_cursor(Gdk.Cursor.new_from_name("grabbing"))

    def _drag_update(self, _g, dx, dy):
        if getattr(self, "_spacepan", False):
            self.ox, self.oy = self._drag0[0] + dx, self._drag0[1] + dy
            self._clamp()
            self._redraw()
            self.emit("moved")
            return
        if self.crop:
            if self._handle:
                _x, _y, pw, ph = self._picture_box()
                self.crop = move_crop(self._crop0, self._handle, dx / pw, dy / ph, self.crop_lock)
                self._redraw()
                self.emit("crop-changed")
            elif self.can_pan():
                self.ox, self.oy = self._drag0[0] + dx, self._drag0[1] + dy
                self._clamp()
                self._redraw()
                self.emit("moved")
            return
        if self.tool:
            state = _g.get_current_event_state()
            self._free = bool(state & Gdk.ModifierType.SHIFT_MASK)
            self._square = bool(state & Gdk.ModifierType.CONTROL_MASK)
            self._mark_update(dx, dy)
            return
        # a hand that trembles during a double-click must not drag the picture back to where it was
        if self.picture and not self._no_drag and not self._tick and abs(dx) + abs(dy) > 3:
            self.ox, self.oy = self._drag0[0] + dx, self._drag0[1] + dy
            self._clamp()
            self._redraw()
            self.emit("moved")

    def _drag_end(self, *_):
        if getattr(self, "_spacepan", False):
            self._spacepan = False
            self.set_cursor(Gdk.Cursor.new_from_name("grab") if self.space else None)
            return
        if self.tool and not self.crop:
            self._mark_end()
            if self.space:
                self.set_cursor(Gdk.Cursor.new_from_name("grab"))
            self._no_drag = False
            return
        self._handle = None
        self._no_drag = False
        self.set_cursor(None)

    def _pressed(self, _g, n, x, y):
        self.grab_focus()
        if self.typing and self.picture:
            px, py = self._to_picture(x, y)
            layer = self.layers[self.typing["index"]]
            x0, y0, x1, y1 = markup.box(layer, self.picture.width, self.picture.height)
            if x0 <= px <= x1 and y0 <= py <= y1:                       # inside the frame: put the caret there
                self._caret_to(markup.index_at(layer, self.picture.width, self.picture.height, px, py))
                self._no_drag = True
                return
            self.end_typing()
        if n >= 2:
            self._no_drag = True
        if n == 2 and self.tool == "select" and self.selected is not None and \
                self.layers[self.selected]["kind"] == "text":
            self.emit("text-wanted", *self.layers[self.selected]["pts"][0], self.selected)
        if n == 2 and self.picture and not self.crop and not self.tool:
            if self.fit:
                self.zoom_to(1.0 if self.zoom < 0.999 else 2.0, self._from_middle(x, y))
            else:
                self.fit_to_window()

    def _pinch(self, gesture, scale):
        ok, x, y = gesture.get_bounding_box_center()
        self.zoom_to(self._pinch0 * scale, self._from_middle(x, y) if ok else None, smooth=False)
