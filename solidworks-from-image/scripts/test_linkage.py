"""Independent two-parallelogram fixture and replay isolation checks."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from plan import read_json, write_json
from linkage import cv, np, reconstruct, rows, solve, track


def example():
    # Closed-form motion, independent of the circle-intersection solver.
    axis = np.exp(1j*np.linspace(-.25,.30,42))
    a = np.full(len(axis),85+110j)
    b = a+90j
    c = a+145*axis
    d = b+145*axis
    e = c+132
    f = a+(70+40j)*axis
    g = f+132
    t = e+95*axis
    return np.column_stack((a,b,c,d,e,f,g,t))


class LinkageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.args = SimpleNamespace(input=root/"六杆.avi",seeds=root/"首帧.json",
                                    base_mm=30,holdout=10,out=root/"replay")

    def video(self,missing=False):
        writer = cv.VideoWriter(str(self.args.input),cv.VideoWriter_fourcc(*"MJPG"),30,(512,288))
        try:
            self.assertTrue(writer.isOpened())
            for i,points in enumerate(example()):
                frame = np.full((288,512,3),38,np.uint8)
                for p in points[:-1] if i==18 and missing else points:
                    cv.circle(frame,(round(p.real*16),round(p.imag*16)),9*16,
                              (155,18,247),-1,cv.LINE_AA,4)
                writer.write(frame)
        finally:
            writer.release()
        write_json(self.args.seeds,rows(example())[0])

    def test_synthetic_video(self):
        self.video()
        self.args.simulation = True
        with redirect_stdout(StringIO()):
            reconstruct(self.args)
        report = read_json(self.args.out/"linkage.json")
        self.assertEqual(report["source"],"simulation")
        self.assertEqual(report["train_frames"],32)
        self.assertLess(report["holdout_metrics"]["tip_rmse_px"],1.5)
        self.assertAlmostEqual(report["lengths_mm"]["AC"],145/3,delta=.25)
        self.assertAlmostEqual(report["lengths_mm"]["FG"],44,delta=.25)
        self.assertEqual(len((self.args.out/"tracks.csv").read_text().splitlines()),42*8+1)
        self.assertTrue((self.args.out/"preview.png").read_bytes().startswith(b"\x89PNG"))
        with self.assertRaisesRegex(ValueError,"非空"):
            reconstruct(self.args)

    def test_holdout_never_used_to_fit(self):
        pts = example()
        original, replay = solve(pts,30,10)
        self.assertLess(abs(replay-pts).max(),1.e-8)
        pts[-10:,3:] += 3+4j
        changed, check = solve(pts,30,10)
        self.assertEqual(original["lengths_mm"],changed["lengths_mm"])
        np.testing.assert_array_equal(replay,check)
        self.assertAlmostEqual(changed["holdout_metrics"]["tip_rmse_px"],5)
        self.assertAlmostEqual(changed["holdout_metrics"]["tip_max_mm"],5/3)

    def test_occlusion_and_bad_seeds(self):
        self.video(missing=True)
        with self.assertRaisesRegex(ValueError,"第 19 帧"):
            reconstruct(self.args)
        with self.assertRaisesRegex(ValueError,"身份冲突"):
            track(self.args.input,np.zeros(8,dtype=complex))

    def test_rejections(self):
        pts = example()
        with self.assertRaisesRegex(ValueError,"转角不足"):
            solve(np.tile(pts[0],(42,1)),30,10)
        with self.assertRaisesRegex(ValueError,"训练段至少"):
            solve(pts,30,35)
        with self.assertRaisesRegex(ValueError,"实测 AB"):
            solve(pts,-1,10)
        pts[5,3] += 12j
        with self.assertRaisesRegex(ValueError,"刚体假设"):
            solve(pts,30,10)
        pts = example()
        pts[-1,:] += 7j
        with self.assertRaisesRegex(ValueError,"基座漂移"):
            solve(pts,30,10)
        pts = example()
        pts[-1,2] = pts[-1,0]+145j
        with self.assertRaisesRegex(ValueError,"无解|死点"):
            solve(pts,30,10)


if __name__=="__main__":
    unittest.main()
