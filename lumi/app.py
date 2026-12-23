import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .loader import Loader
from .window import CSS, Window
from .workspace import to_this_workspace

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

    def _show(self, win):
        """One window: bring it to the workspace you are on instead of taking you to the one it was left on."""
        if win.get_mapped():
            to_this_workspace(win)
        win.present()

    def do_activate(self):
        self._show((self.get_windows() or [None])[0] or Window(self, self.loader))

    def do_open(self, files, _n, _hint):
        for f in files:
            if f.get_path():
                win = (self.get_windows() or [None])[0] or Window(self, self.loader)
                win.open_path(f.get_path())      # the arrows reach the other pictures of its folder
                self._show(win)
                break


def main():
    return App().run(sys.argv)
