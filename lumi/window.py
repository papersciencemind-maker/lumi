import os

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango

from . import model
from .loader import THUMB
from .view import ImageView

CSS = b"""
.lumi-stage { background-color: alpha(black, 0.04); }
.lumi-window.fullscreen .lumi-stage { background-color: black; }
.lumi-strip { padding: 4px 8px; }
.lumi-strip > row, .lumi-strip > child { padding: 3px; margin: 0 1px; border-radius: 10px; border: 2px solid transparent; }
.lumi-strip > row:selected, .lumi-strip > child:selected { border-color: @theme_selected_bg_color; background: alpha(@theme_selected_bg_color, 0.18); }
.lumi-pill { border-radius: 999px; padding: 3px 10px; }
"""


class Item(GObject.Object):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.texture = None


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, loader):
        super().__init__(application=app, title="Lumi", default_width=1000, default_height=700)
        self.add_css_class("lumi-window")
        self.loader = loader
        self.store = Gio.ListStore(item_type=Item)
        self.paths = []
        self.index = -1

        self.header = Gtk.HeaderBar()
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title_label = Gtk.Label(label="Lumi", ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.title_label.add_css_class("title")
        self.sub_label = Gtk.Label()
        self.sub_label.add_css_class("subtitle")
        titles.append(self.title_label)
        titles.append(self.sub_label)
        self.header.set_title_widget(titles)
        self.set_titlebar(self.header)

        def button(icon, tip, action):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip)
            b.set_focus_on_click(False)
            b.connect("clicked", lambda *_: action())
            return b

        self.header.pack_start(button("document-open-symbolic", "Open (Ctrl+O)", self.choose))
        self.zoom_button = Gtk.Button(label="100%", tooltip_text="Fit (0) / actual size (1)")
        self.zoom_button.add_css_class("lumi-pill")
        self.zoom_button.set_focus_on_click(False)
        self.zoom_button.connect("clicked", lambda *_: self.view.zoom_to(1.0) if self.view.fit else self.view.fit_to_window())
        for w in (button("view-fullscreen-symbolic", "Full screen (F)", self.toggle_fullscreen),
                  button("object-rotate-right-symbolic", "Rotate the view (R)", lambda: self.view.rotate()),
                  button("list-add-symbolic", "Zoom in (+)", lambda: self.view.zoom_by(1.25)),
                  self.zoom_button,
                  button("list-remove-symbolic", "Zoom out (−)", lambda: self.view.zoom_by(0.8))):
            self.header.pack_end(w)

        self.view = ImageView()
        self.view.connect("zoom-changed", lambda *_: self.zoom_button.set_label(f"{self.view.zoom * 100:.0f}%"))
        self.message = Gtk.Label(label="Drop a picture here, or press Ctrl+O", wrap=True,
                                 halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
        self.message.add_css_class("dim-label")
        stage = Gtk.Overlay(child=self.view)
        stage.add_css_class("lumi-stage")
        stage.add_overlay(self.message)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._tile_setup)
        factory.connect("bind", self._tile_bind)
        factory.connect("unbind", self._tile_unbind)
        self.selection = Gtk.SingleSelection(model=self.store)
        self.selection.connect("notify::selected", self._picked)
        self.strip = Gtk.ListView(model=self.selection, factory=factory, orientation=Gtk.Orientation.HORIZONTAL)
        self.strip.add_css_class("lumi-strip")
        self.strip_scroller = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 min_content_height=THUMB + 18)
        self.strip_wanted = True

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(stage)
        box.append(self.strip_scroller)
        self.set_child(box)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._dropped)
        self.add_controller(drop)
        self.connect("notify::fullscreened", self._fullscreen_changed)
        self._sync()

    # ---- opening and moving through a folder
    def open_path(self, path):
        path = os.path.abspath(path)
        if os.path.isdir(path):
            found = sorted((n for n in os.listdir(path) if model.is_image(n)), key=model.natural_key)
            if not found:
                self._say("No pictures in this folder")
                return
            path = os.path.join(path, found[0])
        self.paths = model.siblings(path)
        self.index = -1
        self.store.splice(0, self.store.get_n_items(), [Item(p) for p in self.paths])
        self.go(self.paths.index(path))

    def go(self, index):
        if not self.paths:
            return
        index = max(0, min(len(self.paths) - 1, index))
        if index == self.index:
            return
        self.index = index
        path = self.paths[index]
        near = [path] + [self.paths[i] for i in (index + 1, index - 1) if 0 <= i < len(self.paths)]
        self.loader.want(near)
        self.loader.get(path, self._loaded)
        for other in near[1:]:
            self.loader.get(other)
        self._sync()
        if self.selection.get_selected() != index:
            self.selection.set_selected(index)
        GLib.idle_add(self._reveal_tile, index)

    def _reveal_tile(self, index):
        if index == self.index and self.strip_scroller.get_visible():
            adj = self.strip_scroller.get_hadjustment()
            n = self.store.get_n_items()
            if n:
                tile = adj.get_upper() / n
                adj.set_value(tile * (index + 0.5) - adj.get_page_size() / 2)
        return False

    def _loaded(self, path, picture, error):
        if self.index < 0 or path != self.paths[self.index]:
            return
        self.view.show_picture(picture)
        self._say("" if picture else "Could not open this picture.\nThe file may be damaged or of an unsupported kind.")
        self._sync()

    def _say(self, text):
        self.message.set_label(text)
        self.message.set_visible(bool(text))

    def _sync(self):
        if self.index < 0:
            self.title_label.set_label("Lumi")
            self.sub_label.set_label("")
        else:
            path = self.paths[self.index]
            name = os.path.basename(path)
            self.title_label.set_label(name)
            self.set_title(name)
            text = f"{self.index + 1} / {len(self.paths)}"
            p = self.view.picture
            if p and p.path == path:
                text += f"  ·  {p.width} × {p.height}"
            self.sub_label.set_label(text)
        self.strip_scroller.set_visible(self.strip_wanted and len(self.paths) > 1 and not self.is_fullscreen())

    # ---- the strip of small pictures
    def _tile_setup(self, _f, item):
        image = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        image.set_size_request(THUMB, THUMB)
        image.set_overflow(Gtk.Overflow.HIDDEN)
        frame = Gtk.Box(halign=Gtk.Align.CENTER, width_request=THUMB, height_request=THUMB)
        frame.append(image)
        item.set_child(frame)

    def _tile_bind(self, _f, item):
        data = item.get_item()
        image = item.get_child().get_first_child()
        image.shows = data.path
        image.set_paintable(data.texture)
        item.get_child().set_tooltip_text(os.path.basename(data.path))
        if data.texture is None:
            def got(path, texture):
                data.texture = texture
                if getattr(image, "shows", None) == path:
                    image.set_paintable(texture)
                return False
            self.loader.thumb(data.path, got)

    def _tile_unbind(self, _f, item):
        image = item.get_child().get_first_child()
        image.shows = None
        image.set_paintable(None)

    def _picked(self, *_):
        i = self.selection.get_selected()
        if i != Gtk.INVALID_LIST_POSITION and self.paths and i != self.index:
            self.go(i)

    # ---- commands
    def choose(self):
        dialog = Gtk.FileDialog(title="Open a picture")
        images = Gtk.FileFilter(name="Pictures")
        images.add_pixbuf_formats()
        filters = Gio.ListStore(item_type=Gtk.FileFilter)
        filters.append(images)
        dialog.set_filters(filters)

        def done(d, result):
            try:
                self.open_path(d.open_finish(result).get_path())
            except GLib.Error:
                pass
        dialog.open(self, None, done)

    def _dropped(self, _t, files, _x, _y):
        paths = [f.get_path() for f in files.get_files() if f.get_path()]
        if paths:
            self.open_path(paths[0])
        return bool(paths)

    def toggle_fullscreen(self):
        self.unfullscreen() if self.is_fullscreen() else self.fullscreen()

    def _fullscreen_changed(self, *_):
        (self.add_css_class if self.is_fullscreen() else self.remove_css_class)("fullscreen")
        self._sync()

    def _key(self, _c, keyval, _code, state):
        name = Gdk.keyval_name(keyval) or ""
        if state & Gdk.ModifierType.CONTROL_MASK:
            if name in ("o", "O"):
                self.choose()
                return True
            if name in ("w", "W", "q", "Q"):
                self.close()
                return True
            return False
        view = self.view
        actions = {
            "Left": lambda: self.go(self.index - 1), "Right": lambda: self.go(self.index + 1),
            "Page_Up": lambda: self.go(self.index - 1), "Page_Down": lambda: self.go(self.index + 1),
            "space": lambda: self.go(self.index + 1), "BackSpace": lambda: self.go(self.index - 1),
            "Home": lambda: self.go(0), "End": lambda: self.go(len(self.paths) - 1),
            "plus": lambda: view.zoom_by(1.25), "equal": lambda: view.zoom_by(1.25), "KP_Add": lambda: view.zoom_by(1.25),
            "minus": lambda: view.zoom_by(0.8), "KP_Subtract": lambda: view.zoom_by(0.8),
            "0": view.fit_to_window, "1": lambda: view.zoom_to(1.0),
            "r": view.rotate, "f": self.toggle_fullscreen, "F11": self.toggle_fullscreen,
            "t": self._toggle_strip,
            "Escape": lambda: self.unfullscreen() if self.is_fullscreen() else self.close(),
        }
        if name in actions:
            actions[name]()
            return True
        return False

    def _toggle_strip(self):
        self.strip_wanted = not self.strip_wanted
        self._sync()
