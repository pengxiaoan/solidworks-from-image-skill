"""Offline checks for the bundled example. No CAD, OCP or SciPy required."""
from pathlib import Path
import math
import sys
import tempfile
import unittest
from types import SimpleNamespace

from plan import digest, read_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "openhand"
sys.path.insert(0, str(EXAMPLE))
import rig
import rerun
from grip_track import validate


class OpenHandTests(unittest.TestCase):
    def test_reviewed_clip(self):
        meta = read_json(EXAMPLE / "anchors.json")
        self.assertEqual(meta["video_sha256"], digest(EXAMPLE / "OpenHand_Grab6s.mp4"))
        self.assertEqual((meta["width"], meta["height"], meta["fps"], meta["frame_count"]),
                         (464, 848, 30, 180))
        self.assertEqual(len(validate(meta)), 48)

    def test_scale_and_placements(self):
        for angles in [(), (14, 4)]:
            instances = rig.make(*angles)
            source = rerun.assembly(rig.parts, instances, 1)
            obj = rerun.assembly(rig.parts, instances, 1.2)
            self.assertEqual(len(obj["parts"]), 35)
            self.assertEqual(len(obj["instances"]), 139)
            self.assertEqual({p["name"] for p in obj["parts"]}, {x["part"] for x in obj["instances"]})
            axle = next(x for x in obj["instances"] if x["part"].startswith("P23_"))
            pivot = next(x for x in obj["instances"] if x["part"].startswith("P28_"))
            self.assertAlmostEqual(math.dist(axle["pos"], pivot["pos"]), 84)
            for a,b in zip(source["instances"],obj["instances"]):
                self.assertEqual(a["rot"], b["rot"])
                self.assertEqual([v*1.2 for v in a["pos"]], b["pos"])
            for a,b in zip(source["parts"],obj["parts"]):
                self.assertAlmostEqual(b["depth"], a["depth"]*1.2)
                if isinstance(a["profile"], dict):
                    self.assertAlmostEqual(b["profile"]["r"], a["profile"]["r"]*1.2)
                else:
                    self.assertEqual([[x*1.2,y*1.2] for x,y in a["profile"]], b["profile"])
                self.assertEqual([[v*1.2 for v in hole] for hole in a["holes"]], b["holes"])
            self.assertEqual(rerun.assembly(rig.parts, instances, 1), source)

    def test_unknown_clip_and_bad_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(link_mm=70, video=Path(tmp)/"other.mp4", out=Path(tmp)/"result")
            args.video.write_bytes(b"unrelated input")
            for value, message in [(70,"OpenHand_Grab6s"), (0,"轴距"), (float("nan"),"轴距")]:
                args.link_mm = value
                with self.assertRaisesRegex(ValueError, message):
                    rerun.run_example(args)
                self.assertFalse(args.out.exists())
