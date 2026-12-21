from gi.repository import Gtk


def section(title, child):
    heading = Gtk.Label(label=title, xalign=0)
    heading.add_css_class("lumi-section")
    return Gtk.Expander(label_widget=heading, expanded=True, child=child)
