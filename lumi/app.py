import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from . import i18n
from .loader import Loader
from .window import CSS, Window

APP_ID = "io.github.papersciencemind.Lumi"


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        GLib.set_application_name("Lumi")
        self.loader = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.loader = Loader()
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.Window.set_default_icon_name("lumi")
        settings = Gtk.Settings.get_default()       # Light / Dark / Auto in MacMint switches the GTK theme while Lumi is open
        for name in ("gtk-theme-name", "gtk-application-prefer-dark-theme"):
            settings.connect("notify::" + name, lambda *_: self._restyle())

    def _restyle(self):
        """Redraw everything that draws itself (icons, histogram, canvas) in the new theme's colours."""
        def walk(w):
            w.queue_draw()
            c = w.get_first_child()
            while c:
                walk(c)
                c = c.get_next_sibling()
        for win in self.get_windows():
            walk(win)

    def do_activate(self):
        Window(self, self.loader).present()      # every launch gets its own window, on the workspace you are on

    def do_open(self, files, _n, _hint):
        for f in files:
            if f.get_path():
                win = Window(self, self.loader)
                win.open_path(f.get_path())
                win.present()
                break       # one folder per window; the arrows reach the others


def main():
    i18n.install()
    return App().run(sys.argv)
