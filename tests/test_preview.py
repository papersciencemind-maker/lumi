import unittest

import numpy as np
from PIL import Image

from lumi import edit
from lumi.preview import Preview


class PreviewTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        self.im = Image.fromarray(rng.integers(0, 255, (2000, 4000, 3), np.uint8))
        self.p = Preview(lambda _path: self.im)
        self.p.open("x")
        self.e = dict(edit.neutral(), exposure=20)

    def test_fitted_view_is_as_large_as_the_screen_shows(self):
        base, detail, _ = self.p.render(self.e, True, scale=0.3)
        self.assertEqual((base.size, detail), ((1200, 600), None))

    def test_zoomed_in_part_is_pixel_for_pixel(self):
        base, detail, covered = self.p.render(self.e, True, region=(0.25, 0.25, 0.5, 0.5), scale=1.7)
        box = (round(covered[0] * 4000), round(covered[1] * 2000), round(covered[2] * 4000), round(covered[3] * 2000))
        want = edit.toned(self.im.crop(box), self.e)
        self.assertEqual((detail.size, detail.tobytes()), (want.size, want.tobytes()))
        self.assertLessEqual(covered[0], 0.25)
        self.assertEqual(max(base.size), 900)


if __name__ == "__main__":
    unittest.main()
