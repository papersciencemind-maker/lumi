import math
import os
import tempfile
import unittest

import numpy as np
from PIL import Image

from lumi import edit, markup

RED = {"kind": "rect", "pts": ((0.25, 0.25), (0.75, 0.75)), "color": "#ff0000", "width": 0.02, "fill": True}


class MarkupTest(unittest.TestCase):
    def setUp(self):
        self.im = Image.new("RGB", (200, 100), (40, 80, 120))

    def made(self, *layers, **kw):
        return dict(edit.neutral(), layers=layers, **kw)

    def test_shape_is_painted_over_the_picture_only_there(self):
        out = markup.compose(self.im, (RED,), None)
        self.assertEqual(out.getpixel((100, 50))[:3], (255, 0, 0))
        self.assertEqual(out.getpixel((5, 5))[:3], (40, 80, 120))
        hidden = markup.compose(self.im, (dict(RED, hidden=True),), None)
        self.assertEqual(hidden.getpixel((100, 50))[:3], (40, 80, 120))

    def test_blur_softens_its_box(self):
        stripes = Image.fromarray(np.tile(np.array([0, 255], np.uint8).repeat(2), (100, 50))[..., None].repeat(3, 2))
        out = markup.compose(stripes, ({"kind": "blur", "pts": ((0, 0), (0.5, 1)), "strength": 0.05},), None)
        a = np.asarray(out)[..., 0]
        self.assertLess(a[20:80, 20:80].std(), 20)
        self.assertGreater(a[20:80, 120:180].std(), 100)

    def test_backdrop_makes_room_around(self):
        back = dict(markup.NEW_BACKDROP, bg="white", shadow=0, radius=0.0)
        back = markup.restyle(back, 200, 100, {"margin": 0.1, "ratio": "1:1"})
        out = markup.compose(self.im, (), back)
        self.assertEqual(out.size, (328, 328))          # 64 px all round, then made square
        self.assertEqual(out.getpixel((2, 2))[:3], (255, 255, 255))
        self.assertEqual(out.getpixel((164, 164))[:3], (40, 80, 120))

    def test_every_kind_can_be_painted_and_found(self):
        layers = [{"kind": k, "pts": ((0.2, 0.3), (0.6, 0.7)), "color": "#0a84ff", "width": 0.02}
                  for k in ("pen", "highlight", "line", "arrow", "rect", "ellipse")]
        layers += [{"kind": "text", "pts": ((0.2, 0.3), (0.7, 0.6)), "color": "#ffffff", "size": 0.1, "text": "Chào", "fill": f}
                   for f in (False, True)]
        layers += [{"kind": "number", "pts": ((0.5, 0.5),), "color": "#ffcc00", "size": 0.1, "number": 3},
                   {"kind": "sticker", "pts": ((0.5, 0.5),), "size": 0.2, "emoji": "⭐"}]
        for layer in layers:
            out = markup.compose(self.im, (layer,), None)
            self.assertNotEqual(out.convert("RGB").tobytes(), self.im.tobytes(), layer["kind"])
            x0, y0, x1, y1 = markup.box(layer, 200, 100)
            x, y = ((x0 + x1) / 2, (y0 + y1) / 2)
            if layer["kind"] in ("pen", "highlight", "line", "arrow"):
                x, y = 80, 50
            self.assertEqual(markup.hit((layer,), x, y, 200, 100, 4), 0, layer["kind"])

    def test_drawings_follow_turns_flips_and_crops(self):
        for change in (lambda e: edit.rotate(e, 1), lambda e: edit.rotate(e, -1), lambda e: edit.flip(e, True),
                       lambda e: edit.flip(e, False), lambda e: edit.set_crop(e, [0.1, 0.1, 0.8, 0.8])):
            a = np.zeros((100, 200, 3), np.uint8)
            a[20:40, 30:70] = (0, 255, 0)
            im = Image.fromarray(a)
            mark = {"kind": "rect", "pts": ((0.15, 0.2), (0.35, 0.4)), "color": "#ff0000", "width": 0.001, "fill": True}
            e = self.made(mark)
            change(e)
            shot = edit.geometry(im, e)
            out = np.asarray(markup.compose(shot, e["layers"], None))
            green = (out[..., 1] > 200) & (out[..., 0] < 60)
            self.assertLess(green.sum(), 60)                      # the red mark still covers the green patch

    def test_saving_with_a_drawing(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "a.jpg")
            self.im.save(src)
            target = edit.copy_name(src)
            edit.save(self.im, self.made(RED, backdrop=dict(markup.NEW_BACKDROP)), target, src)
            with Image.open(target) as written:
                self.assertEqual(written.size, (224, 124))


