"""Short explanations for the panel's controls, found by the text on them (so they follow the labels)."""
from gi.repository import Gtk

from .i18n import english

TIPS = {
    # Light
    "Exposure": "Makes the whole picture lighter or darker.",
    "Contrast": "Pushes lights and darks apart (more) or together (less).",
    "Highlights": "Brings back detail in the brightest parts, or makes them brighter.",
    "Shadows": "Opens up the dark parts, or deepens them.",
    "Whites": "Moves the very brightest point of the picture.",
    "Blacks": "Moves the very darkest point of the picture.",
    # Colour
    "Temperature": "Cooler (blue) to warmer (yellow).",
    "Tint": "Shifts the colours between green and magenta.",
    "Vibrance": "Boosts dull colours and leaves strong ones alone.",
    "Saturation": "How strong all the colours are.",
    # Effects
    "Texture": "Brings out or smooths fine detail such as skin and fabric.",
    "Clarity": "Adds or removes punch in the middle tones.",
    "Vignette": "Darkens (or lightens) the corners.",
    "Grain": "Adds film grain.",
    "Sharpen": "Makes edges crisper.",
    "Denoise": "Smooths out speckles, as from a dark photo.",
    # Advanced, crop
    "Advanced editing": "Shows the histogram, the tone curve and HSL.",
    "Hue": "Changes the colour of this band of tones.",
    "Luminance": "Makes this band of colours lighter or darker.",
    "Straighten": "Tilts the picture to level the horizon.",
    "Crop": "Drag the frame on the picture to cut it down.",
    "Save as…": "Save the picture under a name and place you choose.",
    # Mark up
    "Text": "Colour of the text.",
    "Box behind the text": "Puts a coloured box behind the text.",
    "Border": "Draws a border around the text box.",
    "Shadow": "Adds a soft shadow.",
    "Line": "The style of the line: solid, dashed, dotted, hearts or stars.",
    "Spacing": "The gap between dashes, dots, hearts or stars.",
    "Highlighter (see-through, wide)": "Draws like a marker pen: wide and see-through.",
    "Thickness": "How thick the line is.",
    "Shape": "The form of the shape.",
    "Corners  (sharp ↔ round)": "Rounds all four corners at once. Drag an orange dot to round one corner.",
    "Opacity": "How see-through the layer is.",
    "Only show inside the picture": "Cuts the layer off where it goes past the picture.",
    "Size": "How big the sticker, number or text is.",
    "Blur strength": "How strong the blur or mosaic is.",
    "Outline": "Draws a line around the shape.",
    "Outline sits": "Whether the outline is inside, on, or outside the shape's edge.",
    "Fill": "Fills the shape with a colour.",
    "Fill with": "One colour, or a gradient.",
    "Same colour as the outline": "Uses the outline colour for the fill too.",
    "This colour": "The colour of the chosen handle on the gradient bar.",
    "Position": "Where the chosen colour sits along the gradient.",
    "Direction (0° → right, 90° ↓)": "The angle the gradient runs at.",
    "Background": "Puts the picture on a background with margins, rounded corners and a shadow.",
    "Rounded corners": "Rounds the corners of the picture.",
    "Picture corners": "How round the picture's corners are.",
    "Shadow size": "How far the shadow spreads.",
    "Shadow opacity": "How dark the shadow is.",
    "Background corners": "How round the background's corners are.",
    "Margin left and right": "Space between the picture and the background's left and right edges.",
    "Margin above and below": "Space between the picture and the background's top and bottom edges.",
    "Background dimension": "The shape of the background: fit around the picture, or a set ratio.",
    "Picture position": "Where the picture sits inside the background.",
    "Title": "A line of text above the picture.",
    "Caption": "A line of text below the picture.",
    "Plain": "Colours without a pattern.",
}


def tip_for(label):
    return TIPS.get(english(label.strip())) if label else None


def explain(root):
    """Give every control in `root` that has none a tooltip from TIPS (a label also lends it to its row)."""
    def walk(w):
        child = w.get_first_child()
        while child:
            walk(child)
            child = child.get_next_sibling()
        text = None
        if isinstance(w, Gtk.Label):
            text = w.get_label()
        elif isinstance(w, (Gtk.CheckButton, Gtk.ToggleButton, Gtk.Button)):
            text = w.get_label()
        tip = tip_for(text)
        if not tip:
            return
        if not w.get_tooltip_text():
            w.set_tooltip_text(tip)
        parent = w.get_parent()
        if isinstance(w, Gtk.Label) and isinstance(parent, (Gtk.Box, Gtk.Grid)) and not parent.get_tooltip_text() \
                and not isinstance(parent.get_parent(), Gtk.Scale):
            if isinstance(parent, Gtk.Box):
                parent.set_tooltip_text(tip)
    walk(root)
