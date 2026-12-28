"""Small deterministic clips for manual-anchor interpolation."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from plan import read_json,write_json
from grip_track import cv,np,track,validate


def anchor(i):
    return dict(frame=i,A=[25+i,26],C=[81+i,29+i],P=[25+i,78],Q=[69+i,73])


class GripTrackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.args = SimpleNamespace(input=root/"动作.avi",anchors=root/"anchors.json",out=root/"track")
        self.cfg = dict(width=128,height=104,frame_count=7,fps=30,anchors=[anchor(0),anchor(6)])

    def run_clip(self,blank=False):
        writer = cv.VideoWriter(str(self.args.input),cv.VideoWriter_fourcc(*"MJPG"),30,(128,104))
        try:
            self.assertTrue(writer.isOpened())
            for i in range(7):
                im = np.zeros((104,128,3),np.uint8)
                if not blank:
                    for key in "ACPQ":
                        cv.circle(im,anchor(i)[key],5,(255,255,255),-1)
                writer.write(im)
        finally:
            writer.release()
        write_json(self.args.anchors,self.cfg)
        with redirect_stdout(StringIO()):
            track(self.args)
        return read_json(self.args.out/"tracking.json")

    def test_motion(self):
        doc = self.run_clip()
        self.assertEqual(doc["keyframes"],[0,6])
        self.assertEqual(len(doc["smooth_deg"]),7)
        for i,row in enumerate(doc["tracks"]):
            for k,xy in row.items():
                np.testing.assert_allclose(xy,anchor(i)[k],atol=.25)

    def test_loss(self):
        with self.assertRaisesRegex(ValueError,"帧索引 1 补标"):
            self.run_clip(blank=True)

    def test_disagreement(self):
        self.cfg["anchors"][-1]["C"][0] += 5
        with self.assertRaisesRegex(ValueError,"双向偏差.*帧索引"):
            self.run_clip()

    def test_key_validation(self):
        for marks in ([anchor(0),anchor(0),anchor(6)],[anchor(0),anchor(5)],
                      [anchor(1),anchor(6)],[anchor(0),dict(anchor(6),P=[-1,0])],
                      [anchor(0),dict(anchor(6),A=[True,12])]):
            with self.assertRaises(ValueError):
                validate(dict(self.cfg,anchors=marks))
        with self.assertRaisesRegex(ValueError,"灰度缓存"):
            validate(dict(self.cfg,width=8192,height=4096))