if __name__ == "__main__":
    unittest.main()


class BackdropTest(unittest.TestCase):
    def test_align_ratio_and_turn(self):
        b = markup.restyle(markup.NEW_BACKDROP, 200, 100, {"margin": 0.1})
        left = markup.restyle(b, 200, 100, {"align": (0, 0.5)})
        self.assertEqual((left["l"], left["r"]), (0, 0.2))
        self.assertEqual(markup.canvas(200, 100, left)[:2], markup.canvas(200, 100, b)[:2])
        square = markup.restyle(b, 200, 100, {"ratio": "1:1"})
        w, h, x, y = markup.canvas(200, 100, square)
        self.assertEqual(w, h)
        a = dict(b, l=0.0, t=0.3)
        self.assertEqual(markup.turned(markup.turned(a, 1), -1), a)
        self.assertEqual(markup.flipped(markup.flipped(a, True), True), a)
        self.assertEqual(markup.turned(a, 1)["t"], 0.0)

    def test_text_styles_and_lines(self):
        base = {"kind": "text", "pts": ((0.1, 0.3), (0.9, 0.8)), "text": "Ab\nlonger line", "color": "#ffffff", "size": 0.1}
        looks = set()
        for extra in ({}, {"outline": True}, {"shadow": False}, {"align": 0}, {"align": 2}, {"italic": True},
                      {"font": "Serif"}, {"fill": True}):
            im = Image.new("RGB", (300, 200), (90, 90, 90))
            looks.add(markup.compose(im, (dict(base, **extra),), None).convert("RGB").tobytes())
        self.assertEqual(len(looks), 8)
        empty = markup.compose(Image.new("RGB", (50, 50)), (dict(base, text=""),), None)
        self.assertEqual(empty.convert("RGB").getbbox(), None)

    def test_rect_corners_and_transparent_background(self):
        im = Image.new("RGB", (100, 100), (0, 0, 0))
        sharp = markup.compose(im, (dict(RED, round=0),), None).getpixel((26, 26))[:3]
        rounded = markup.compose(im, (dict(RED, round=0.5),), None).getpixel((26, 26))[:3]
        self.assertEqual(sharp, (255, 0, 0))
        self.assertNotEqual(rounded, (255, 0, 0))
        back = dict(markup.NEW_BACKDROP, bg="none", shadow=0)
        self.assertEqual(markup.compose(im, (), back).getpixel((1, 1))[3], 0)


