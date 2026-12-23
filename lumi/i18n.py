"""Translations. English is what the code says; other languages are looked up in strings.txt as text reaches a
widget, so the windows need no changes of their own. Same method and file format as MacMint's payload/i18n
(one block per message: English, Tiếng Việt, 日本語, 中文, 한국어; {} is filled in; a key ending with ": " matches any
text that starts with it). The language is the one chosen in MacMint (~/.config/macmint/language)."""
import os
import re

LANGUAGES = [("en", "English"), ("vi", "Tiếng Việt"), ("ja", "日本語"), ("zh", "中文（简体）"), ("ko", "한국어")]
PREF = os.path.expanduser("~/.config/macmint/language")
_exact, _upper, _patterns, _prefixes, _suffixes = {}, {}, [], [], []
_seen = set()
_reverse = {}


def current():
    try:
        code = open(PREF).read().strip()
    except OSError:
        code = ""
    if code not in dict(LANGUAGES):         # MacMint has not chosen: follow the system language
        code = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "en")[:2]
    return code if code in dict(LANGUAGES) else "en"


def entries():
    text = open(os.path.join(os.path.dirname(__file__), "strings.txt"), encoding="utf-8").read()
    block = []
    for line in [l for l in text.split("\n") if not l.startswith("#")] + [""]:
        if line:
            block.append(line.replace("\\n", "\n"))
        elif block:
            yield block
            block = []


def load(code):
    for d in (_exact, _upper, _reverse):
        d.clear()
    del _patterns[:], _prefixes[:], _suffixes[:]
    if code == "en":
        return
    col = [c for c, _ in LANGUAGES].index(code)
    for e in entries():
        if len(e) <= col:
            continue
        en, tr = e[0], e[col]
        if en.startswith(" "):
            _suffixes.append((en, tr))
        elif "{}" in en:
            _patterns.append((re.compile("^" + "(.*?)".join(map(re.escape, en.split("{}"))) + "$", re.S), tr))
        elif en.endswith((": ", ":\n")):
            _prefixes.append((en, tr))
        else:
            _exact[en] = tr
            _reverse.setdefault(tr, en)
            _upper[en.upper()] = tr


def tr(s):
    if not isinstance(s, str) or not s:
        return s
    if os.environ.get("LUMI_I18N_DUMP") and s not in _seen and any(c.isalpha() for c in s):
        _seen.add(s)
        with open(os.environ["LUMI_I18N_DUMP"], "a", encoding="utf-8") as f:
            f.write(s.replace("\n", "\\n") + "\n")
    if not _exact and not _patterns:
        return s
    if s in _exact:
        return _exact[s]
    if s == s.upper() and s in _upper:
        return _upper[s].upper()
    for en, t in _suffixes:
        if s.endswith(en):
            return tr(s[:-len(en)]) + t
    for rx, t in _patterns:
        m = rx.match(s)
        if m:
            return t.format(*[tr(g) for g in m.groups()])
    for en, t in _prefixes:
        if s.startswith(en):
            return t + s[len(en):]
    return s


def english(s):
    """The English text of something already translated (to find its explanation)."""
    return _reverse.get(s, s)


def _wrap(cls, name, positions=()):
    old = getattr(cls, name)

    def new(*a, **k):
        a = list(a)
        for i in positions:
            if i < len(a):
                a[i] = tr(a[i])
        return old(*a, **k)
    setattr(cls, name, new)


TEXT_PROPERTIES = ("label", "tooltip_text", "title", "placeholder_text", "message", "detail", "text")


def install():
    """Call once, before any widget is made."""
    from gi.repository import GObject, Gio, Gtk
    load(current())
    if not (_exact or _patterns or os.environ.get("LUMI_I18N_DUMP")):
        return
    old_init = GObject.Object.__init__

    def init(self, *a, **k):
        for key in TEXT_PROPERTIES:
            if isinstance(k.get(key), str) and not (key == "text" and isinstance(self, Gtk.Editable)):
                k[key] = tr(k[key])
        if isinstance(k.get("buttons"), (list, tuple)):
            k["buttons"] = [tr(b) for b in k["buttons"]]
        return old_init(self, *a, **k)
    GObject.Object.__init__ = init
    for cls in (Gtk.Label, Gtk.Button, Gtk.CheckButton):
        _wrap(cls, "set_label", (1,))
    _wrap(Gtk.Widget, "set_tooltip_text", (1,))
    _wrap(Gtk.Window, "set_title", (1,))
    _wrap(Gtk.Entry, "set_placeholder_text", (1,))
    _wrap(Gio.Menu, "append", (1,))
    _wrap(Gio.Menu, "append_submenu", (1,))
    _wrap(Gio.MenuItem, "set_label", (1,))
    _wrap(Gio.MenuItem, "new", (0,)) if False else None
    old_item = Gio.MenuItem.new
    Gio.MenuItem.new = staticmethod(lambda label, action=None: old_item(tr(label), action))
    old_list = Gtk.DropDown.new_from_strings
    Gtk.DropDown.new_from_strings = staticmethod(lambda strings: old_list([tr(s) for s in strings]))
