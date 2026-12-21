import os
import tempfile
import unittest

from lumi import model


class ModelTest(unittest.TestCase):
    def test_folder_order(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("img10.png", "img2.PNG", "B.jpg", "a.jpg", "notes.txt", ".hidden.png"):
                open(os.path.join(d, n), "w").close()
            got = [os.path.basename(p) for p in model.siblings(os.path.join(d, "a.jpg"))]
            self.assertEqual(got, ["a.jpg", "B.jpg", "img2.PNG", "img10.png"])

    def test_fit(self):
        self.assertEqual(model.fit_zoom(4000, 2000, 1000, 1000), 0.25)
        self.assertEqual(model.fit_zoom(10, 10, 1000, 1000), 1.0)   # small pictures stay small

    def test_pointer_stays_on_the_same_spot(self):
        offset = model.zoom_at(0, 100, 1.0, 2.0)
        self.assertEqual((100 - offset) / 2.0, 100 / 1.0)

    def test_clamp(self):
        self.assertEqual(model.clamp_offset(50, 100, 200), 0)
        self.assertEqual(model.clamp_offset(500, 400, 200), 100)


if __name__ == "__main__":
    unittest.main()