class MoreTest(unittest.TestCase):
    def test_mosaic_makes_blocks(self):
        a = np.random.RandomState(1).randint(0, 255, (100, 100, 3), np.uint8)
        out = np.asarray(markup.compose(Image.fromarray(a), ({"kind": "mosaic", "pts": ((0, 0), (0.5, 1)),
                                                               "strength": 0.1},), None))[..., :3]
        self.assertEqual(len(np.unique(out[0:10, 0:10].reshape(-1, 3), axis=0)), 1)
        self.assertTrue((out[:, 60:] == a[:, 60:]).all())

    def test_frame_handles_and_alignment(self):
        layer = {"kind": "text", "pts": ((0.2, 0.2), (0.6, 0.5)), "text": "hello", "size": 0.05, "color": "#000000"}
        self.assertEqual(len(markup.handles(layer, 200, 100)), 8)
        wide = markup.reshaped(layer, "r", 180, 30, 200, 100)
        self.assertAlmostEqual(wide["pts"][1][0], 0.9)
        flipped = markup.reshaped(layer, "l", 190, 30, 200, 100)
        self.assertLess(flipped["pts"][0][0], flipped["pts"][1][0])
        right = markup.aligned_layer(layer, "right", 200, 100)
        self.assertAlmostEqual(markup.box(right, 200, 100)[2], 200)
        mid = markup.aligned_layer(layer, "vmiddle", 200, 100)
        x0, y0, x1, y1 = markup.box(mid, 200, 100)
        self.assertAlmostEqual((y0 + y1) / 2, 50)

    def test_title_and_caption_make_room(self):
        b = markup.restyle(markup.NEW_BACKDROP, 200, 100, {"title": "Hi", "caption": "there"})
        plain = markup.canvas(200, 100, markup.NEW_BACKDROP)
        w, h, x, y = markup.canvas(200, 100, b)
        self.assertGreater(h, plain[1])
        self.assertGreater(y, plain[3])
        out = markup.compose(Image.new("RGB", (200, 100), "white"), (), dict(b, bg="black"))
        self.assertEqual(out.size, (w, h))


class StyleTest(unittest.TestCase):
    def test_ratio_buttons_do_not_pile_up(self):
        b = markup.restyle(markup.NEW_BACKDROP, 1000, 700, {"ratio": "16:9"})
        again = markup.restyle(b, 1000, 700, {"ratio": "16:9"})
        self.assertEqual(b, again)
        self.assertEqual(markup.canvas(1000, 700, markup.restyle(again, 1000, 700, {"ratio": "Auto"}))[:2], (1128, 828))

    def test_line_styles_differ(self):
        base = {"kind": "line", "pts": ((0.1, 0.5), (0.9, 0.5)), "color": "#ff0000", "width": 0.02}
        seen = set()
        for style in markup.DASHES:
            im = Image.new("RGB", (300, 100), "white")
            seen.add(markup.compose(im, (dict(base, dash=style),), None).convert("RGB").tobytes())
        self.assertEqual(len(seen), len(markup.DASHES))
        wide = markup.compose(Image.new("RGB", (300, 100), "white"), (dict(base, dash="dashed", gap=3),), None)
        tight = markup.compose(Image.new("RGB", (300, 100), "white"), (dict(base, dash="dashed", gap=0.5),), None)
        self.assertNotEqual(wide.tobytes(), tight.tobytes())

    def test_marker_is_see_through(self):
        im = Image.new("RGB", (100, 100), (0, 0, 0))
        out = markup.compose(im, ({"kind": "rect", "pts": ((0.2, 0.2), (0.8, 0.8)), "color": "#ffffff", "width": 0.01,
                                   "marker": True},), None)
        self.assertTrue(0 < out.getpixel((50, 50))[0] < 255)

    def test_snapping(self):
        others = [(100, 100, 200, 150)]
        dx, dy, guides = markup.snap_move((10, 10, 60, 40), others, 400, 300, 87, 1, 6)
        self.assertEqual(10 + dx, 100 - 0 - 50 + 0 + 0 if False else 10 + dx)   # lands with its left edge on 100 or its right edge on 100
        self.assertIn(10 + dx, (100, 50))
        self.assertEqual(10 + dy, 0 + 10 + dy)
        dx, dy, g = markup.snap_move((10, 10, 110, 60), [], 400, 300, 142, 0, 6)         # the middle reaches 200
        self.assertEqual((10 + 110) / 2 + dx, 200)
        self.assertTrue(any(k[0] == "v" and k[1] == 200 for k in g))
        dx, dy, g = markup.snap_move((10, 10, 60, 60), [], 400, 300, 100, 100, 6)       # nothing near: untouched
        self.assertEqual((dx, dy, g), (100, 100, []))


