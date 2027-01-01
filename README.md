# Lumi

☕ Support my work: https://ko-fi.com/jimmakearts

A smooth picture viewer for Linux Mint Cinnamon, made to sit beside MacMint. The graphics card
does the zooming and panning (GTK 4).

| | |
|---|---|
| Next / previous picture | ← → , Page Up / Page Down, Backspace, Home, End |
| Zoom | mouse wheel, pinch, + − ; 0 fit, 1 actual size, double-click |
| Move a zoomed picture | drag, or two fingers on a touchpad |
| Full screen | F or F11 |
| Rotate the view (the file is not changed) | R |
| Show / hide the thumbnails | T, or the arrow at the bottom right |
| Menu: fit, 100 %, copy, show in folder, set as wallpaper, Open with, details, Trash | right click |
| File details / Edit / Mark up / Move to Trash | I / E / M / Delete |
| Open | Ctrl+O, or drop a file on the window |
| Close | Esc (leaves full screen first), Ctrl+W, Ctrl+Q |

Every launch opens its own window, on the workspace you are on, so each workspace can have its own pictures.

## Languages

English, Tiếng Việt, 日本語, 中文, 한국어. Lumi follows the language chosen in MacMint Settings (`~/.config/macmint/language`), or the system language when MacMint has not set one. The texts are in `lumi/strings.txt`, in the same format as MacMint's.

## Editing

Press E (or the pencil). Light (with whites and blacks), colour, effects (texture, clarity, vignette, grain), crop, straighten, turn and flip, shown as you drag. The file is
never changed: **Save copy** (Ctrl+S) writes `name-edited.jpg` beside it. While cropping you can zoom with the wheel, the **+** / **−** buttons or a pinch, and drag outside the frame to move the picture. While marking up or editing (also while cropping), hold **Space** and drag to move the canvas (as in Photoshop); in the plain viewer Space does nothing (use the arrow keys). Hold **B** to see the original, or press **Y** for side by side.
Double-click a slider to reset it; drag the panel's left edge to resize it.
Tick **Advanced editing** for the histogram, the tone curve (all, red, green, blue) and HSL.

## Mark up

Press M (or the marker button). The toolbar is at the top: pointer, draw, highlight, line, arrow, rectangle,
circle, numbered marker, text (drag a frame), blur, mosaic, sticker, background, undo / redo. Text and layers get
align buttons next to them. Everything drawn is a layer: move it, drag its handles to resize, recolour, change its
opacity, hide, reorder or delete it. **Hold Ctrl with any tool** to grab layers (or the picture, when there is a
background) without switching to the pointer. Ctrl+Z / Ctrl+Shift+Z undo and redo; arrow keys nudge the chosen
layer, Ctrl + arrows nudge the picture inside its background.

Shapes can be solid, dashed, dotted, dash-dot, or made of hearts or stars (with adjustable spacing), and any of them
can be turned into a see-through highlighter. Dragged layers snap to the picture's edges and middle, to other layers
and to equal gaps (toggle the snap button; hold Shift to move freely).

Rectangles and circles can have a fill (one colour or a gradient with any number of colours, each with its own
opacity, at any angle) and an outline with its own colour. Shift + click, or Shift + drag a frame, or Ctrl+A chooses
several layers: they move together and can be aligned to each other or spread evenly.

Outlines sit inside, on or outside the edge (inside by default, so a shape snapped to the picture edge stays in it).
Fill, outline, text, text box and text border each have a colour button (palette, a field to drag in, hex box with a copy button, recent colours shared with MacMint, WaveDock and GlassDeck);
gradient colours also have opacity, plus presets. "Only show inside the picture" keeps a layer off the background.
Blur and mosaic can be a rounded rectangle or an ellipse, with an outline of their own; a text box (with Box or Border on) has adjustable corners.
Every colour button has an eyedropper that takes a colour from anywhere on the screen (Esc cancels). Holding Ctrl shows the handles of the chosen layer (and outlines the one under the pointer), changes the cursor to move or resize arrows, and drags any layer with the usual snap guides.
Rectangles, ellipses (and the shapes of the shape tool) and stickers can be turned: drag the round button above the top edge of the chosen shape; hold **Ctrl** to turn in steps of 15°, as in Illustrator. Its handles then follow the turn, and Align and snap guides use the turned outline. Every rectangle, blur, mosaic and boxed text has an orange round button in each corner: drag one to round that corner alone (plain round arcs). The **Corners** slider sets all four at once; Outline settings work like Inkscape's: **Join** (miter, round, bevel), **Cap** (butt, round, square) and **Order** (fill or line first). The shape tool (star icon) draws a star, triangle, diamond, pentagon, hexagon, heart, arrow or cross; the Shape list changes a chosen one. Draw a rectangle or ellipse, then set **Effect** to Blur or Mosaic (and back to None) in the Style list. While a blur or mosaic is being adjusted or dragged it shows as a plain tinted shape, and turns into the real effect when you stop. Drag a layer row in the list to reorder layers. Fonts apply as soon as you pick them (click or arrow keys). **Squircle corners** switches the background, the picture and every shape between smooth squircle corners (default) and ordinary round ones.
Hold Ctrl while drawing for a square, a circle, or a line at a multiple of 45°. Every slider's number can be typed.
Layers can be locked (they can't be picked or dragged on the picture) and renamed (double-click the name).
Text is typed right on the picture, with a caret and input methods (Enter finishes, Shift+Enter is a new line).

**Background** (same set as GlassDeck's snip editor, plus your own pictures and folders): colours, plain, any colour,
transparent; size and shape of the background, margins, picture position, rounded corners, shadow, title and
caption. Drag the edges of the background on the image, or drag the picture inside it. The panel can be folded
without turning the background off.

The original file is never changed: **Save copy** writes the picture with its drawings. Put your own stickers in
`Pictures/Lumi Stickers`. Layers last while Lumi is open, until you save a copy.

Edit mode also has **Sharpen** and **Denoise**.
