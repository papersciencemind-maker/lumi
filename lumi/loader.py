"""Decoding off the main thread, keeping the neighbours of the current picture ready."""
import collections
import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib

from .model import is_image

THUMB = 72
THUMB_DIR = os.path.join(GLib.get_user_cache_dir(), "lumi", "thumbs")
KEEP = 5                       # decoded pictures held in memory
KEEP_BYTES = 600 * 1024 * 1024


def texture_from(pixbuf):
    fmt = Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(pixbuf.get_width(), pixbuf.get_height(), fmt,
                                 pixbuf.read_pixel_bytes(), pixbuf.get_rowstride())


class Picture:
    def __init__(self, path, texture, animation=None):
        self.path, self.texture, self.animation = path, texture, animation
        self.width, self.height = texture.get_width(), texture.get_height()


def decode(path):
    if path.lower().endswith((".gif", ".webp")):
        anim = GdkPixbuf.PixbufAnimation.new_from_file(path)
        if not anim.is_static_image():
            return Picture(path, texture_from(anim.get_static_image()), anim)
    pb = GdkPixbuf.Pixbuf.new_from_file(path)
    return Picture(path, texture_from(pb.apply_embedded_orientation() or pb))


def pixels(path):
    """The picture as a Pillow image, upright; used for editing and saving."""
    from PIL import Image
    pb = GdkPixbuf.Pixbuf.new_from_file(path)
    pb = pb.apply_embedded_orientation() or pb
    mode = "RGBA" if pb.get_has_alpha() else "RGB"
    data = pb.read_pixel_bytes().get_data()
    need = pb.get_rowstride() * pb.get_height()
    if len(data) < need:                       # the last row is not padded
        data += bytes(need - len(data))
    return Image.frombytes(mode, (pb.get_width(), pb.get_height()), data, "raw", mode, pb.get_rowstride())


def texture_from_image(im):
    fmt = Gdk.MemoryFormat.R8G8B8A8 if im.mode == "RGBA" else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(im.width, im.height, fmt, GLib.Bytes.new(im.tobytes()), im.width * len(im.mode))


class Loader:
    """get(path, done): done(path, Picture or None, error text) runs on the main thread."""

    def __init__(self):
        self.cache = collections.OrderedDict()
        self.waiting = {}                       # path -> callbacks
        self.wanted = set()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.thumbs = ThreadPoolExecutor(max_workers=2)

    def get(self, path, done=None):
        if path in self.cache:
            self.cache.move_to_end(path)
            if done:
                done(path, self.cache[path], None)
            return
        if path in self.waiting:
            if done:
                self.waiting[path].append(done)
            return
        self.waiting[path] = [done] if done else []
        self.pool.submit(self._work, path)

    def want(self, paths):
        """Jobs for pictures already flicked past are dropped."""
        with self.lock:
            self.wanted = set(paths)

    def _work(self, path):
        with self.lock:
            skip = path not in self.wanted
        picture = error = None
        if not skip:
            try:
                picture = decode(path)
            except Exception as e:              # a broken file must not stop the viewer
                error = str(e)
        GLib.idle_add(self._finish, path, picture, error, skip)

    def _finish(self, path, picture, error, skipped):
        callbacks = self.waiting.pop(path, [])
        if skipped:
            with self.lock:
                again = path in self.wanted     # asked for once more while the job sat in the queue
            if again:
                self.waiting[path] = callbacks
                self.pool.submit(self._work, path)
            return False
        if picture:
            self.cache[path] = picture
            while len(self.cache) > 1 and (len(self.cache) > KEEP or self._bytes() > KEEP_BYTES):
                self.cache.popitem(last=False)
        for done in callbacks:
            done(path, picture, error)
        return False

    def _bytes(self):
        return sum(p.width * p.height * 4 for p in self.cache.values())

    def forget(self, path):
        self.cache.pop(path, None)

    # thumbnails for the strip at the bottom
    def thumb(self, path, done):
        self.thumbs.submit(self._thumb, path, done)

    def _thumb(self, path, done):
        try:
            if not is_image(path):
                return
            st = os.stat(path)
            key = hashlib.sha1(f"{path}\0{st.st_mtime_ns}\0{st.st_size}".encode("utf-8", "surrogateescape")).hexdigest()
            cached = os.path.join(THUMB_DIR, key + ".png")
            if os.path.exists(cached):
                pb = GdkPixbuf.Pixbuf.new_from_file(cached)
            else:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, THUMB * 2, THUMB * 2, True)
                pb = pb.apply_embedded_orientation() or pb
                os.makedirs(THUMB_DIR, exist_ok=True)
                pb.savev(cached, "png", [], [])
            GLib.idle_add(done, path, texture_from(pb))
        except Exception:
            pass                                # the strip shows an empty tile