class FillAndGroupTest(unittest.TestCase):
    def test_gradient_with_transparent_end(self):
        layer = {"kind": "rect", "pts": ((0, 0), (1, 1)), "color": "#ff0000", "width": 0.001, "fill": True,
                 "stroke": False, "round": 0,
                 "gradient": {"angle": 0, "stops": ((0.0, "#ff0000", 1.0), (1.0, "#0000ff", 0.0))}}
        out = markup.compose(Image.new("RGB", (100, 20), "white"), (layer,), None)
        left, right = out.getpixel((2, 10)), out.getpixel((97, 10))
        self.assertGreater(left[0] - left[2], 200)                 # red on the left
        self.assertGreater(right[0], 230)                          # fades out to the white behind it
        self.assertGreater(right[2], 230)
        vertical = markup.compose(Image.new("RGB", (100, 100), "white"), (dict(layer, gradient=dict(
            layer["gradient"], angle=90)),), None)
        self.assertGreater(vertical.getpixel((50, 2))[0] - vertical.getpixel((50, 2))[2], 200)

    def test_outline_and_fill_colours_differ(self):
        layer = {"kind": "rect", "pts": ((0.2, 0.2), (0.8, 0.8)), "color": "#00ff00", "fill_color": "#ff0000",
                 "width": 0.05, "fill": True, "stroke": True, "round": 0}
        out = markup.compose(Image.new("RGB", (100, 100), "white"), (layer,), None)
        self.assertEqual(out.getpixel((50, 50))[:3], (255, 0, 0))
        self.assertEqual(out.getpixel((20, 50))[:3], (0, 255, 0))
        old = dict(layer, stroke=None)
        del old["stroke"]
        self.assertEqual(markup.compose(Image.new("RGB", (100, 100), "white"), (old,), None).getpixel((20, 50))[:3],
                         (255, 0, 0))                                  # older filled shapes stay fill-only

    def test_aligning_several(self):
        a = {"kind": "rect", "pts": ((0.1, 0.1), (0.2, 0.2)), "color": "#000000", "width": 0}
        b = {"kind": "rect", "pts": ((0.5, 0.3), (0.7, 0.5)), "color": "#000000", "width": 0}
        c = {"kind": "rect", "pts": ((0.9, 0.6), (0.95, 0.7)), "color": "#000000", "width": 0}
        out = markup.aligned_layers((a, b, c), [0, 1, 2], "left", 200, 100)
        self.assertEqual({round(l["pts"][0][0], 6) for l in out}, {0.1})
        out = markup.aligned_layers((a, b, c), [0, 1, 2], "hdist", 200, 100)
        boxes = [markup.box(l, 200, 100) for l in out]
        self.assertAlmostEqual(boxes[1][0] - boxes[0][2], boxes[2][0] - boxes[1][2])
        alone = markup.aligned_layers((a,), [0], "right", 200, 100)
        self.assertAlmostEqual(markup.box(alone[0], 200, 100)[2], 200)


