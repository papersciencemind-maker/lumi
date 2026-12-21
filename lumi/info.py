"""What can be said about a file: for the bottom bar and the details window."""
import datetime
import json
import os

from gi.repository import Gio, GLib

SETTINGS = os.path.join(GLib.get_user_config_dir(), "lumi", "settings.json")


def load_settings():
    try:
        with open(SETTINGS) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_setting(key, value):
    data = load_settings()
    data[key] = value
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS, "w") as f:
            json.dump(data, f)
    except OSError:
        pass


def file_size(path):
    try:
        return GLib.format_size(os.path.getsize(path))
    except OSError:
        return ""


def camera(path):
    """(label, value) rows from the photo's EXIF data; none when Pillow is missing."""
    rows = []
    try:
        from PIL import Image
        with Image.open(path) as im:
            exif = im.getexif()
            shot = exif.get_ifd(0x8769)
        model = " ".join(str(exif.get(k, "")).strip("\x00 ") for k in (271, 272)).strip()
        if model:
            rows.append(("Camera", model))
        if shot.get(36867):
            rows.append(("Taken", str(shot[36867]).replace(":", "-", 2)))
        parts = []
        if shot.get(33434):
            t = float(shot[33434])
            parts.append(f"1/{round(1 / t)} s" if 0 < t < 1 else f"{t:g} s")
        if shot.get(33437):
            parts.append(f"f/{float(shot[33437]):g}")
        if shot.get(34855):
            parts.append(f"ISO {shot[34855]}")
        if shot.get(37386):
            parts.append(f"{float(shot[37386]):g} mm")
        if parts:
            rows.append(("Exposure", " · ".join(parts)))
    except Exception:
        pass
    return rows


def details(path, picture):
    rows = [("Name", os.path.basename(path)), ("Folder", os.path.dirname(path))]
    kind, _ = Gio.content_type_guess(path, None)
    rows.append(("Type", Gio.content_type_get_description(kind)))
    if picture and picture.path == path:
        mp = picture.width * picture.height / 1e6
        rows.append(("Dimensions", f"{picture.width} × {picture.height}" + (f"  ({mp:.1f} MP)" if mp >= 0.1 else "")))
    try:
        st = os.stat(path)
        rows.append(("Size", GLib.format_size(st.st_size)))
        rows.append(("Modified", datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")))
    except OSError:
        pass
    return rows + camera(path)


def set_wallpaper(path):
    background = Gio.Settings.new("org.cinnamon.desktop.background")
    source = Gio.SettingsSchemaSource.get_default()
    if source.lookup("org.cinnamon.desktop.background.slideshow", True):
        # a running slideshow would replace the chosen picture a moment later
        Gio.Settings.new("org.cinnamon.desktop.background.slideshow").set_boolean("slideshow-enabled", False)
    background.set_string("picture-uri", Gio.File.new_for_path(path).get_uri())
    if background.get_string("picture-options") == "none":
        background.set_string("picture-options", "zoom")
    Gio.Settings.sync()
