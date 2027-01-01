"""Colour codes, and the colours used last: shared with GlassDeck, WaveDock and MacMint Settings (their colorpick.py
keeps them in the same file; it cannot be imported here, as it needs GTK 3)."""
import json
import os
import re

KEEP = 8


def parse(text, short=True):
    """What was typed or pasted as "#rrggbb", or None. short: also #rgb, not meant on the way to six digits."""
    text = text.strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", text)
    if m:
        return "#" + m.group(1).lower()
    m = re.fullmatch(r"#?([0-9a-fA-F]{3})", text)
    if m and short:
        return "#" + "".join(c * 2 for c in m.group(1).lower())
    return None


def _store():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "macmint-colors.json")


def recent():
    try:
        with open(_store()) as f:
            found = [parse(c) for c in json.load(f) if isinstance(c, str)]
    except (OSError, ValueError, TypeError):
        return []
    return [c for c in found if c][:KEEP]


def remember(colour):
    colour = parse(colour)
    old = recent()
    if not colour or old[:1] == [colour]:
        return
    path = _store()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w") as f:
            json.dump(([colour] + [c for c in old if c != colour])[:KEEP], f)
        os.replace(path + ".new", path)
    except OSError:
        pass
