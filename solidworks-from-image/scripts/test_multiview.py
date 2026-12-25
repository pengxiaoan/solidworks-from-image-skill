"""Offline multiview tests using synthetic projections, without SOLIDWORKS."""
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from plan import Image, analyze, compile_plan, read_json
from multiview import reconstruct
import numpy as np


class MultiViewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.front = self.view("正面", 120, 72, 5)

    def view(self, name, w, h, scale, *, holes=(), step=None, flip=None):
        """Dimensions in mm, hole positions measured right and down from top left."""
        mask = np.ones((h * scale, w * scale), dtype=bool)
        if holes:
            v, u = np.ogrid[:h * scale, :w * scale]
            u, v = (u + .5) / scale, (v + .5) / scale
            for x, y, d in holes:
                mask &= (u - x)**2 + (v - y)**2 > (d / 2)**2
        if step == "right":  # Front half (left in right view) is only 36 mm tall.
            mask[:36 * scale, :12 * scale] = False
        if step == "top":  # Front half (bottom in top view) is only 80 mm wide.
            mask[12 * scale:, 80 * scale:] = False
        if flip is not None:
            mask = np.flip(mask, axis=flip)
        path = self.root / (name + ".png")
        pixels = np.where(np.pad(mask, 24), 28, 244).astype(np.uint8)
        Image.fromarray(pixels).save(path)
        return path

    def build(self, **options):
        args = dict(front=self.front, right=None, left=None, top=None, bottom=None,
                    back=None, width=120., thickness=None, name="Sample",
                    out=self.root / "结果", patterns=False, threshold=None,
                    tolerance=1.8, min_area=40, max_error=.03)
        args.update(options)
        with redirect_stdout(StringIO()):
            reconstruct(SimpleNamespace(**args))
        out = args["out"]
        plan = read_json(out / "plan.json")
        job = read_json(out / "resolved.json")
        self.assertEqual(plan["mode"], "reference")
        self.assertTrue(read_json(out / "multiview.json"))
        for filename in ("projection.png", "overlay.png"):
            with Image.open(out / filename) as image:
                image.verify()
        # The persisted plan must independently reproduce the reported geometry.
        compiled = compile_plan(plan)
        layers = analyze(compiled)
        np.testing.assert_allclose(compiled["size_mm"], job["size_mm"])
        np.testing.assert_allclose(compiled["volumes_mm3"], job["volumes_mm3"])
        return job, layers

    def test_mixed_resolution_plate(self):
        holes = [(x, y, 10) for x in (15, 105) for y in (14, 58)]
        front = self.view("四孔板", 120, 72, 5, holes=holes)
        right = self.view("右面", 8, 72, 9)
        top = self.view("顶面", 120, 8, 4)
        job, layers = self.build(front=front, right=right, top=top, patterns=True)
        np.testing.assert_allclose(job["size_mm"], [120, 72, 8], atol=.3)
        self.assertEqual(len(layers[0][0].interiors), 4)
        expected = (120 * 72 - 4 * math.pi * 5**2) * 8
        self.assertAlmostEqual(job["volumes_mm3"][-1], expected, delta=expected * .015)

    def test_left_and_right_steps(self):
        for side, flip in (("right", None), ("left", 1)):
            with self.subTest(side=side):
                view = self.view(side, 24, 72, 8, step="right", flip=flip)
                job, layers = self.build(out=self.root / side, **{side: view})
                np.testing.assert_allclose(job["size_mm"], [120, 72, 24], atol=.3)
                expected = 120 * (36 * 12 + 72 * 12)
                self.assertAlmostEqual(job["volumes_mm3"][-1], expected, delta=expected * .015)
                # Positive Z faces the observer. The short layer must be at the front.
                rear, front = layers[0][0], layers[-1][0]
                self.assertAlmostEqual(front.area / rear.area, .5, delta=.015)
                self.assertAlmostEqual(front.bounds[1], rear.bounds[1], delta=.3)

    def test_top_and_bottom_steps(self):
        for side, flip in (("top", None), ("bottom", 0)):
            with self.subTest(side=side):
                view = self.view(side, 120, 24, 6, step="top", flip=flip)
                job, layers = self.build(out=self.root / side, **{side: view})
                np.testing.assert_allclose(job["size_mm"], [120, 72, 24], atol=.3)
                rear, front = layers[0][0], layers[-1][0]
                self.assertAlmostEqual(front.area / rear.area, 80 / 120, delta=.015)
                self.assertAlmostEqual(front.bounds[0], rear.bounds[0], delta=.3)

    def test_round_hub_from_two_jpegs(self):
        # A 12 mm long Ø50 hub in front of an 8 mm thick Ø100 flange.
        y, x = np.ogrid[-300:300, -300:300]
        radius = np.hypot(x+.5, y+.5)/5
        plate = (radius < 50) & (radius > 10)
        side = np.ones((600,120), dtype=bool)
        side[:150,:72] = side[450:,:72] = False
        def jpeg(name, mask):
            path = self.root / name
            noise = np.random.default_rng(7).normal(0,3,mask.shape)
            gray = np.where(mask,32,225) + noise
            Image.fromarray(np.pad(gray.astype(np.uint8),32,constant_values=225)).save(path, quality=86)
            return path
        front = jpeg("法兰.jpg",plate)
        right = jpeg("轮毂.jpg",side)
        job, layers = self.build(front=front, right=right, width=100.)
        np.testing.assert_allclose(job["size_mm"], [100,100,20], atol=.1)
        self.assertEqual(len(layers),2)
        self.assertAlmostEqual(layers[-1][0].bounds[2],25.,delta=.1)
        expected = math.pi*((50**2-10**2)*8+(25**2-10**2)*12)
        self.assertAlmostEqual(job["volumes_mm3"][-1], expected, delta=expected*.01)
        with self.assertRaisesRegex(ValueError,"同轴"):
            self.build(front=front,right=self.view("偏心",24,72,6,step="right"),
                       width=100.,out=self.root/"冲突")

    def test_joint_steps_and_locked_width(self):
        right = self.view("右面", 24, 72, 8, step="right")
        top = self.view("顶面", 120, 24, 6, step="top")
        job, layers = self.build(right=right, top=top, width=120.2, thickness=24.)
        np.testing.assert_allclose(job["size_mm"], [120.2,72.12,24], atol=.001)
        self.assertAlmostEqual(layers[-1][0].area/layers[0][0].area,1/3,places=6)

    def test_back_mirrors_x_only(self):
        holes = [(22, 16, 12), (84, 48, 8)]
        front = self.view("非对称孔", 120, 72, 6, holes=holes)
        back = self.view("背面", 120, 72, 4, holes=holes, flip=1)
        job, layers = self.build(front=front, back=back, thickness=10.)
        np.testing.assert_allclose(job["size_mm"], [120, 72, 10], atol=.3)
        centers = sorted((ring.centroid.x, ring.centroid.y) for ring in layers[0][0].interiors)
        np.testing.assert_allclose(centers, [(-38, 20), (24, -12)], atol=.3)

    def test_misaligned_back_hole(self):
        front = self.view("前孔", 120, 72, 5, holes=[(25, 18, 14)])
        for name, x, flip in (("错位孔", 45, 1), ("旋转半圈", 25, (0, 1))):
            with self.subTest(name=name):
                back = self.view(name, 120, 72, 5, holes=[(x, 18, 14)], flip=flip)
                with self.assertRaises(ValueError):
                    self.build(front=front, back=back, thickness=10., out=self.root / name)

    def test_conflicting_depths(self):
        right = self.view("右侧", 12, 72, 7)
        top = self.view("上侧", 120, 24, 4)
        with self.assertRaises(ValueError):
            self.build(right=right, top=top)
        with self.assertRaises(ValueError):
            self.build(right=right, thickness=20., out=self.root / "指定厚度")

    def test_no_scale_keeps_proportions(self):
        right = self.view("右面", 12, 72, 7)
        job, _ = self.build(right=right, width=None)
        np.testing.assert_allclose(job["size_mm"], [100, 60, 10], atol=.3)
        plan = read_json(self.root / "结果" / "plan.json")
        self.assertEqual(plan["params"]["Ref"]["source"], "assumed")
        plan["params"]["Ref"]["value"] = 120.
        resized = compile_plan(plan)
        analyze(resized)
        np.testing.assert_allclose(resized["size_mm"], [120, 72, 12], atol=.3)

    def test_thickness_is_the_only_scale(self):
        right = self.view("实测厚度", 12, 72, 7)
        job, _ = self.build(right=right, width=None, thickness=12.)
        np.testing.assert_allclose(job["size_mm"], [120, 72, 12], atol=.3)
        params = read_json(self.root / "结果" / "plan.json")["params"]
        self.assertEqual(params["T"]["source"], "given")
        self.assertEqual(params["Ref"]["source"], "estimated")

    def test_inconsistent_opposite_steps(self):
        right = self.view("右视台阶", 24, 72, 8, step="right")
        left = self.view("错误左视台阶", 24, 72, 5, step="right")
        with self.assertRaises(ValueError):
            self.build(right=right, left=left)

    def test_invalid_inputs(self):
        right = self.view("右面", 12, 72, 7)
        blank = self.root / "空白.png"
        Image.new("L", (200, 200), 255).save(blank)
        for i, args in enumerate(({}, dict(right=self.front), dict(right=right, width=-2.),
                                  dict(right=right, thickness=0.), dict(right=blank))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.build(out=self.root / str(i), **args)

    def test_existing_output_untouched(self):
        right = self.view("右面", 12, 72, 7)
        out = self.root / "已有"
        out.mkdir()
        marker = out / "plan.json"
        marker.write_bytes(b"existing file")
        with self.assertRaises(ValueError):
            self.build(right=right, out=out)
        self.assertEqual(marker.read_bytes(), b"existing file")
        self.assertEqual(list(out.iterdir()), [marker])


if __name__ == "__main__":
    unittest.main(verbosity=2)
