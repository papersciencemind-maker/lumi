import os
import time
from concurrent.futures import ThreadPoolExecutor

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango

from . import edit, info, loader as loading, markup, model
from .i18n import tr
from .preview import WHOLE, Preview
from .loader import THUMB
from .panel import Panel
from .toolbar import Toolbar, glyph
from .view import ImageView

PANEL_MIN, PANEL_MAX = 250, 480


def panel_has_window_buttons():
    """MacMint's menu bar shows close / minimise / maximise and the title of a maximised window."""
    source = Gio.SettingsSchemaSource.get_default()
    if not source.lookup("org.cinnamon", True):
        return False
    return any(":macmint-menubar@macmint:" in a for a in Gio.Settings.new("org.cinnamon").get_strv("enabled-applets"))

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
.lumi-pill { border-radius: 999px; padding: 3px 10px; background-color: alpha(currentColor, 0.07); box-shadow: inset 0 0 0 1px alpha(currentColor, 0.08); }
.lumi-side { border-left: 1px solid alpha(currentColor, 0.10); }
.lumi-side expander-widget > box { padding: 2px 0; }
.lumi-side .lumi-section { font-weight: 600; }
.lumi-side .lumi-key { font-size: 0.82em; }
.lumi-side .lumi-title { font-weight: 700; font-size: 1.08em; }
.lumi-status .lumi-round { border-radius: 999px; min-width: 20px; min-height: 20px; padding: 0; margin: 1px 6px; font-weight: 700; border: 1.5px solid alpha(currentColor, 0.45); }
.lumi-status .lumi-round:checked { background: @theme_selected_bg_color; border-color: @theme_selected_bg_color; color: white; }
.lumi-grip { min-width: 7px; }
.lumi-toolpill { margin: 10px; padding: 4px 6px; border-radius: 16px; background-color: alpha(@window_bg_color, 0.74);
  background-image: linear-gradient(to bottom, alpha(white, 0.16), alpha(white, 0.02));
  box-shadow: 0 3px 12px alpha(black, 0.18), 0 0 0 1px alpha(currentColor, 0.12), inset 0 1px 0 alpha(white, 0.30); }
.lumi-toolpill button { min-width: 34px; min-height: 34px; padding: 0; margin: 0; border-radius: 10px; }
.lumi-left { border-right: 1px solid alpha(currentColor, 0.10); }
.lumi-side .lumi-subtitle { font-weight: 700; opacity: 0.8; }
.lumi-side .lumi-align { min-width: 0; min-height: 0; padding: 2px 6px; font-size: 0.8em; }
.lumi-side .lumi-chip { min-width: 0; min-height: 0; padding: 4px 2px; border-radius: 8px; }
.lumi-side .lumi-bold label { font-weight: 800; }
.lumi-side .lumi-italic label { font-style: italic; }
.lumi-toolpill button:checked { background: @theme_selected_bg_color; color: white; }
.lumi-side flowboxchild { padding: 0; min-height: 0; }
.lumi-side .lumi-swatch, .lumi-side .lumi-emoji, .lumi-side .lumi-small { min-width: 0; min-height: 0; padding: 2px; }
.lumi-side .lumi-emoji { font-size: 1.35em; }
.lumi-side .lumi-layer { border-radius: 8px; padding: 0 2px; }
.lumi-side .lumi-layer.drop { border-top: 2px solid @theme_selected_bg_color; }
.lumi-side .lumi-layer.chosen { background: alpha(@theme_selected_bg_color, 0.18); }
.lumi-side .lumi-layer button { min-width: 0; min-height: 24px; padding: 0 3px; }
.lumi-side .linked > button { min-width: 0; padding-left: 4px; padding-right: 4px; }
.lumi-side .lumi-foot button { min-width: 0; padding-left: 4px; padding-right: 4px; }
.lumi-side .lumi-dot { min-width: 22px; min-height: 22px; padding: 0; border-radius: 999px; border: 2px solid transparent;
  background-image: radial-gradient(circle at 35% 28%, rgba(255,255,255,0.55), rgba(255,255,255,0) 58%);
  box-shadow: 0 1px 2px rgba(0,0,0,0.30); }
