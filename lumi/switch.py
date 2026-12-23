"""A row with a label on the left and a switch on the right, so every on/off setting lines up in one column."""
from gi.repository import Gtk


class Toggle(Gtk.Box):
    """Looks like Gtk.CheckButton(label=...) to the code around it: get_active, set_active, "toggled"."""

    def __init__(self, label, active=False, extra=None, tip=None):
        super().__init__(spacing=8, tooltip_text=tip)
        self.label = Gtk.Label(label=label, xalign=0, hexpand=True, wrap=True)
        self.append(self.label)
        if extra is not None:
            self.append(extra)
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER, active=active)
        self.append(self.switch)

    def get_active(self):
        return self.switch.get_active()

    def set_active(self, on):
        self.switch.set_active(bool(on))

    def connect(self, name, callback, *args):
        if name == "toggled":
            return self.switch.connect("notify::active", lambda *_: callback(self, *args))
        return super().connect(name, callback, *args)
