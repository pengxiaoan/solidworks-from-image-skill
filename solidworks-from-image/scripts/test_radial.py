"""Radial GIF extraction, holdout independence, export and rejection checks."""
import csv
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
import radial

EXAMPLE = Path(__file__).resolve().parents[1]/"examples"/"radial"/"seven.gif"


class RadialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.info = radial.read_gif(EXAMPLE, 3.5)
        cls.result = radial.solve(cls.raw, cls.info, 40.)

    def test_example(self):
        self.assertEqual(self.info["unique_rotation_frames"], 120)
        self.assertEqual(self.result["frames"][-1]["split"], "duplicate")
        model = self.result["film"]
        self.assertEqual([model[k] for k in ("master_mm", "slave_mm", "satellite_mm")], [100., 84., 16.])
        metrics = self.result["metrics"]
        e = metrics["film"]["test_pistons"]
        self.assertEqual(e["count"], 420)
        self.assertLess(e["mean"], .3)
        self.assertLess(e["max"], 1)
        self.assertGreater(metrics["alternate_equal_rods"]["test_pistons"]["mean"], 3)

    def test_no_holdout_leakage(self):
        changed = self.raw.copy()
        changed[60:120, 7:, 1] += 5
        other = radial.solve(changed, self.info, 40.)
        self.assertEqual(self.result["fit"], other["fit"])
        self.assertEqual(self.result["film"], other["film"])
        self.assertGreater(other["metrics"]["film"]["test_pistons"]["mean"], 4)
        self.assertEqual(self.result["frames"][92]["film"], other["frames"][92]["film"])

    def test_different_diagram(self):
        # No green piston contours or labels. Different phase, length ratios, speed and direction.
        params = [280., 253., 51., 162., 139., 24., .42, -2*np.pi/32]
        frames = []
        for points in radial.predict(params, 32):
            im = Image.new("RGB", (575, 531), "white")
            pen = ImageDraw.Draw(im)
            for x, y in points:
                i, j = round(x), round(y)
                pen.ellipse((i-4, j-4, i+3, j+3), outline="black", width=1)
            frames.append(im)
        with tempfile.TemporaryDirectory() as folder:
            gif = Path(folder)/"new.gif"
            frames[0].save(gif, save_all=True, append_images=frames[1:], duration=80)
            obs, info = radial.read_gif(gif, 3.5)
        result = radial.solve(obs, info, 25.5)
        self.assertFalse(info["duplicate_end"])
        self.assertAlmostEqual(result["film"]["master_mm"], 81, delta=.35)
        self.assertAlmostEqual(result["film"]["slave_mm"], 69.5, delta=.35)
        self.assertAlmostEqual(result["film"]["satellite_mm"], 12, delta=.35)
        self.assertAlmostEqual(result["film"]["step_deg"], -11.25, places=4)
        self.assertEqual(result["metrics"]["film"]["test_pistons"]["count"], 112)

    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            radial.write_data(out, self.result)
            with (out/"measurements.csv").open("r", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            values = [float(r["film_error_px"]) for r in rows
                      if r["pin"].startswith("B") and r["split"] == "test"]
            self.assertEqual(len(values), 420)
            self.assertAlmostEqual(np.mean(values), self.result["metrics"]["film"]["test_pistons"]["mean"], places=6)
            config = json.loads((out/"parameters.json").read_text("utf8"))
            self.assertEqual(config["model"], self.result["film"])
            with self.assertRaises(FileExistsError):
                radial.write_data(out, self.result)

    @unittest.skipUnless(importlib.util.find_spec("ezdxf"), "DXF preview requires ezdxf")
    def test_preview(self):
        import ezdxf
        from radial_preview import write_preview
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            write_preview(out, self.result)
            doc = ezdxf.readfile(out/"radial.dxf")
            self.assertEqual(doc.units, 4)
            self.assertFalse(doc.audit().errors)
            self.assertEqual(len(doc.modelspace().query('CIRCLE[layer=="PIN_CENTRES"]')), 14)
            html = (out/"radial.html").read_text("utf8")
            self.assertNotIn("__DATA__", html)

    def test_reject_invalid(self):
        with self.assertRaises(ValueError):
            radial.detect(np.ones((240, 240, 3), np.uint8)*255, 3.5)
        with self.assertRaises(ValueError):
            radial.fit(self.raw[:35, :, :2])
        with self.assertRaises(ValueError):
            radial.predict([100, 100, 103, 100, 84, 16, 0, .1], 30)


if __name__ == "__main__":
    unittest.main()