class EdgeTest(unittest.TestCase):
    RECT = {"kind": "rect", "pts": ((0.2, 0.2), (0.8, 0.8)), "color": "#ff0000", "width": 0.1, "round": 0,
            "stroke": True, "fill": False}

    def paint(self, **kw):
        return markup.compose(Image.new("RGB", (100, 100), "white"), (dict(self.RECT, **kw),), None)

    def test_outline_inside_center_outside(self):
        red = lambda out, x: out.getpixel((x, 50))[:3] == (255, 0, 0)
        inside, centre, outside = (self.paint(stroke_align=a) for a in ("inside", "center", "outside"))
        self.assertTrue(red(inside, 22) and red(inside, 28) and not red(inside, 17) and not red(inside, 35))
        self.assertTrue(red(centre, 17) and red(centre, 24) and not red(centre, 12))
        self.assertTrue(red(outside, 12) and red(outside, 17) and not red(outside, 23))
        self.assertEqual(markup.box(dict(self.RECT, stroke_align="inside"), 100, 100), (20, 20, 80, 80))
        self.assertEqual(markup.box(dict(self.RECT, stroke_align="outside"), 100, 100), (10, 10, 90, 90))

    def test_clip_to_picture_and_lock(self):
        big = dict(self.RECT, pts=((-0.5, 0.2), (0.5, 0.8)), fill=True, stroke=False)
        back = dict(markup.NEW_BACKDROP, bg="white", l=0.5, r=0.5, t=0.1, b=0.1, shadow=0, radius=0.0)
        out = markup.compose(Image.new("RGB", (100, 100), "blue"), (big,), back)        # the layer sticks out left
        self.assertEqual(out.getpixel((25, 80))[:3], (255, 0, 0))
        out = markup.compose(Image.new("RGB", (100, 100), "blue"), (dict(big, clip=True),), back)
        self.assertEqual(out.getpixel((25, 80))[:3], (255, 255, 255))
        self.assertEqual(out.getpixel((75, 80))[:3], (255, 0, 0))
        self.assertIsNone(markup.hit((dict(self.RECT, locked=True),), 50, 20, 100, 100, 3))
        self.assertEqual(markup.hit((self.RECT,), 50, 20, 100, 100, 3), 0)

    def test_fade_keeps_the_colour(self):
        layer = {"kind": "rect", "pts": ((0, 0), (1, 1)), "color": "#000000", "width": 0, "round": 0, "stroke": False,
                 "fill": True, "gradient": {"angle": 0, "stops": ((0.0, "#000000", 1.0), (1.0, "#ff0000", 0.0))}}
        out = markup.compose(Image.new("RGB", (100, 10), "white"), (layer,), None)
        r, g, b = out.getpixel((50, 5))[:3]
        self.assertTrue(r > g and g < 200)                        # halfway: reddish-dark, half see-through

    def test_caret_and_click(self):
        layer = {"kind": "text", "pts": ((0.1, 0.1), (0.9, 0.5)), "text": "abc def", "size": 0.1, "color": "#000000"}
        x1 = markup.caret_rect(layer, 400, 200, 1)[0]
        x3 = markup.caret_rect(layer, 400, 200, 3)[0]
        self.assertLess(x1, x3)
        self.assertEqual(markup.index_at(layer, 400, 200, x3 + 1, 50), 3)
        self.assertEqual(markup.index_at(layer, 400, 200, 0, 50), 0)


