import os
import tempfile
import unittest

import numpy as np
from PIL import Image

from lumi import edit, model


def made(**kw):
    return dict(edit.neutral(), **kw)


class EditTest(unittest.TestCase):
    def setUp(self):
        a = np.zeros((40, 60, 3), np.uint8)
        a[:, :30] = (200, 80, 60)
        a[:, 30:] = (40, 120, 180)
        self.im = Image.fromarray(a)

    def px(self, out, x, y):
        return out.getpixel((x, y))

    def test_neutral_changes_nothing(self):
        self.assertEqual(edit.render(self.im, edit.neutral()).tobytes(), self.im.tobytes())

    def test_light_and_colour(self):
        self.assertGreater(self.px(edit.render(self.im, made(exposure=50)), 5, 5)[0], 200)
        self.assertLess(self.px(edit.render(self.im, made(exposure=-50)), 5, 5)[0], 200)
        grey = self.px(edit.render(self.im, made(saturation=-100)), 5, 5)
        self.assertLessEqual(max(grey) - min(grey), 1)
        warm = self.px(edit.render(self.im, made(temperature=60)), 5, 5)
        self.assertGreater(warm[0], 200)
        self.assertLess(warm[2], 60)

    def test_geometry(self):
        turned = edit.render(self.im, made(quarter=1))
        self.assertEqual(turned.size, (40, 60))
        self.assertEqual(self.px(turned, 5, 5), (200, 80, 60))       # the left side is now on top
        self.assertEqual(self.px(edit.render(self.im, made(flip_h=True)), 5, 5), (40, 120, 180))
        e = made(crop=[0.5, 0.0, 0.5, 0.5])
        self.assertEqual(edit.render(self.im, e).size, (30, 20))
        self.assertEqual(edit.output_size(60, 40, e), (30, 20))
        e = made(angle=10.0)
        self.assertEqual(edit.render(self.im, e).size, edit.output_size(60, 40, e))

    def test_turn_and_flip_what_is_seen(self):
        for first in ("", "r", "l", "rr"):
            for then in ("h", "v", "r", "l"):
                e = made(crop=[0.1, 0.2, 0.5, 0.3])
                for c in first:
                    edit.rotate(e, 1 if c == "r" else -1)
                before = edit.render(self.im, e)
                if then in "rl":
                    edit.rotate(e, 1 if then == "r" else -1)
                    want = before.transpose(Image.Transpose.ROTATE_270 if then == "r" else Image.Transpose.ROTATE_90)
                else:
                    edit.flip(e, then == "h")
                    want = before.transpose(Image.Transpose.FLIP_LEFT_RIGHT if then == "h"
                                            else Image.Transpose.FLIP_TOP_BOTTOM)
                after = edit.render(self.im, e)
                self.assertEqual((after.size, after.tobytes()), (want.size, want.tobytes()), (first, then))

    def test_save_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "a.jpg")
            self.im.save(src)
            first = edit.copy_name(src)
            edit.save(self.im, made(quarter=1), first, src)
            with Image.open(first) as written:
                self.assertEqual(written.size, (40, 60))
            self.assertTrue(edit.copy_name(src).endswith("a-edited-2.jpg"))
            self.assertTrue(edit.copy_name(os.path.join(d, "x.gif")).endswith("x-edited.png"))

    def test_curve(self):
        line = edit.curve_values([(0, 0), (1, 1)], np.array([0.0, 0.3, 1.0]))
        np.testing.assert_allclose(line, [0.0, 0.3, 1.0])
        y = edit.curve_values([(0, 0), (0.25, 0.6), (0.3, 0.62), (1, 1)], np.linspace(0, 1, 200))
        self.assertTrue(np.all(np.diff(y) >= -1e-9))          # never turns back
        out = edit.render(self.im, made(curve={"rgb": [(0, 0), (0.5, 0.75), (1, 1)]}))
        self.assertGreater(self.px(out, 45, 5)[1], 120)
        red = edit.render(self.im, made(curve={"r": [(0, 0), (1, 0.5)]}))
        self.assertEqual(self.px(red, 5, 5)[1], 80)
        self.assertLess(self.px(red, 5, 5)[0], 110)

    def test_hsl_touches_only_its_band(self):
        out = edit.render(self.im, made(hsl={"red": (0, -100, 0)}))
        left, right = self.px(out, 5, 5), self.px(out, 45, 5)
        self.assertLess(max(left) - min(left), 45)            # the reddish half went grey
        for a, b in zip(right, (40, 120, 180)):               # the blue half stayed
            self.assertLess(abs(a - b), 4)
        self.assertEqual(edit.neutral()["hsl"], {})

    def test_points(self):
        pts, i = model.add_point(edit.STRAIGHT, 0.5, 0.7)
        self.assertEqual((len(pts), i), (3, 1))
        self.assertEqual(model.move_point(pts, 1, 2.0, -1.0)[1], (0.98, 0.0))
        self.assertEqual(len(model.remove_point(pts, 0)), 3)
        self.assertEqual(len(model.remove_point(pts, 1)), 2)

    def test_crop_frame(self):
        r = model.centred_crop(1.0, 600, 400)
        self.assertAlmostEqual(r[2] * 600, r[3] * 400)
        r = model.move_crop(r, "br", -0.2, 0, k=r[2] / r[3])
        self.assertAlmostEqual(r[2] * 600, r[3] * 400)
        self.assertEqual(model.move_crop([0.5, 0.5, 0.5, 0.5], "move", 1, 1), [0.5, 0.5, 0.5, 0.5])


if __name__ == "__main__":
    unittest.main()
