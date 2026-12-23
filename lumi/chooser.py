"""Pick a background picture: folders on the left, their pictures on the right (as in GlassDeck's snip editor)."""
import json
import os
from concurrent.futures import ThreadPoolExecutor

from gi.repository import Gio, GLib, Gtk, Pango
from PIL import Image

from . import info, loader, markup
from .i18n import tr

TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
_textures = {}
_pool = ThreadPoolExecutor(2)


def folders():
    """The folders shown: Lumi's own list, started from GlassDeck's if there is one."""
    saved = info.load_settings().get("bg_folders")
    if isinstance(saved, list):
        return [p for p in saved if isinstance(p, str)]
    pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")
    found = markup.backdrop_folders_glassdeck() or [os.path.join(pictures, "GlassDeck Backgrounds"), pictures,
                                                    "/usr/share/backgrounds/linuxmint", "/usr/share/backgrounds"]
    return [p for p in found if os.path.isdir(p)]


def thumbnail(path):
    with Image.open(path) as im:
        im.draft("RGB", (320, 220))
        im = im.convert("RGB")
        im.thumbnail((300, 200))
        return loader.texture_from_image(im)


class BackgroundChooser(Gtk.Window):
    def __init__(self, parent, picked, current=None):
        super().__init__(title="Background", transient_for=parent, modal=True, default_width=780, default_height=540)
        self.picked = picked
        self.folders = folders()
        self.shown = None                                   # the folder listed on the right
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8, margin_bottom=8,
                       margin_start=8, margin_end=4)
        side.set_size_request(190, -1)
        self.list = Gtk.ListBox()
        self.list.add_css_class("navigation-sidebar")
        self.list.connect("row-selected", self._row)
        scroll = Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        side.append(scroll)
        row = Gtk.Box(spacing=6, homogeneous=True)
        add = Gtk.Button(label="+", tooltip_text="Add a folder")
        add.connect("clicked", lambda *_: self._add())
        self.minus = Gtk.Button(label="−", tooltip_text="Remove the folder from this list (files stay)")
        self.minus.connect("clicked", lambda *_: self._remove())
        row.append(add)
        row.append(self.minus)
        side.append(row)
        open_button = Gtk.Button(label="Open image…")
        open_button.connect("clicked", lambda *_: self._open())
        side.append(open_button)
        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=2,
                                max_children_per_line=6, homogeneous=True, column_spacing=6, row_spacing=8,
                                margin_top=8, margin_bottom=8, margin_start=8, margin_end=8, valign=Gtk.Align.START)
        self.grid.connect("child-activated", lambda _g, child: self._pick(child.path))
        self.empty = Gtk.Label(label="No pictures in this folder", vexpand=True)
        self.empty.add_css_class("dim-label")
        right = Gtk.Overlay(child=Gtk.ScrolledWindow(child=self.grid, hexpand=True, vexpand=True,
                                                    hscrollbar_policy=Gtk.PolicyType.NEVER))
        right.add_overlay(self.empty)
        self.empty.set_can_target(False)
        box = Gtk.Box()
        box.append(side)
        box.append(right)
        self.set_child(box)
        self._fill(0)

    def _fill(self, select):
        child = self.list.get_first_child()
        while child:
            self.list.remove(child)
            child = self.list.get_first_child()
        for path in self.folders:
            line = Gtk.Box(spacing=8, margin_top=4, margin_bottom=4)
            line.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
            line.append(Gtk.Label(label=os.path.basename(path.rstrip("/")) or path, xalign=0,
                                  ellipsize=Pango.EllipsizeMode.END, tooltip_text=path))
            row = Gtk.ListBoxRow(child=line)
            row.path = path
            self.list.append(row)
        row = self.list.get_row_at_index(min(select, max(0, len(self.folders) - 1)))
        if row:
            self.list.select_row(row)
        else:
            self._row(None, None)
        self.minus.set_sensitive(bool(self.folders))

    def _row(self, _list, row):
        child = self.grid.get_first_child()
        while child:
            self.grid.remove(child)
            child = self.grid.get_first_child()
        self.shown = row.path if row else None
        names = []
        try:
            names = sorted(n for n in os.listdir(self.shown) if n.lower().endswith(TYPES)) if self.shown else []
        except OSError:
            pass
        self.empty.set_visible(not names)
        for name in names:
            path = os.path.join(self.shown, name)
            picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, width_request=150, height_request=92,
                                  can_shrink=True)
            picture.add_css_class("card")
            label = Gtk.Label(label=os.path.splitext(name)[0], ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=18)
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            item.append(picture)
            item.append(label)
            child = Gtk.FlowBoxChild(child=item)
            child.path = path
            self.grid.append(child)
            self._load(path, picture)

    def _load(self, path, picture):
        if path in _textures:
            picture.set_paintable(_textures[path])
            return

        def work():
            try:
                texture = thumbnail(path)
            except Exception:
                return
            _textures[path] = texture
            GLib.idle_add(lambda: picture.set_paintable(texture) and False)
        _pool.submit(work)

    def _pick(self, path):
        self.picked(path)
        self.close()

    def _save(self):
        info.save_setting("bg_folders", self.folders)

    def _add(self):
        dialog = Gtk.FileDialog(title="Add a folder")

        def done(d, result):
            try:
                path = d.select_folder_finish(result).get_path()
            except GLib.Error:
                return
            if path and path not in self.folders:
                self.folders.append(path)
                self._save()
            self._fill(self.folders.index(path))
        dialog.select_folder(self, None, done)

    def _remove(self):
        row = self.list.get_selected_row()
        if row and row.path in self.folders:
            i = self.folders.index(row.path)
            self.folders.remove(row.path)
            self._save()
            self._fill(max(0, i - 1))

    def _open(self):
        dialog = Gtk.FileDialog(title="Choose a picture")
        images = Gtk.FileFilter(name=tr("Pictures"))
        images.add_pixbuf_formats()
        store = Gio.ListStore(item_type=Gtk.FileFilter)
        store.append(images)
        dialog.set_filters(store)

        def done(d, result):
            try:
                self._pick(d.open_finish(result).get_path())
            except GLib.Error:
                pass
        dialog.open(self, None, done)
