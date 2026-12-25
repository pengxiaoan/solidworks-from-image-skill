"""Synthetic turntable captures, including signs, scale and STL topology."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from plan import Image, digest, read_json, write_json
from hull import np, reconstruct


class HullTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.args = SimpleNamespace(input=root/"轮廓.json",out=root/"out")
        self.config = dict(version=1,name="试件",resolution=32,height_mm=80,views=[])

    def photos(self, *, conflict=False, offset=False, notch=False):
        # Orthographic projections of a box at three independent pixel scales.
        for i,angle in enumerate([0,45,90]):
            scale = i+3
            c,s = math.cos(math.radians(angle)),math.sin(math.radians(angle))
            w,h = round((60*c+30*s)*scale),80*scale
            if conflict and i==1:
                w *= 2
            image = np.zeros((h+200,w+200),np.uint8)
            image[100:-100,100:-100] = 255
            if notch and i==0:
                image[100:100+h//2,100:100+w//4] = 0
            if i==1:
                image = 255-image
            path = self.args.input.parent/f"视角{angle}.png"
            Image.fromarray(image).save(path)
            item = dict(image=path.name,azimuth=angle,threshold=128)
            if offset:
                # At azimuth 90°, image right corresponds to negative world Z.
                item["axis_px"] = 100+(w-1)/2-(10*c-5*s)*scale
            self.config["views"].append(item)

    def process(self):
        write_json(self.args.input,self.config)
        with redirect_stdout(StringIO()):
            reconstruct(self.args)
        return read_json(self.args.out/"hull.json")

    def test_closed_stl(self):
        self.photos(offset=True)
        result = self.process()
        mesh = result["mesh"]
        np.testing.assert_allclose(mesh["size_mm"],[60,80,30])
        np.testing.assert_allclose(mesh["bounds_mm"],[[-20,0,-10],[40,80,20]],atol=.1)
        self.assertEqual(result["height_source"],"given")
        self.assertEqual(result["mode"],"reference")
        for view in result["views"]:
            self.assertGreater(view["iou"],.95)
            self.assertTrue((self.args.out/view["overlay"]).is_file())
            self.assertEqual(view["sha256"],digest(self.args.input.parent/view["image"]))
        path = self.args.out/"reference.stl"
        self.assertEqual(mesh["sha256"],digest(path))
        raw = path.read_bytes()
        self.assertEqual(struct.unpack_from("<I",raw,80)[0],mesh["triangles"])
        self.assertEqual(len(raw),84+50*mesh["triangles"])
        records = np.frombuffer(raw,dtype=[("f","<f4",12),("attr","<u2")],offset=84)["f"]
        faces = records[:,3:].reshape(-1,3,3)
        a,b,c = faces.transpose(1,0,2)
        normals = np.cross(b-a,c-a)
        self.assertTrue(np.all(np.sum(normals*records[:,:3],axis=1)>0))
        self.assertAlmostEqual(np.sum(normals*a)/(6*60*80*30),1,delta=.01)
        # Every directed edge occurs once and has exactly one reversed neighbour.
        edges = Counter()
        for i in range(3):
            edges.update((p.tobytes(),q.tobytes()) for p,q in zip(faces[:,i],faces[:,(i+1)%3]))
        self.assertTrue(all(count==1 and edges[q,p]==1 for (p,q),count in edges.items()))
        with self.assertRaisesRegex(ValueError,"非空"):
            reconstruct(self.args)

    def test_reference_scale_and_nonrectangular_silhouette(self):
        self.photos(notch=True)
        del self.config["height_mm"]
        report = self.process()
        self.assertEqual(report["height_source"],"assumed")
        self.assertEqual(report["mesh"]["size_mm"],[75,100,37.5])
        self.assertEqual(report["views"][1]["axis_source"],"bbox_center")

    def test_incompatible_photos(self):
        self.photos(conflict=True)
        with self.assertRaisesRegex(ValueError,"重投影"):
            self.process()
        self.assertFalse((self.args.out/"reference.stl").exists())
        report = read_json(self.args.out/"hull.json")
        self.assertEqual(report["status"],"conflict")
        self.assertIn("视角45.png",report["rejected"])

    def test_estimated_height(self):
        self.photos()
        self.config["height_source"] = "estimated"
        report = self.process()
        self.assertEqual(report["height_source"], "estimated")
        self.assertEqual(report["height_mm"],80)

    def test_invalid_setup(self):
        self.photos()
        cases = [dict(resolution=500),dict(height_mm=-1),dict(height_source="invalid"),
                 dict(views=self.config["views"][:2]),
                 dict(views=[dict(v,azimuth=a) for v,a in zip(self.config["views"],[0,90,180])]),
                 dict(views=[dict(v,azimuth=a) for v,a in zip(self.config["views"],[1,2,3])]),
                 dict(views=[dict(v,axis_px=-1) for v in self.config["views"]])]
        for i,override in enumerate(cases):
            with self.subTest(i=i):
                args = SimpleNamespace(input=self.args.input.with_name(f"bad{i}.json"),out=self.args.out)
                write_json(args.input,{**self.config,**override})
                with self.assertRaises(ValueError):
                    reconstruct(args)
                self.assertFalse(args.out.exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
