import os

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango

from . import info, model
from .loader import THUMB
from .view import ImageView

CSS = b"""
.lumi-stage { background-color: alpha(black, 0.04); }
.lumi-window.fullscreen .lumi-stage { background-color: black; }
.lumi-window headerbar .title { font-weight: 600; }
.lumi-bottom { border-top: 1px solid alpha(currentColor, 0.10); }
.lumi-strip { padding: 6px 8px 2px 8px; background: none; }
.lumi-strip > row, .lumi-strip > child { padding: 3px; margin: 0 1px; border-radius: 10px; border: 2px solid transparent; }
.lumi-strip > row:selected, .lumi-strip > child:selected { border-color: @theme_selected_bg_color; background: alpha(@theme_selected_bg_color, 0.18); }
.lumi-thumb { border-radius: 7px; }
.lumi-status { padding: 3px 14px 4px 14px; font-size: 0.88em; min-height: 26px; }
.lumi-status button { min-height: 22px; min-width: 28px; padding: 0 2px; }
.lumi-pill { border-radius: 999px; padding: 3px 10px; }
.lumi-side { border-left: 1px solid alpha(currentColor, 0.10); }
.lumi-side expander-widget > box { padding: 2px 0; }
.lumi-side .lumi-section { font-weight: 600; }
.lumi-side .lumi-key { font-size: 0.82em; }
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
        self.title_label = Gtk.Label(label="Lumi", ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.title_label.add_css_class("title")
        self.header.set_title_widget(self.title_label)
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
        side_button = Gtk.ToggleButton(tooltip_text="Details panel (I)", action_name="win.sidebar")
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        side_button.set_icon_name("sidebar-show-right-symbolic" if theme.has_icon("sidebar-show-right-symbolic")
                                  else "dialog-information-symbolic")
        side_button.set_focus_on_click(False)
        for w in (side_button, button("view-fullscreen-symbolic", "Full screen (F)", self.toggle_fullscreen),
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
                                                 hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                 min_content_height=THUMB + 18)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._strip_scroll)
        self.strip_scroller.add_controller(wheel)
        self.strip_wanted = bool(info.load_settings().get("strip", True))
        self.strip_revealer = Gtk.Revealer(child=self.strip_scroller, transition_duration=180,
                                           transition_type=Gtk.RevealerTransitionType.SLIDE_UP)

        self.count_label = Gtk.Label(xalign=0, width_chars=12)
        self.facts_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        for label in (self.count_label, self.facts_label):
            label.add_css_class("dim-label")
        self.strip_button = Gtk.Button(tooltip_text="Show / hide the thumbnails (T)", halign=Gtk.Align.END)
        self.strip_button.add_css_class("flat")
        self.strip_button.set_focus_on_click(False)
        self.strip_button.connect("clicked", lambda *_: self.activate_action("win.strip", None))
        status = Gtk.CenterBox()                  # the facts stay in the true middle
        status.add_css_class("lumi-status")
        status.set_start_widget(self.count_label)
        status.set_center_widget(self.facts_label)
        status.set_end_widget(self.strip_button)

        self.bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.bottom.add_css_class("lumi-bottom")
        self.bottom.append(self.strip_revealer)
        self.bottom.append(status)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        box.append(stage)
        box.append(self.bottom)

        # the panel on the right: details now, the editing tools later
        self.side_wanted = bool(info.load_settings().get("sidebar", False))
        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12,
                             margin_bottom=16, margin_start=14, margin_end=14)
        self.details_grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, margin_top=8)
        heading = Gtk.Label(label="Information", xalign=0)
        heading.add_css_class("lumi-section")
        self.details_section = Gtk.Expander(label_widget=heading, expanded=True, child=self.details_grid)
        self.panel.append(self.details_section)
        side = Gtk.ScrolledWindow(child=self.panel, hscrollbar_policy=Gtk.PolicyType.NEVER, width_request=264)
        side.add_css_class("lumi-side")
        self.side_revealer = Gtk.Revealer(child=side, transition_duration=180,
                                          transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT)
        row = Gtk.Box()
        row.append(box)
        row.append(self.side_revealer)
        self.set_child(row)
        self._build_menu()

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
        if index == self.index and self.strip_wanted:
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
        path = self.current()
        if not path:
            self.title_label.set_label("Lumi")
            self.set_title("Lumi")
            self.count_label.set_label("")
            self.facts_label.set_label("")
        else:
            name = os.path.basename(path)
            self.title_label.set_label(name)
            self.set_title(name)
            self.count_label.set_label(f"{self.index + 1} / {len(self.paths)}")
            p = self.view.picture
            facts = [f"{p.width} × {p.height}"] if p and p.path == path else []
            facts.append(info.file_size(path))
            self.facts_label.set_label("   ·   ".join(f for f in facts if f))
        several = len(self.paths) > 1
        self.strip_revealer.set_reveal_child(self.strip_wanted and several)
        self.strip_button.set_visible(several)
        self.strip_button.set_icon_name("pan-down-symbolic" if self.strip_wanted else "pan-up-symbolic")
        self.bottom.set_visible(bool(path) and not self.is_fullscreen())
        for action in self.needs_file:
            action.set_enabled(bool(path))
        self.side_revealer.set_reveal_child(self.side_wanted and not self.is_fullscreen())
        if self.side_wanted:
            self._fill_details(path)

    def _fill_details(self, path):
        child = self.details_grid.get_first_child()
        while child:
            self.details_grid.remove(child)
            child = self.details_grid.get_first_child()
        for label, value in (info.details(path, self.view.picture) if path else []):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            key = Gtk.Label(label=label, xalign=0)
            key.add_css_class("dim-label")
            key.add_css_class("lumi-key")
            text = Gtk.Label(label=value, xalign=0, selectable=True, wrap=True, max_width_chars=22,
                             width_chars=22, wrap_mode=Pango.WrapMode.WORD_CHAR)
            text.set_can_focus(False)
            row.append(key)
            row.append(text)
            self.details_grid.append(row)

    def _toggle_side(self):
        self.side_wanted = not self.side_wanted
        self.side_action.set_state(GLib.Variant("b", self.side_wanted))
        info.save_setting("sidebar", self.side_wanted)
        self._sync()
    def current(self):
        return self.paths[self.index] if 0 <= self.index < len(self.paths) else None

    # ---- the right-click menu
    def _build_menu(self):
        def action(name, run):
            a = Gio.SimpleAction(name=name)
            a.connect("activate", lambda *_: run())
            self.add_action(a)
            return a

        action("fit", lambda: self.view.fit_to_window())
        action("actual", lambda: self.view.zoom_to(1.0))
        action("fullscreen", self.toggle_fullscreen)
        action("rotate", lambda: self.view.rotate())
        self.strip_action = Gio.SimpleAction.new_stateful("strip", None, GLib.Variant("b", self.strip_wanted))
        self.strip_action.connect("activate", lambda *_: self._toggle_strip())
        self.add_action(self.strip_action)
        self.side_action = Gio.SimpleAction.new_stateful("sidebar", None, GLib.Variant("b", self.side_wanted))
        self.side_action.connect("activate", lambda *_: self._toggle_side())
        self.add_action(self.side_action)
        self.needs_file = [action("copy", self.copy_picture), action("folder", self.show_in_folder),
                           action("wallpaper", self.use_as_wallpaper),
                           action("trash", self.ask_trash)]

        menu = Gio.Menu()
        for section in ((("Fit to window", "fit", "0"), ("Actual size (100%)", "actual", "1"),
                         ("Full screen", "fullscreen", "F")),
                        (("Rotate the view", "rotate", "R"), ("Thumbnails", "strip", "T")),
                        (("Copy picture", "copy", "<Control>C"), ("Show in folder", "folder", None),
                         ("Set as wallpaper", "wallpaper", None)),
                        (("Details panel", "sidebar", "I"), ("Move to Trash", "trash", "Delete"))):
            part = Gio.Menu()
            for label, name, accel in section:
                item = Gio.MenuItem.new(label, "win." + name)
                if accel:
                    item.set_attribute_value("accel", GLib.Variant("s", accel))
                part.append_item(item)
            menu.append_section(None, part)
        self.menu = Gtk.PopoverMenu.new_from_model(menu)
        self.menu.set_has_arrow(False)
        self.menu.set_halign(Gtk.Align.START)
        self.menu.set_parent(self.view)
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click.connect("pressed", lambda _g, _n, x, y: self.popup_menu(x, y))
        self.view.add_controller(click)

    def popup_menu(self, x, y):
        spot = Gdk.Rectangle()
        spot.x, spot.y, spot.width, spot.height = int(x), int(y), 1, 1
        self.menu.set_pointing_to(spot)
        self.menu.popup()

    def copy_picture(self):
        if self.view.picture:
            # declared as a plain Gdk.Texture, so GTK offers png/jpeg and only encodes when another app pastes
            value = GObject.Value(Gdk.Texture, self.view.picture.texture)
            self.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(value))

    def show_in_folder(self):
        Gtk.FileLauncher(file=Gio.File.new_for_path(self.current())).open_containing_folder(self, None, None)

    def use_as_wallpaper(self):
        try:
            info.set_wallpaper(self.current())
        except GLib.Error as e:
            self._alert("Could not set the wallpaper", e.message)

    def _alert(self, message, detail):
        Gtk.AlertDialog(message=message, detail=detail).show(self)

    def ask_trash(self):
        path = self.current()
        dialog = Gtk.AlertDialog(message="Move this picture to the Trash?", detail=os.path.basename(path),
                                 buttons=["Cancel", "Move to Trash"], cancel_button=0, default_button=1)

        def answered(d, result):
            try:
                if d.choose_finish(result) == 1:
                    self.trash(path)
            except GLib.Error:
                pass
        dialog.choose(self, None, answered)

    def trash(self, path):
        if path not in self.paths:
            return
        try:
            Gio.File.new_for_path(path).trash(None)
        except GLib.Error as e:
            self._alert("Could not move it to the Trash", e.message)
            return
        i = self.paths.index(path)
        del self.paths[i]
        self.loader.forget(path)
        self.index = -1
        self.store.remove(i)
        if self.paths:
            self.go(min(i, len(self.paths) - 1))
        else:
            self.view.show_picture(None)
            self._say("No pictures left in this folder")
            self._sync()

    # ---- the strip of small pictures
    def _tile_setup(self, _f, item):
        image = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        image.set_size_request(THUMB, THUMB)
        image.set_overflow(Gtk.Overflow.HIDDEN)
        image.add_css_class("lumi-thumb")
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
            if name in ("c", "C"):
                self.copy_picture()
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
            "t": self._toggle_strip, "i": self._toggle_side,
            "Delete": lambda: self.current() and self.ask_trash(),
            "Menu": lambda: self.popup_menu(view.get_width() / 2, view.get_height() / 2),
            "Escape": lambda: self.unfullscreen() if self.is_fullscreen() else self.close(),
        }
        if name in actions:
            actions[name]()
            return True
        return False

    def _toggle_strip(self):
        self.strip_wanted = not self.strip_wanted
        self.strip_action.set_state(GLib.Variant("b", self.strip_wanted))
        info.save_setting("strip", self.strip_wanted)
        self._sync()
        if self.strip_wanted:
            GLib.timeout_add(200, self._reveal_tile, self.index)

    def _strip_scroll(self, ctl, dx, dy):
        adj = self.strip_scroller.get_hadjustment()
        step = 1 if ctl.get_unit() == Gdk.ScrollUnit.SURFACE else 90
        adj.set_value(adj.get_value() + (dx or dy) * step)
        return True