.lumi-side .lumi-dot:hover { box-shadow: 0 1px 4px rgba(0,0,0,0.40); }
.lumi-side .lumi-dot:checked { border-color: @theme_fg_color; box-shadow: inset 0 0 0 2px @theme_bg_color, 0 1px 3px rgba(0,0,0,0.35); }
.lumi-side .lumi-dot.changed { background-image: radial-gradient(circle at center, #ffffff 0, #ffffff 3px, rgba(255,255,255,0) 3.6px),
  radial-gradient(circle at 35% 28%, rgba(255,255,255,0.55), rgba(255,255,255,0) 58%); }
.lumi-side .lumi-red, .lumi-side .lumi-red:checked, .lumi-side .lumi-red:hover { background-color: #e5484d; }
.lumi-side .lumi-orange, .lumi-side .lumi-orange:checked, .lumi-side .lumi-orange:hover { background-color: #f08c2e; }
.lumi-side .lumi-yellow, .lumi-side .lumi-yellow:checked, .lumi-side .lumi-yellow:hover { background-color: #e6c229; }
.lumi-side .lumi-green, .lumi-side .lumi-green:checked, .lumi-side .lumi-green:hover { background-color: #3fae5a; }
.lumi-side .lumi-aqua, .lumi-side .lumi-aqua:checked, .lumi-side .lumi-aqua:hover { background-color: #2bb8c4; }
.lumi-side .lumi-blue, .lumi-side .lumi-blue:checked, .lumi-side .lumi-blue:hover { background-color: #3b6fe0; }
.lumi-side .lumi-purple, .lumi-side .lumi-purple:checked, .lumi-side .lumi-purple:hover { background-color: #8a5bd6; }
.lumi-side .lumi-magenta, .lumi-side .lumi-magenta:checked, .lumi-side .lumi-magenta:hover { background-color: #d6499c; }
.lumi-tag { background: alpha(black, 0.50); color: white; border-radius: 999px; padding: 2px 10px; margin: 8px; font-size: 0.85em;
  box-shadow: 0 0 0 1px alpha(white, 0.18), inset 0 1px 0 alpha(white, 0.22); }
.lumi-side .lumi-scale { padding: 2px 0 0 0; }
"""


class Item(GObject.Object):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.texture = None


SHAPE_STYLE = ("fill", "stroke", "fill_color", "gradient", "stroke_align")
TEXT_STYLE = ("font", "bold", "italic", "align", "shadow", "outline", "fill", "box_color", "outline_color")
ANY_STYLE = ("opacity", "dash", "gap", "marker", "clip", "join", "cap", "order")


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, loader):
        super().__init__(application=app, title="Lumi", default_width=1000, default_height=700)
        self.add_css_class("lumi-window")
        self.loader = loader
        self.store = Gio.ListStore(item_type=Item)
        self.paths = []
        self.index = -1
        self.original = None            # the current picture as it is on disk
        self.edits, self.saved = {}, {}  # path -> edit; what of it has been written out
        self.preview = Preview(loading.pixels)   # used by the worker thread only
        self._settling = 0
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.rendering = self.dirty = self.comparing = self.cropping = self.saving = False
        self.discard = False
        self.show_mark = False
        self.style = {}                  # colour, sizes and the sticker for new drawings
        self.last_backdrop = None
        self.tool = "pen"
        self.undone, self.redone = {}, {}      # path -> drawings as they were
        self._last_change = (None, 0.0)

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
        side_button = Gtk.ToggleButton(icon_name="document-edit-symbolic", tooltip_text="Edit (E)",
                                       action_name="win.edit")
        side_button.set_focus_on_click(False)
        mark_button = Gtk.ToggleButton(tooltip_text="Mark up: draw, text, blur, stickers (M)", action_name="win.mark")
        mark_button.set_child(glyph("highlight"))
        mark_button.set_focus_on_click(False)
        for w in (side_button, mark_button, button("view-fullscreen-symbolic", "Full screen (F)", self.toggle_fullscreen),
                  button("object-rotate-right-symbolic", "Rotate the view (R)", lambda: self.view.rotate()),
                  button("list-add-symbolic", "Zoom in (+)", lambda: self.view.zoom_by(1.25)),
                  self.zoom_button,
                  button("list-remove-symbolic", "Zoom out (−)", lambda: self.view.zoom_by(0.8))):
            self.header.pack_end(w)

        self.view = ImageView()
        self.view.connect("crop-changed", self._crop_dragged)
        self.view.connect("moved", self._view_moved)
        self.view.connect("drawn", self._drawn)
        self.view.connect("backdrop-changed", self._backdrop_dragged)
        self.view.connect("picked", lambda *_: self._sync_panel())
        self.view.connect("text-wanted", self._ask_text)
        self.view.style = self.style
        self.view.connect("zoom-changed", lambda *_: self.zoom_button.set_label(f"{self.view.zoom * 100:.0f}%"))
        self.message = Gtk.Label(label="Drop a picture here, or press Ctrl+O", wrap=True,
                                 halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
        self.message.add_css_class("dim-label")
        stage = Gtk.Overlay(child=self.view)
        stage.add_css_class("lumi-stage")
        stage.add_overlay(self.message)
        self.toolbar = Toolbar(self.pick_tool, self.undo, self.redo, self._snap_changed)
        self.toolbar.add_groups(self.set_text_align, self.align_layer)
        self.toolbar.set_visible(False)
        stage.set_hexpand(True)

        # side by side: the original in a second view that follows the first
        self.before = ImageView()
        self.before.set_can_target(False)
        self.before.lead = self.view

        def tag(text):
            label = Gtk.Label(label=text, halign=Gtk.Align.START, valign=Gtk.Align.START, can_target=False)
            label.add_css_class("lumi-tag")
            return label
        self.before_stage = Gtk.Overlay(child=self.before, hexpand=True, visible=False)
        self.before_stage.add_css_class("lumi-stage")
        self.before_stage.add_overlay(tag("Original"))
        self.after_tag = tag("Edited")
        self.after_tag.set_visible(False)
        stage.add_overlay(self.after_tag)
        self.stages = Gtk.Box(spacing=2, vexpand=True)
        self.stages.append(self.before_stage)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        column.append(self.toolbar)
        stage.set_vexpand(True)
        column.append(stage)
        self.stages.append(column)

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
        markup.SQUIRCLE = bool(info.load_settings().get("squircle", True))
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
        self.info_button = Gtk.ToggleButton(label="?", tooltip_text="File details (I)", action_name="win.info",
                                            valign=Gtk.Align.CENTER)
        self.info_button.add_css_class("lumi-round")
        self.info_button.set_focus_on_click(False)
        ends = Gtk.Box()
        ends.append(self.info_button)
        ends.append(self.strip_button)
        status.set_end_widget(ends)

        self.bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.bottom.add_css_class("lumi-bottom")
        self.bottom.append(self.strip_revealer)
        self.bottom.append(status)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        box.append(self.stages)
        box.append(self.bottom)

        # the panel on the right: editing tools and, on request, the file's details
        self.show_info = bool(info.load_settings().get("sidebar", False))
        self.show_edit = False
        self.panel = Panel(self)
        grip = Gtk.Box()                              # drag the panel's edge to make it narrower or wider
        grip.add_css_class("lumi-grip")
        grip.set_cursor(Gdk.Cursor.new_from_name("col-resize"))
        pull = Gtk.GestureDrag()
        pull.connect("drag-update", self._resize_panel)
        pull.connect("drag-end", lambda *_: info.save_setting("panel_width", self.panel_width))
        grip.add_controller(pull)
        self.panel_width = max(PANEL_MIN, min(PANEL_MAX, int(info.load_settings().get("panel_width", 272))))
        self.panel.set_size_request(self.panel_width, -1)
        side = Gtk.Box()
        side.add_css_class("lumi-side")
        side.append(grip)
        side.append(self.panel)
        self.side_revealer = Gtk.Revealer(child=side, transition_duration=180,
                                          transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT)
        # without this the sliders' wish to grow spreads to the panel, which then takes half the window
        self.side_revealer.set_hexpand(False)
        left = Gtk.ScrolledWindow(child=self.panel.marks.left, hscrollbar_policy=Gtk.PolicyType.NEVER, width_request=262)
        left.add_css_class("lumi-side")
        left.add_css_class("lumi-left")
        self.left_revealer = Gtk.Revealer(child=left, transition_duration=180, hexpand=False,
                                          transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT)
        row = Gtk.Box()
        row.append(self.left_revealer)
        row.append(box)
        row.append(self.side_revealer)
        self.set_child(row)
        self._build_menu()

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        keys.connect("key-released", self._key_up)
        self.connect("notify::is-active", lambda *_: (self.view.set_ctrl(False), self.view.set_space(False)) if not self.is_active() else None)
        self.add_controller(keys)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._dropped)
        self.add_controller(drop)
        self.connect("notify::fullscreened", self._fullscreen_changed)
        self.connect("notify::maximized", self._maximized_changed)
        self.connect("close-request", self._closing)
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
        self.original = None
        self.panel.set_histogram(None)
        self._reset_tools()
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
        self.original = picture
        self.view.show_picture(picture)
        self._say("" if picture else "Could not open this picture.\nThe file may be damaged or of an unsupported kind.")
        self._reset_tools()
        self._show_markup()
        if self.show_mark:
            self.view.set_tool(self.tool if self._editable() else None)
        if self.show_edit or not edit.plain_pixels(self.edits.get(path, edit.NEUTRAL)):
            self.refresh()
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
            self.title_label.set_label(name + ("  •" if self._unsaved(path) else ""))
            self.set_title(name + ("  •" if self._unsaved(path) else ""))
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
        self._sync_panel()

    def _sync_panel(self):
        path = self.current()
        panel = self.panel
        self.side_revealer.set_reveal_child((self.show_info or self.show_edit or self.show_mark)
                                            and not self.is_fullscreen())
        panel.title.set_label("Mark up" if self.show_mark else "Edit" if self.show_edit else "Information")
        panel.tools.set_visible(self.show_edit)
        panel.marks.set_visible(self.show_mark)
        panel.footer.set_visible(self.show_edit or self.show_mark)
        panel.compare_row.set_visible(self.show_edit)
        panel.reset_button.set_label("Clear" if self.show_mark else "Reset")
        self.toolbar.set_visible(self.show_mark and not self.is_fullscreen())
        self.left_revealer.set_reveal_child(self.show_mark and self.tool == "background" and not self.is_fullscreen())
        panel.details.set_visible(self.show_info)
        editable = self._editable()
        panel.tools.set_sensitive(editable)
        panel.marks.set_sensitive(editable)
        self.toolbar.set_sensitive(editable)
        panel.footer.set_sensitive(editable and not self.saving)
        e = self.edits.get(path, edit.NEUTRAL)
        changed = bool(path) and not edit.is_neutral(e)
        panel.save_button.set_sensitive(changed)
        panel.reset_button.set_sensitive(bool(e["layers"] or e["backdrop"]) if self.show_mark else changed)
        if self.show_mark:
            v = self.view
            size = markup.canvas(v.picture.width, v.picture.height, e["backdrop"])[:2] if v.picture else None
            panel.marks.picks = list(v.picks)
            panel.marks.refresh(self.tool, e["layers"], v.selected, e["backdrop"], self.style, size,
                                (v.picture.width, v.picture.height) if v.picture else None)
            chosen = e["layers"][v.selected] if v.selected is not None and v.selected < len(e["layers"]) else None
            self.toolbar.show_context(self.tool == "text" or bool(chosen and chosen["kind"] == "text"),
                                      chosen is not None)
            self.toolbar.buttons["undo"].set_sensitive(bool(self.undone.get(path)))
            self.toolbar.buttons["redo"].set_sensitive(bool(self.redone.get(path)))
        if self.show_info:
            shown = self.original if self.original and self.original.path == path else None
            if getattr(self, "_details_for", None) != (path, shown):
                panel.fill_details(path, shown)
                self._details_for = (path, shown)

    def _set_info(self, on):
        self.show_info = on
        self.info_action.set_state(GLib.Variant("b", on))
        info.save_setting("sidebar", on)
        self._details_for = None
        self._sync_panel()

    def _set_mark(self, on):
        if on and self.show_edit:
            self._set_edit(False)
        self.show_mark = on
        if not on:
            self.view.end_typing()
        self.mark_action.set_state(GLib.Variant("b", on))
        if on and self._editable():
            if self.view.turns:             # a view turned with R: draw on it as it is seen
                self._edit()
                self.view.turns = 0
                self.view.fit_to_window()
                self._changed()
            self.toolbar.show_tool(self.tool)
            self.view.set_tool(self.tool)
        else:
            self.view.set_tool(None)
        self._sync_panel()

    def _set_edit(self, on):
        if on and self.show_mark:
            self._set_mark(False)
        self.show_edit = on
        self.edit_action.set_state(GLib.Variant("b", on))
        if not on:
            self.crop_mode(False)
            self.side_by_side(False)
        self._sync_panel()
        if on:
            self.refresh()

    # ---- editing
    def _editable(self):
        p = self.original
        return bool(p and p.path == self.current() and not p.animation)

    def _edit(self):
        """The current picture's edit; a view that was turned with R becomes part of it."""
        e = self.edits.setdefault(self.current(), edit.neutral())
        while self.view.turns:
            edit.rotate(e, 1)
            self.view.turns = (self.view.turns - 1) % 4
        return e

    def _unsaved(self, path):
        e = self.edits.get(path)
        return bool(e) and not edit.is_neutral(e) and self.saved.get(path) != e

    def _reset_tools(self):
        self.comparing = self.cropping = self.view.hide_markup = False
        self.side_by_side(False)
        self.view.set_crop(None)
        self.panel.set_crop_state(False, fresh=True)
        self.panel.load(self.edits.get(self.current(), edit.NEUTRAL))

    def _changed(self):
        self._show_markup()
        self.refresh()
        self._sync()

    # ---- marking up
    def _show_markup(self):
        e = self.edits.get(self.current(), edit.NEUTRAL)
        if self.view.picture and not self.cropping:
            self.view.set_markup(e["layers"], e["backdrop"])

    def _remember(self, what, sticky=False):
        """Before a change to the drawings; quick repeats of the same slider count as one step."""
        path = self.current()
        e = self._edit()
        now = time.monotonic()
        key, at = self._last_change
        if not (what and key == (path, what) and (sticky or now - at < 1.0)):
            self.undone.setdefault(path, []).append((e["layers"], e["backdrop"]))
            del self.undone[path][:-100]
            self.redone.pop(path, None)
        self._last_change = ((path, what), now)
        return e

    def _put_layers(self, layers, what=None, sticky=False, quick=False):
        repeat = self._repeating(what)
        e = self._remember(what, sticky)
        e["layers"] = tuple(layers)
        self._show_markup()
        if quick and repeat:
            self._sync_soon()
        else:
            self._sync()

    def _lite_for(self, seconds):
        """Blur and mosaic show as plain shapes until `seconds` after the last change, then are drawn for real."""
        self.view.set_lite(True)
        if getattr(self, "_lite_timer", 0):
            GLib.source_remove(self._lite_timer)

        def done():
            self._lite_timer = 0
            self.view.set_lite(False)
            return False
        self._lite_timer = GLib.timeout_add(int(seconds * 1000), done)

    def _repeating(self, what):
        key, at = self._last_change
        return bool(what) and key == (self.current(), what) and time.monotonic() - at < 1.0

    def _sync_soon(self):
        """A slider is moving: only the title and buttons now, the whole panel once it rests."""
        path = self.current()
        e = self.edits.get(path, edit.NEUTRAL)
        name = os.path.basename(path or "")
        if path:
            self.title_label.set_label(name + ("  •" if self._unsaved(path) else ""))
        self.panel.save_button.set_sensitive(bool(path) and not edit.is_neutral(e))
        self.panel.reset_button.set_sensitive(bool(e["layers"] or e["backdrop"]))
        if getattr(self, "_sync_timer", 0):
            GLib.source_remove(self._sync_timer)
        self._sync_timer = GLib.timeout_add(350, self._sync_late)

    def _sync_late(self):
        self._sync_timer = 0
        self._sync()
        return False

    def _drawn(self, view):
        layers = view.layers
        added = len(layers) > len(self.edits.get(self.current(), edit.NEUTRAL)["layers"])
        self._put_layers(layers)
        if not added:
            self._sync_panel()                            # moved or reshaped: the choice stays as it was
        elif layers and layers[-1]["kind"] == "text" and not layers[-1]["text"]:
            self._ask_text(view, 0.0, 0.0, len(layers) - 1)      # a frame was drawn: type into it
        elif layers:
            self.view.selected = len(layers) - 1          # listed (and chosen) at once; the tool stays
            self._sync_panel()

    def pick_tool(self, name):
        if not self._editable():
            return
        self.view.end_typing()
        self.tool = name
        self.toolbar.show_tool(name)
        self.view.set_tool(name)
        self._sync_panel()

    def _picks(self):
        return [i for i in self.view.picks if i < len(self.view.layers)]

    def _selection(self):
        i = self.view.selected
        return i if i is not None and i < len(self.view.layers) else None

    def set_effect(self, effect):
        """Turn a chosen rectangle or ellipse into a blur or a mosaic (or back): draw the shape first, then switch."""
        layers = list(self.view.layers)
        picks = self._picks()
        done = False
        for i in picks:
            layer, kind = layers[i], layers[i]["kind"]
            if layer.get("form") or kind not in ("rect", "ellipse", "blur", "mosaic"):
                continue
            if effect in ("blur", "mosaic") and kind != effect:
                layers[i] = dict(layer, kind=effect, was=layer.get("was") or kind, oval=(kind == "ellipse") or
                                 (kind in ("blur", "mosaic") and bool(layer.get("oval"))),
                                 strength=self.style.get("cell", 0.02) if effect == "mosaic" else
                                 self.style.get("strength", 0.012))
                layers[i].setdefault("round", 0.0)
                done = True
            elif effect is None and kind in ("blur", "mosaic"):
                back = dict(layer, kind="ellipse" if layer.get("oval") else "rect")
                back.pop("was", None)
                layers[i] = back
                done = True
        if done:
            self._lite_for(0.5)                           # the shape shows first, the effect follows
            self._put_layers(layers, "effect")

    def set_squircle(self, on):
        """Squircle corners (smooth) or ordinary round ones, for the background, the picture and every shape."""
        markup.SQUIRCLE = bool(on)
        info.save_setting("squircle", bool(on))
        self.view._redraw()
        self._sync()

    def set_style(self, key, value):
        self.set_styles({key: value})

    def set_styles(self, changes):
        """Remember the style for what is drawn next, and apply it to every chosen layer it makes sense for."""
        self.style.update(changes)
        picks = self._picks()
        if not picks or not self._editable():
            return
        names = {"box": "fill", "text_color": "color", "text_size": "size", "number_size": "size", "sticker_size": "size", "cell": "strength"}
        layers = list(self.view.layers)
        touched = None
        for i in picks:
            layer = layers[i]
            new = dict(layer)
            for key, value in changes.items():
                name = names.get(key, key)
                if name == "width" and layer["kind"] == "highlight":
                    value *= 4
                blurry = layer["kind"] in ("blur", "mosaic")
                shape = layer["kind"] in ("rect", "ellipse") or (blurry and name in ("stroke", "stroke_align"))
                if name in layer or name in ANY_STYLE or \
                        (layer["kind"] == "text" and name in TEXT_STYLE) or (shape and name in SHAPE_STYLE) or \
                        (layer["kind"] in ("rect", "text") or blurry) and name == "round" or \
                        (blurry and name == "oval") or (layer["kind"] == "ellipse" and name == "form"):
                    new[name] = value
                    if name == "round":
                        new.pop("radii", None)            # the slider sets all four corners at once
                    touched = name
            if new != layer:
                layers[i] = new
        if touched and tuple(layers) != self.view.layers:
            if any(layers[i]["kind"] in ("blur", "mosaic") for i in picks):
                self._lite_for(0.45)                      # a plain shape while it is adjusted: no lag
            self._put_layers(layers, touched, quick=True)

    def set_sticker(self, sticker):
        self.style["sticker"] = sticker
        i = self._selection()
        if i is not None and self.view.layers[i]["kind"] == "sticker":
            layers = list(self.view.layers)
            layers[i] = {k: v for k, v in layers[i].items() if k not in ("emoji", "image")} | sticker
            self._put_layers(layers)
        elif self._editable():
            self.pick_tool("sticker")

    def set_backdrop(self, changes):
        """None switches the background off, {} on again (as it was), else the changes are applied."""
        if not self._editable() or not self.view.picture:
            return
        old = self.edits.get(self.current(), edit.NEUTRAL)["backdrop"]
        if changes is None:
            new = None
            self.last_backdrop = old or self.last_backdrop
        else:
            base = old or self.last_backdrop or markup.NEW_BACKDROP
            new = markup.restyle(base, self.view.picture.width, self.view.picture.height, changes)
        if new != old:
            what = "backdrop" + "".join(map(str, changes or ()))
            repeat = self._repeating(what) and bool(changes)
            e = self._remember(what)
            e["backdrop"] = new
            self._show_markup()
            if repeat:
                self._sync_soon()
            else:
                self._sync()

    def _backdrop_dragged(self, view):
        e = self._remember(None)
        e["backdrop"] = view.backdrop
        self.last_backdrop = view.backdrop
        self._show_markup()
        self._sync()

    def _snap_changed(self, on):
        self.view.snap = on

    def set_text_align(self, how):
        self.set_style("align", how)

    def align_layer(self, how):
        picks = self._picks()
        if not picks or not self.view.picture:
            return
        self._put_layers(markup.aligned_layers(self.view.layers, picks, how, self.view.picture.width,
                                               self.view.picture.height))

    def nudge(self, dx, dy, picture):
        """Arrow keys while marking up: move the picture inside the background, or the chosen layer (pixels)."""
        view = self.view
        if not view.picture:
            return False
        W, H = view.picture.width, view.picture.height
        if picture:
            b = self.edits.get(self.current(), edit.NEUTRAL)["backdrop"]
            if not b:
                return False
            step = 0.004
            mx = max(-b["l"], min(b["r"], dx * step))
            my = max(-b["t"], min(b["b"], dy * step))
            self.set_backdrop({"l": b["l"] + mx, "r": b["r"] - mx, "t": b["t"] + my, "b": b["b"] - my})
            return True
        i = self._selection()
        if i is None:
            return False
        layers = list(view.layers)
        layers[i] = markup.moved(layers[i], dx / W, dy / H)
        self._put_layers(layers, "nudge")
        return True

    def choose_background(self):
        from .chooser import BackgroundChooser
        BackgroundChooser(self, lambda p: self.set_backdrop({"bg": "image", "image": p})).present()

    def layer_select(self, i, add=False):
        self.pick_tool("select")
        if add:
            self.view.toggle(i)
        else:
            self.view.select(i)

    def layer_hidden(self, i, hidden):
        layers = list(self.view.layers)
        layers[i] = dict(layers[i], hidden=hidden)
        self._put_layers(layers)

    def begin_pick(self, done):
        """Eyedropper: the next click on the picture gives its colour to `done`; Esc cancels."""
        self.view.picker = done
        self.view.set_cursor(Gdk.Cursor.new_from_name("crosshair"))
        self.view.grab_focus()

    def layer_locked(self, i, locked):
        layers = list(self.view.layers)
        layers[i] = dict(layers[i], locked=locked)
        if locked and i in self.view.picks:
            self.view.picks = [p for p in self.view.picks if p != i]
        self._put_layers(layers)
        self._sync_panel()

    def layer_rename(self, i, name):
        layers = list(self.view.layers)
        layers[i] = dict(layers[i], name=name.strip() or None)
        self._put_layers(layers)

    def layer_move(self, i, step):
        layers = list(self.view.layers)
        layers[i], layers[i + step] = layers[i + step], layers[i]
        if self.view.selected == i:
            self.view.selected = i + step
        elif self.view.selected == i + step:
            self.view.selected = i
        self._put_layers(layers)

    def layer_reorder(self, src, dst):
        """A layer dragged in the list onto another one: it takes that place."""
        n = len(self.view.layers)
        if src == dst or not (0 <= src < n and 0 <= dst < n):
            return
        order = list(range(n))
        order.insert(dst, order.pop(src))                 # order[new] = old
        layers = [self.view.layers[o] for o in order]
        where = {old: new for new, old in enumerate(order)}
        picks = [where[k] for k in self.view.picks if k in where]
        selected = where.get(self.view.selected) if self.view.selected is not None else None
        self._put_layers(layers)
        self.view.picks, self.view.selected = picks, selected
        self._sync_panel()

    def layer_delete(self, i):
        gone = set(self._picks()) if i in self._picks() else {i}
        self.view.selected = None
        self._put_layers([l for k, l in enumerate(self.view.layers) if k not in gone])

    def _step(self, taken, kept):
        path = self.current()
        if not self._editable() or not taken.get(path):
            return
        e = self._edit()
        kept.setdefault(path, []).append((e["layers"], e["backdrop"]))
        e["layers"], e["backdrop"] = taken[path].pop()
        self._last_change = (None, 0.0)
        self.view.selected = None
        self._show_markup()
        self._sync()

    def undo(self):
        self._step(self.undone, self.redone)

    def redo(self):
        self._step(self.redone, self.undone)

    def _ask_text(self, _view, fx, fy, index):
        """Type text right on the picture: the layer is made first and follows every key."""
        path = self.current()
        self.view.selected = index
        self._sync_panel()

        def changed(i, text):
            layers = list(self.view.layers)
            if path == self.current() and i < len(layers):
                layers[i] = dict(layers[i], text=text)
                self._put_layers(layers, "text", True)

        def done():
            self._last_change = (None, 0.0)
            layers = list(self.view.layers)
            if path == self.current() and index < len(layers) and not layers[index]["text"].strip():
                del layers[index]                               # nothing typed: no layer
                self.view.selected = None
                self._put_layers(layers, "text", True)
                self._last_change = (None, 0.0)
            elif path == self.current() and index < len(self.view.layers):
                self.pick_tool("select")                       # so its font, size and style can be changed
                self.view.select(index)
            self.view._redraw()
            self._sync_panel()
        self.view.begin_typing(index, changed, done)

    def choose_file(self, title, done, folder=None):
        dialog = Gtk.FileDialog(title=title)
        images = Gtk.FileFilter(name=tr("Pictures"))
        images.add_pixbuf_formats()
        filters = Gio.ListStore(item_type=Gtk.FileFilter)
        filters.append(images)
        dialog.set_filters(filters)
        if folder and os.path.isdir(folder):
            dialog.set_initial_folder(Gio.File.new_for_path(folder))

        def chosen(d, result):
            try:
                done(d.open_finish(result).get_path())
            except GLib.Error:
                pass
        dialog.open(self, None, chosen)

    def set_value(self, key, value):
        if not self._editable():
            return
        e = self._edit()
        e[key] = value
        self._changed()

    def set_curve(self, channel, points):
        if not self._editable():
            return
        e = self._edit()
        curve = {k: v for k, v in e["curve"].items() if k != channel}
        if points:
            curve[channel] = points
        e["curve"] = curve
        self._changed()

    def set_hsl(self, hsl):
        if self._editable():
            self._edit()["hsl"] = hsl
            self._changed()

    def turn(self, direction):
        if self._editable():
            self.undone.pop(self.current(), None)      # older drawings no longer line up
            self.redone.pop(self.current(), None)
            edit.rotate(self._edit(), direction)
            self._recrop()

    def flip(self, horizontal):
        if self._editable():
            self.undone.pop(self.current(), None)
            self.redone.pop(self.current(), None)
            edit.flip(self._edit(), horizontal)
            self.panel.load(self._edit())
            self._recrop()

    def _recrop(self):
        if self.cropping:
            e = self._edit()
            self.view.set_crop(e["crop"] or [0.0, 0.0, 1.0, 1.0], self._lock())
        self._changed()

    def crop_mode(self, on):
        on = on and self._editable()
        if on == self.cropping:
            self.panel.set_crop_state(on)
            return
        e = self._edit() if on else None
        if on:
            self.side_by_side(False)
        self.cropping = on
        self.panel.set_crop_state(on)
        if on:
            self.view.turns = 0
            self.view.set_markup((), None)
            self.view.set_crop(e["crop"] or [0.0, 0.0, 1.0, 1.0], self._lock())
        else:
            self.view.set_crop(None)
        self._changed()

    def _frame(self):
        return edit.frame_size(self.original.width, self.original.height, self._edit())

    def _ratio(self):
        """Chosen width/height in pixels, or None for a free frame."""
        name = self.panel.ratio_name()
        if name == "Free":
            return None
        if name == "Original":
            w, h = self._frame()
            r = max(w, h) / min(w, h)
        else:
            a, b = name.split(":")
            r = int(a) / int(b)
        w, h = self._frame()
        portrait = (h > w) != self.panel.swap.get_active()
        return 1 / r if portrait else r

    def _lock(self):
        r = self._ratio()
        if r is None:
            return None
        w, h = self._frame()
        return r * h / w

    def set_ratio(self):
        """A shape was chosen: put the largest frame of it in the middle."""
        if not self._editable():
            return
        r = self._ratio()
        if r is None:
            self.view.crop_lock = None
            return
        w, h = self._frame()
        e = self._edit()
        edit.set_crop(e, model.centred_crop(r, w, h))
        self.undone.pop(self.current(), None)          # drawings moved with the frame
        self.redone.pop(self.current(), None)
        if not self.cropping:
            self.crop_mode(True)
        else:
            self.view.set_crop(e["crop"], self._lock())
            self._changed()

    def _crop_dragged(self, _view):
        rect = self.view.crop
        whole = rect[2] > 0.999 and rect[3] > 0.999
        edit.set_crop(self._edit(), None if whole else list(rect))
        self.undone.pop(self.current(), None)          # drawings moved with the frame
        self.redone.pop(self.current(), None)
        self._sync()

    def reset_edit(self):
        if not self.current():
            return
        if self.show_mark:                              # "Clear": the drawings only
            if self._editable():
                e = self._remember(None)
                e["layers"], e["backdrop"] = (), None
                self.view.selected = None
                self._show_markup()
                self._sync()
            return
        self.edits.pop(self.current(), None)
        self.saved.pop(self.current(), None)
        self._reset_tools()
        self._changed()

    def compare(self, on):
        if self.comparing != on and self._editable() and not self.cropping:
            self.comparing = self.view.hide_markup = on
            self.view.queue_draw()
            self.refresh()

    def _view_moved(self, *_):
        """Zoomed or panned an edited picture: once it rests, draw the new part sharp."""
        if self._settling:
            GLib.source_remove(self._settling)

        def settled():
            self._settling = 0
            path = self.current()
            if path and not edit.plain_pixels(self.edits.get(path, edit.NEUTRAL)) and not self.cropping:
                self.refresh()
            return False
        self._settling = GLib.timeout_add(120, settled)

    def _on_screen(self, width, height):
        """Which part of a width x height result is visible, and how large."""
        p = self.view.picture
        if p and (p.width, p.height) == (width, height) and self.view.get_width() > 1:
            return self.view.visible_part()
        unit = 1.0 / max(1, self.view.get_scale_factor())
        return WHOLE, model.fit_zoom(width, height, self.view.get_width() / unit, self.view.get_height() / unit)

    # ---- the preview, made on a worker thread; only the newest settings count
    def refresh(self):
        if not self._editable():
            return
        path, original = self.current(), self.original
        e = self.edits.get(path, edit.NEUTRAL)
        plain = self.comparing or (edit.plain_pixels(e) and not self.cropping)
        if plain:
            self.view.set_preview(path, original.texture, original.width, original.height)
            if not (self.show_edit and self.panel.advanced.get_active()):
                return                  # otherwise the worker still counts the histogram
        if self.rendering:
            self.dirty = True
            return
        self.rendering, self.dirty = True, False
        size = edit.frame_size if self.cropping else edit.output_size
        region, scale = self._on_screen(*size(original.width, original.height, e))
        self.worker.submit(self._render, path, original, dict(e), not self.cropping, plain, region, scale)

    def _render(self, path, original, e, crop, plain, region, scale):
        texture = histogram = detail = None
        try:
            self.preview.open(path)
            if plain:
                histogram = self.preview.proxy.histogram()
            else:
                base, part, covered = self.preview.render(e, crop, region, scale)
                histogram = base.histogram()
                texture = loading.texture_from_image(base)
                if part:
                    detail = (loading.texture_from_image(part), *covered)
        except Exception as error:
            print(f"lumi: preview failed: {error}")
        GLib.idle_add(self._rendered, path, original, e, crop, texture, histogram, detail)

    def _rendered(self, path, original, e, crop, texture, histogram, detail):
        self.rendering = False
        current = path == self.current() and self.original is original
        if current and histogram:
            self.panel.set_histogram(histogram)
        if current and texture and not self.comparing and crop != self.cropping:
            size = edit.output_size if crop else edit.frame_size
            self.view.set_preview(path, texture, *size(original.width, original.height, e), detail=detail)
            self._sync()
        if self.dirty:
            self.dirty = False
            self.refresh()
        return False

    # ---- saving
    def save_copy(self):
        if self._editable() and not edit.is_neutral(self.edits.get(self.current(), edit.NEUTRAL)):
            self._save(edit.copy_name(self.current()))

    def save_as(self):
        if not self._editable():
            return
        path = self.current()
        dialog = Gtk.FileDialog(title="Save as", initial_name=os.path.basename(edit.copy_name(path)),
                                initial_folder=Gio.File.new_for_path(os.path.dirname(path)))

        def done(d, result):
            try:
                target = d.save_finish(result).get_path()
            except GLib.Error:
                return
            if target and path == self.current():
                self._save(target)
        dialog.save(self, None, done)

    def _save(self, target):
        if self.saving:
            return
        path = self.current()
        e = dict(self.edits.get(path, edit.NEUTRAL))
        self.saving = True
        self._sync_panel()
        self.facts_label.set_label("Saving…")

        def work():
            error = None
            try:
                edit.save(loading.pixels(path), e, target, path)
            except Exception as err:
                error = str(err)
            GLib.idle_add(self._saved, path, e, target, error)
        self.worker.submit(work)

    def _saved(self, path, e, target, error):
        self.saving = False
        if error:
            self._alert("Could not save the picture", error)
            self._sync()
            return False
        self.saved[path] = e
        self.loader.forget(target)
        if target == path:                      # written over the original: the file is the edit now
            self.edits.pop(path, None)
            self.preview.forget()
            self.index = -1
            self.go(self.paths.index(path))
            return False
        self._add_file(target)
        self._sync()
        self.facts_label.set_label("Saved " + os.path.basename(target))
        return False

    def _add_file(self, target):
        """Show a newly written picture in the strip when it belongs to this folder."""
        here = self.current()
        if not here or os.path.dirname(target) != os.path.dirname(here) or target in self.paths \
                or not model.is_image(target):
            return
        names = [model.natural_key(os.path.basename(p)) for p in self.paths]
        at = sum(1 for n in names if n < model.natural_key(os.path.basename(target)))
        self.paths.insert(at, target)
        self.index = self.paths.index(here)
        self.store.insert(at, Item(target))

    def _closing(self, *_):
        unsaved = [p for p in self.edits if self._unsaved(p)]
        if self.discard or not unsaved:
            return False
        dialog = Gtk.AlertDialog(message="Close without saving?",
                                 detail=f"{len(unsaved)} picture(s) have changes that were not saved.",
                                 buttons=["Cancel", "Discard changes"], cancel_button=0, default_button=0)

        def answered(d, result):
            try:
                if d.choose_finish(result) == 1:
                    self.discard = True
                    self.close()
            except GLib.Error:
                pass
        dialog.choose(self, None, answered)
        return True

    def current(self):
        return self.paths[self.index] if 0 <= self.index < len(self.paths) else None

    # ---- the right-click menu
    def _build_menu(self):
        def action(name, run):
            a = Gio.SimpleAction(name=name)
            a.connect("activate", lambda *_: run())
            self.add_action(a)
            return a

        action("openwith-other", lambda: self.open_with_other())
        action("fit", lambda: self.view.fit_to_window())
        action("actual", lambda: self.view.zoom_to(1.0))
        action("fullscreen", self.toggle_fullscreen)
        action("rotate", lambda: self.turn(1) if self.show_mark else self.view.rotate())
        self.strip_action = Gio.SimpleAction.new_stateful("strip", None, GLib.Variant("b", self.strip_wanted))
        self.strip_action.connect("activate", lambda *_: self._toggle_strip())
        self.add_action(self.strip_action)
        def toggle(name, state, run):
            a = Gio.SimpleAction.new_stateful(name, None, GLib.Variant("b", state))
            a.connect("activate", lambda *_: run())
            self.add_action(a)
            return a

        self.mark_action = toggle("mark", self.show_mark, lambda: self._set_mark(not self.show_mark))
        action("mark-show", lambda: self._set_mark(True))
        self.info_action = toggle("info", self.show_info, lambda: self._set_info(not self.show_info))
        self.edit_action = toggle("edit", self.show_edit, lambda: self._set_edit(not self.show_edit))
        action("edit-show", lambda: self._set_edit(True))       # plain menu entries, without a tick box
        action("details-show", lambda: self._set_info(True))
        self.needs_file = [action("copy", self.copy_picture), action("folder", self.show_in_folder),
                           action("wallpaper", self.use_as_wallpaper),
                           action("trash", self.ask_trash)]

        menu = Gio.Menu()
        for section in ((("Fit to window", "fit", "0"), ("Actual size (100%)", "actual", "1"),
                         ("Full screen", "fullscreen", "F")),
                        (("Rotate the view", "rotate", "R"), ("Thumbnails", "strip", "T")),
                        (("Copy picture", "copy", "<Control>C"), ("Show in folder", "folder", None),
                         ("Set as wallpaper", "wallpaper", None)),
                        (("Edit picture", "edit-show", "E"), ("Mark up", "mark-show", "M"), ("File details", "details-show", "I"),
                         ("Move to Trash", "trash", "Delete"))):
            part = Gio.Menu()
            for label, name, accel in section:
                item = Gio.MenuItem.new(label, "win." + name)
                if accel:
                    item.set_attribute_value("accel", GLib.Variant("s", accel))
                part.append_item(item)
            menu.append_section(None, part)
        # "Open with": filled in each time the menu opens, for the picture that is showing
        self.openwith_menu = Gio.Menu()
        ow_part = Gio.Menu(); ow_part.append_submenu("Open with", self.openwith_menu)
        menu.insert_section(3, None, ow_part)
        ow = Gio.SimpleAction.new("openwith", GLib.VariantType("s"))
        ow.connect("activate", lambda _a, v: self.open_with(v.get_string()))
        self.add_action(ow)
        self.menu = Gtk.PopoverMenu.new_from_model(menu)
        self.menu.set_has_arrow(False)
        self.menu.set_halign(Gtk.Align.START)
        self.menu.set_parent(self.view)
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click.connect("pressed", lambda _g, _n, x, y: self.popup_menu(x, y))
        self.view.add_controller(click)

    SELF_DESKTOP = "io.github.papersciencemind.Lumi.desktop"

    def openwith_apps(self, path):
        """Other programs that can open this picture (Lumi itself left out), best matches first."""
        try:
            ctype = Gio.File.new_for_path(path).query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None).get_content_type()
        except GLib.Error:
            return []
        seen, out = set(), []
        for app in Gio.AppInfo.get_all_for_type(ctype):
            aid = app.get_id() or ""
            if aid == self.SELF_DESKTOP or aid in seen or not app.should_show():
                continue
            seen.add(aid); out.append(app)
        return out

    def fill_openwith(self):
        self.openwith_menu.remove_all()
        path = self.current()
        apps = self.openwith_apps(path) if path and os.path.exists(path) else []
        part = Gio.Menu()
        for app in apps:
            item = Gio.MenuItem.new(app.get_display_name(), None)
            item.set_action_and_target_value("win.openwith", GLib.Variant("s", app.get_id()))
            if app.get_icon():
                item.set_icon(app.get_icon())
            part.append_item(item)
        if apps:
            self.openwith_menu.append_section(None, part)
        other = Gio.Menu(); other.append("Other application…", "win.openwith-other")
        self.openwith_menu.append_section(None, other)

    def open_with(self, app_id):
        path = self.current()
        app = Gio.DesktopAppInfo.new(app_id) if app_id else None
        if not (path and app):
            return
        try:
            app.launch([Gio.File.new_for_path(path)], self.get_display().get_app_launch_context())
        except GLib.Error:
            pass

    def open_with_other(self):
        path = self.current()
        if not path:
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(path))
        launcher.set_always_ask(True)          # the system's own "open with" chooser
        launcher.launch(self, None, lambda l, r: self._launched(l, r))

    @staticmethod
    def _launched(launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error:
            pass                                 # cancelled

    def popup_menu(self, x, y):
        self.fill_openwith()
        spot = Gdk.Rectangle()
        spot.x, spot.y, spot.width, spot.height = int(x), int(y), 1, 1
        self.menu.set_pointing_to(spot)
        self.menu.popup()

    def copy_picture(self):
        path = self.current()
        e = self.edits.get(path, edit.NEUTRAL)
        if path and not edit.is_neutral(e):                 # what is seen, drawings and all
            e = dict(e)

            def work():
                im = edit.render(loading.pixels(path), e)
                if e["layers"] or e["backdrop"]:
                    im = markup.compose(im, e["layers"], e["backdrop"])
                GLib.idle_add(lambda: self._to_clipboard(loading.texture_from_image(im)) and False)
            self.worker.submit(work)
        elif self.view.picture:
            self._to_clipboard(self.view.picture.texture)

    def _to_clipboard(self, texture):
        # declared as a plain Gdk.Texture, so GTK offers png/jpeg and only encodes when another app pastes
        value = GObject.Value(Gdk.Texture, texture)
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
        self.edits.pop(path, None)
        self.saved.pop(path, None)
        self.undone.pop(path, None)
        self.redone.pop(path, None)
        self.loader.forget(path)
        self.index = -1
        self.store.remove(i)
        if self.paths:
            self.go(min(i, len(self.paths) - 1))
        else:
            self.original = None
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
        images = Gtk.FileFilter(name=tr("Pictures"))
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

    def _maximized_changed(self, *_):
        # the menu bar already shows the buttons and the name then: not twice
        double = self.is_maximized() and panel_has_window_buttons()
        self.header.set_show_title_buttons(not double)
        self.title_label.set_visible(not double)

    def _resize_panel(self, _gesture, dx, _dy):
        # the grip moves with the edge, so dx is what is still left to go
        width = max(PANEL_MIN, min(PANEL_MAX, int(self.panel_width - dx)))
        if width != self.panel_width:
            self.panel_width = width
            self.panel.set_size_request(width, -1)

    def side_by_side(self, on):
        on = bool(on) and self.show_edit and self._editable() and not self.cropping
        if on:
            self.before.show_picture(self.original)
        self.view.twin = self.before if on else None
        self.before_stage.set_visible(on)
        self.after_tag.set_visible(on)
        self.stages.set_homogeneous(on)
        self.panel.set_side_state(on)

    def _fullscreen_changed(self, *_):
        (self.add_css_class if self.is_fullscreen() else self.remove_css_class)("fullscreen")
        self._sync()

    def _key_up(self, _c, keyval, _code, state):
        name = Gdk.keyval_name(keyval) or ""
        if name in ("Control_L", "Control_R"):
            self.view.set_ctrl(False)
        elif name == "space":
            self.view.set_space(False)
        elif name in ("b", "B"):
            self.compare(False)

    def _key(self, _c, keyval, _code, state):
        name = Gdk.keyval_name(keyval) or ""
        if name in ("Control_L", "Control_R") and self.show_mark:
            self.view.set_ctrl(True)
        if self.view.picker and name == "Escape":
            self.view.picker = None
            self.view.set_cursor(None)
            return True
        if isinstance(self.get_focus(), Gtk.Text) or self.view.typing:
            return False                  # typing: letters are letters
        if (self.show_edit or self.cropping) and not self.show_mark and name == "space" and self.view.picture and \
                not (self.get_focus() and self.get_focus().is_ancestor(self.panel)):
            self.view.set_space(True)                     # editing: hold Space and drag to move the picture
            return True
        if self.show_mark:
            if name == "space" and self.view.picture and not (self.get_focus() and self.get_focus().is_ancestor(self.panel)):
                self.view.set_space(True)                 # held: drag to move the canvas, as in Photoshop
                return True
            if state & Gdk.ModifierType.CONTROL_MASK and name in ("z", "Z", "y"):
                self.redo() if name == "y" or state & Gdk.ModifierType.SHIFT_MASK else self.undo()
                return True
            arrows = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}
            if name in arrows:
                ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
                dx, dy = arrows[name]
                big = 10 if state & Gdk.ModifierType.SHIFT_MASK else 1
                if self.nudge(dx * big, dy * big, ctrl):
                    return True
            if name in ("Delete", "KP_Delete", "BackSpace"):   # never the file while drawing
                if self._selection() is not None:
                    self.layer_delete(self._selection())
                return True
            if state & Gdk.ModifierType.CONTROL_MASK and name in ("a", "A"):
                self.view.select_all()
                return True
            if name == "Escape":
                if self._selection() is not None:
                    self.view.select(None)
                else:
                    self._set_mark(False)
                return True
        if state & Gdk.ModifierType.CONTROL_MASK:
            if name in ("o", "O"):
                self.choose()
                return True
            if name in ("s", "S"):
                self.save_copy()
                return True
            if name in ("c", "C"):
                self.copy_picture()
                return True
            if name in ("w", "W", "q", "Q"):
                self.close()
                return True
            return False
        view = self.view
        focus = self.get_focus()
        if focus and focus.is_ancestor(self.panel) and name in ("Left", "Right", "Up", "Down", "Home", "End",
                                                               "Page_Up", "Page_Down", "space"):
            return False                  # the arrows belong to the slider or list in use
        if name in ("b", "B"):
            self.compare(True)
            return True
        if name in ("Escape", "Return") and self.cropping:
            self.crop_mode(False)
            return True
        actions = {
            "Left": lambda: self.go(self.index - 1), "Right": lambda: self.go(self.index + 1),
            "Page_Up": lambda: self.go(self.index - 1), "Page_Down": lambda: self.go(self.index + 1),
            "BackSpace": lambda: self.go(self.index - 1),
            "Home": lambda: self.go(0), "End": lambda: self.go(len(self.paths) - 1),
            "plus": lambda: view.zoom_by(1.25), "equal": lambda: view.zoom_by(1.25), "KP_Add": lambda: view.zoom_by(1.25),
            "minus": lambda: view.zoom_by(0.8), "KP_Subtract": lambda: view.zoom_by(0.8),
            "0": view.fit_to_window, "1": lambda: view.zoom_to(1.0),
            "r": view.rotate, "f": self.toggle_fullscreen, "F11": self.toggle_fullscreen,
            "t": self._toggle_strip, "i": lambda: self._set_info(not self.show_info), "e": lambda: self._set_edit(not self.show_edit),
            "y": lambda: self.side_by_side(not self.view.twin),
            "m": lambda: self._set_mark(not self.show_mark),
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
