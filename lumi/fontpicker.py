"""A font chooser that applies each font as soon as it is chosen (click, or move with the arrow keys)."""
from gi.repository import Gtk, Pango, PangoCairo


class FontPicker(Gtk.MenuButton):
    def __init__(self, changed):
        super().__init__(hexpand=True, tooltip_text="Font: the text changes as you browse")
        self.changed = changed
        self.family = "Sans"
        self.label = Gtk.Label(label="Sans", xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.set_child(self.label)
        self.popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                      margin_start=6, margin_end=6)
        self.search = Gtk.SearchEntry(placeholder_text="Find a font")
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        self.list.set_filter_func(self._visible)
        scroller = Gtk.ScrolledWindow(min_content_height=300, max_content_height=300, min_content_width=250,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(self.list)
        box.append(self.search)
        box.append(scroller)
        self.popover.set_child(box)
        self.set_popover(self.popover)
        self.rows = {}
        self.quiet = False
        self.search.connect("search-changed", lambda *_: self.list.invalidate_filter())
        self.list.connect("row-selected", self._selected)
        self.popover.connect("show", self._open)

    def _visible(self, row):
        return self.search.get_text().lower() in row.family.lower()

    def _open(self, *_):
        if not self.rows:                                   # made when first wanted: there are hundreds
            names = sorted({f.get_name() for f in PangoCairo.font_map_get_default().list_families()}, key=str.lower)
            for name in names:
                label = Gtk.Label(xalign=0, margin_top=3, margin_bottom=3, margin_start=6)
                label.set_markup('<span font_family="%s" size="large">%s</span>' % (
                    name.replace('"', ""), name.replace("&", "&amp;").replace("<", "&lt;")))
                row = Gtk.ListBoxRow(child=label)
                row.family = name
                self.list.append(row)
                self.rows[name] = row
        self._mark()
        self.search.grab_focus()

    def _mark(self):
        row = self.rows.get(self.family)
        self.quiet = True
        if row:
            self.list.select_row(row)
        self.quiet = False
        if row:
            row.grab_focus()
            self.search.grab_focus()

    def _selected(self, _list, row):
        if row is not None and not self.quiet and row.family != self.family:
            self.family = row.family
            self.label.set_label(row.family)
            self.changed(row.family)

    def set_family(self, name):
        self.family = name or "Sans"
        self.label.set_label(self.family)
        if self.rows:
            self._mark()
