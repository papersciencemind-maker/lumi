"""Bring the window to the workspace you are on (the GTK 4 version of window.stick(); window.unstick())."""
import ctypes
import ctypes.util


class _Msg(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
                ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]


class _Event(ctypes.Union):
    _fields_ = [("msg", _Msg), ("pad", ctypes.c_long * 24)]


def _xid(window):
    try:
        import gi
        gi.require_version("GdkX11", "4.0")
        from gi.repository import GdkX11
        surface = window.get_surface()
        return surface.get_xid() if isinstance(surface, GdkX11.X11Surface) else None
    except Exception:
        return None


def to_this_workspace(window):
    """Make the window sticky and then not sticky, so a window left on another workspace comes here."""
    xid = _xid(window)
    lib = ctypes.util.find_library("X11")
    if not xid or not lib:
        return
    x = ctypes.CDLL(lib)
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    d = x.XOpenDisplay(None)
    if not d:
        return
    try:
        state = x.XInternAtom(d, b"_NET_WM_STATE", 0)
        sticky = x.XInternAtom(d, b"_NET_WM_STATE_STICKY", 0)
        root = x.XDefaultRootWindow(d)
        for action in (1, 0):             # add, then remove
            e = _Event()
            e.msg.type = 33               # ClientMessage
            e.msg.display = d
            e.msg.window = xid
            e.msg.message_type = state
            e.msg.format = 32
            e.msg.data[0], e.msg.data[1], e.msg.data[2], e.msg.data[3] = action, sticky, 0, 1
            x.XSendEvent(d, root, 0, (1 << 20) | (1 << 19), ctypes.byref(e))   # SubstructureRedirect | Notify
        x.XSync(d, 0)
    finally:
        x.XCloseDisplay(d)