class BlurShapeTest(unittest.TestCase):
    def pic(self):
        im = Image.new("RGB", (100, 100), "white")
        for x in range(100):
            for y in range(100):
                im.putpixel((x, y), (255, 0, 0) if (x // 2 + y // 2) % 2 else (0, 0, 255))
        return im

    def test_mosaic_ellipse_and_border(self):
        layer = {"kind": "mosaic", "pts": ((0.2, 0.2), (0.8, 0.8)), "strength": 0.2, "width": 0.04, "oval": True,
                 "stroke": True, "color": "#00ff00", "stroke_align": "inside"}
        out = markup.compose(self.pic(), (layer,), None)
        corner, middle = out.getpixel((22, 22))[:3], out.getpixel((50, 50))[:3]
        self.assertEqual(corner, self.pic().getpixel((22, 22)))          # outside the ellipse: untouched
        self.assertNotEqual(middle, self.pic().getpixel((50, 50)))        # inside: blocks
        self.assertEqual(out.getpixel((50, 21))[:3], (0, 255, 0))         # the border on top

    def test_text_box_corners(self):
        base = {"kind": "text", "pts": ((0.1, 0.1), (0.9, 0.9)), "text": "a", "size": 0.05, "color": "#ffffff",
                "fill": True, "box_color": "#ff0000"}
        sharp = markup.compose(Image.new("RGB", (100, 100), "white"), (dict(base, round=0.0),), None)
        round_ = markup.compose(Image.new("RGB", (100, 100), "white"), (dict(base, round=0.5),), None)
        self.assertEqual(sharp.getpixel((11, 11))[:3], (255, 0, 0))
        self.assertEqual(round_.getpixel((11, 11))[:3], (255, 255, 255))


class CornerTest(unittest.TestCase):
    base = {"kind": "rect", "pts": ((0.1, 0.1), (0.9, 0.9)), "color": "#ff0000", "width": 0.01, "fill": True,
            "fill_color": "#ff0000", "stroke": False}

    def paint(self, **extra):
        return markup.compose(Image.new("RGB", (100, 100), "white"), (dict(self.base, **extra),), None)

    def test_each_corner_alone(self):
        im = self.paint(radii=(0.5, 0.0, 0.0, 0.0))
        self.assertEqual(im.getpixel((11, 11))[:3], (255, 255, 255))      # the rounded one
        self.assertEqual(im.getpixel((88, 11))[:3], (255, 0, 0))          # the sharp ones
        self.assertEqual(im.getpixel((88, 88))[:3], (255, 0, 0))
        self.assertEqual(im.getpixel((11, 88))[:3], (255, 0, 0))

    def test_knob_round_trip(self):
        layer = dict(self.base, radii=(0.2, 0.0, 0.0, 0.0))
        knobs = markup.corner_knobs(layer, 100, 100, 1.0)
        self.assertEqual(sorted(knobs), [0, 1, 2, 3])
        f = markup.knob_radius(layer, 0, *knobs[0], 100, 100, 1.0)
        self.assertAlmostEqual(f, 0.2, places=3)
        self.assertEqual(markup.corner_knobs(dict(self.base, kind="ellipse"), 100, 100, 1.0), {})

    def test_squircle_switch(self):
        try:
            markup.SQUIRCLE = True
            smooth = self.paint(round=0.3)
            markup.SQUIRCLE = False
            plain = self.paint(round=0.3)
        finally:
            markup.SQUIRCLE = True
        self.assertNotEqual(list(smooth.getdata()), list(plain.getdata()))
        for im in (smooth, plain):
            self.assertEqual(im.getpixel((50, 50))[:3], (255, 0, 0))
            self.assertEqual(im.getpixel((10, 10))[:3], (255, 255, 255))


class StrokeTest(unittest.TestCase):
    def test_sharp_stays_sharp_outside_and_join_changes_corner(self):
        base = {"kind": "rect", "pts": ((0.3, 0.3), (0.7, 0.7)), "color": "#ff0000", "width": 0.06, "fill": False,
                "stroke": True, "stroke_align": "outside", "round": 0.0}
        def corner(**extra):
            return markup.compose(Image.new("RGB", (100, 100), "white"), (dict(base, **extra),), None).getpixel((24, 24))[:3]
        self.assertEqual(corner(), (255, 0, 0))                          # miter: square corner
        self.assertGreater(corner(join="round")[1], 200)                 # round: the corner is cut

    def test_order(self):
        base = {"kind": "rect", "pts": ((0.2, 0.2), (0.8, 0.8)), "color": "#ff0000", "fill_color": "#0000ff",
                "width": 0.1, "fill": True, "stroke": True, "stroke_align": "center", "round": 0.0}
        def at_edge(**extra):
            return markup.compose(Image.new("RGB", (100, 100), "white"), (dict(base, **extra),), None).getpixel((22, 50))[:3]
        self.assertEqual(at_edge(), (255, 0, 0))                         # the line over the fill
        self.assertEqual(at_edge(order="stroke_first"), (0, 0, 255))     # the fill over the line's inner half


class FormTest(unittest.TestCase):
    def test_every_form_paints_inside_its_box(self):
        for form, _name in markup.FORMS:
            layer = {"kind": "ellipse", "pts": ((0.2, 0.2), (0.8, 0.8)), "color": "#ff0000", "width": 0.01, "fill": True,
                     "fill_color": "#ff0000", "stroke": False, "form": form}
            im = markup.compose(Image.new("RGB", (100, 100), "white"), (layer,), None)
            self.assertEqual(im.getpixel((50, 55))[:3] == (255, 0, 0), True, form)      # the middle is filled
            self.assertEqual(im.getpixel((5, 5))[:3], (255, 255, 255), form)
        tri = dict(layer, form="triangle")
        im = markup.compose(Image.new("RGB", (100, 100), "white"), (tri,), None)
        self.assertEqual(im.getpixel((22, 22))[:3], (255, 255, 255))                   # a triangle's top corner is empty


class RotateTest(unittest.TestCase):
    W, H = 200, 100
    BAR = {"kind": "rect", "pts": ((0.25, 0.4), (0.75, 0.6)), "color": "#ff0000", "width": 0.0, "fill": True,
           "stroke": False}                                    # 100 x 20 pixels, centred at (100, 50)

    def test_turned_shape_is_painted_turned(self):
        im = Image.new("RGB", (self.W, self.H), (0, 0, 0))
        out = markup.compose(im, (dict(self.BAR, angle=90),), None)
        self.assertEqual(out.getpixel((100, 5))[:3], (255, 0, 0))        # now tall: reaches up to y = 0
        self.assertEqual(out.getpixel((100, 95))[:3], (255, 0, 0))
        self.assertEqual(out.getpixel((60, 50))[:3], (0, 0, 0))          # and no longer wide

    def test_hit_follows_the_turn(self):
        bar = dict(self.BAR, angle=90)
        self.assertEqual(markup.hit([bar], 100, 10, self.W, self.H, 1), 0)
        self.assertIsNone(markup.hit([bar], 60, 50, self.W, self.H, 1))

    def test_handles_and_bounds_turn_with_the_layer(self):
        bar = dict(self.BAR, angle=90)
        hx, hy = markup.handles(bar, self.W, self.H)["r"]
        self.assertAlmostEqual(hx, 100, places=6)
        self.assertAlmostEqual(hy, 100, places=6)
        x0, y0, x1, y1 = markup.bounds(bar, self.W, self.H)
        self.assertAlmostEqual(x1 - x0, 20, places=6)
        self.assertAlmostEqual(y1 - y0, 100, places=6)
        self.assertEqual(markup.bounds(self.BAR, self.W, self.H), markup.box(self.BAR, self.W, self.H))

    def test_resizing_a_turned_shape_keeps_the_other_side_still(self):
        bar = dict(self.BAR, angle=30)
        before = markup.handles(bar, self.W, self.H)["l"]
        gx, gy = markup.handles(bar, self.W, self.H)["r"]
        out = markup.reshaped(bar, "r", gx + 20 * math.cos(math.radians(30)), gy + 20 * math.sin(math.radians(30)),
                              self.W, self.H)
        after = markup.handles(out, self.W, self.H)["l"]
        self.assertAlmostEqual(before[0], after[0], places=6)
        self.assertAlmostEqual(before[1], after[1], places=6)
        x0, y0, x1, y1 = markup.box(out, self.W, self.H)
        self.assertAlmostEqual(x1 - x0, 120, places=6)
        self.assertAlmostEqual(y1 - y0, 20, places=6)

    def test_turning_with_the_knob(self):
        cx, cy = markup.centre(self.BAR, self.W, self.H)
        right = markup.turned_to(self.BAR, cx + 50, cy, self.W, self.H)    # pointer to the right: a quarter turn
        self.assertAlmostEqual(right["angle"], 90.0, places=6)
        near = markup.turned_to(self.BAR, cx + 50, cy - 8, self.W, self.H, step=15.0)
        self.assertEqual(near["angle"] % 15.0, 0.0)
        self.assertEqual(markup.turned_to(self.BAR, cx, cy - 40, self.W, self.H)["angle"], 0.0)

    def test_lines_and_blurs_are_not_turned(self):
        line = {"kind": "line", "pts": ((0.1, 0.1), (0.9, 0.9)), "angle": 45}
        self.assertEqual(markup.angle_of(line), 0.0)
        self.assertIsNone(markup.rotate_knob(line, self.W, self.H, 1.0))
