"""Offline regression tests for single-image geometry and motion transfer."""
import csv
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plan import analyze,compile_plan,number,read_json,write_json,Image
from recognize import trace,np
from grip import project

class Tests(unittest.TestCase):
    def fixture(self,pixels,**opts):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp)/"输入.png"
            Image.fromarray(np.asarray(pixels,np.uint8)).save(img)
            cfg = dict(input=img,out=Path(tmp)/"out",name="Sample",width=None,span=None,
                       quad=None,face_size=None,crop=None,thickness=None,snap=0,lines=False,
                       threshold=None,min_area=40,tolerance=1.8,patterns=False,turn=False,bore=None)
            cfg.update(opts)
            with redirect_stdout(StringIO()):
                trace(SimpleNamespace(**cfg))
            self.assertTrue((cfg["out"]/"overlay.png").is_file())
            return read_json(cfg["out"]/"plan.json"), read_json(cfg["out"]/"resolved.json")
    @staticmethod
    def plate():
        y,x=np.mgrid[-220:220,-340:340]/5+.1
        dx,dy = abs(x)-52,abs(y)-28
        rim=np.hypot(np.maximum(dx,0),np.maximum(dy,0))+np.minimum(np.maximum(dx,dy),0)-8
        bores=np.hypot(abs(x)-45,abs(y)-22)-5
        slot=np.hypot(np.maximum(abs(x)-18,0),y)-6
        return np.maximum.reduce([rim,-bores,-slot])
    def test_plate(self):
        raw,job=self.fixture(np.where(self.plate()<=0,38,243),width=120,thickness=8,snap=.5,patterns=True)
        self.assertEqual(job["size_mm"],[120,72,8])
        self.assertEqual(job["features"][0]["profiles"][0]["r"],8)
        self.assertEqual(raw["features"][1]["profiles"][0]["pattern"]["kind"],"grid")
        self.assertEqual(len(job["features"][1]["profiles"]),4)
        self.assertEqual(job["features"][2]["profiles"][0]["length"],48)
        exact=(120*72-(4-math.pi)*8**2-4*math.pi*5**2-36*12-math.pi*6**2)*8
        self.assertAlmostEqual(job["volumes_mm3"][-1]/exact,1,places=4)
    def test_lines_and_scale(self):
        _,job=self.fixture(np.where(abs(self.plate())<.42,0,255),lines=True,span=[115,110,565,110,90],snap=.5)
        self.assertEqual(job["size_mm"],[120,72,5])
        self.assertEqual(len(job["features"][1]["profiles"]),4)
    def test_rectify(self):
        _,job=self.fixture(np.where(self.plate()<=0,38,243),quad=[40,40,640,40,640,400,40,400],face_size=[120,72],snap=.5)
        self.assertEqual(job["size_mm"],[120,72,5])
    def test_no_scale(self):
        plan,job=self.fixture(np.where(self.plate()<=0,245,0))
        self.assertEqual(set(job["inferred"]),{"Ref","T"})
        self.assertEqual(job["mode"],"reference")
        plan["params"]["Ref"]["value"]=120
        job=compile_plan(plan)
        analyze(job)
        self.assertAlmostEqual(job["size_mm"][0],120,places=3)
        plan["mode"]="dimensioned"
        with self.assertRaises(ValueError):
            compile_plan(plan)
    def test_ring(self):
        y,x=np.mgrid[-225:225,-250:250]/4+.125
        ring=(np.hypot(x,y)<46)&(np.hypot(x,y)>18)
        for a in np.arange(8)*math.pi/4:
            ring &= np.hypot(x-34*np.cos(a),y-34*np.sin(a))>3.5
        _,job=self.fixture(np.where(ring,245,0),width=92,snap=.5,patterns=True)
        self.assertEqual(job["params"]["HoleCount"],8)
        self.assertEqual(job["params"]["PCD"],68)
        self.assertEqual(len(job["features"][1]["profiles"]),9)
    def test_turn(self):
        y,x=np.mgrid[-180:180,-280:280]/5+.1
        r=np.select([x<-30,x<-20,x<20,x<32],[15,24,18,18-(x-20)/2],12)
        _,job=self.fixture(np.where((abs(y)<=r)&(abs(x)<=50),34,251),turn=True,width=100,bore=10,snap=.5)
        self.assertEqual(job["size_mm"],[100,48,48])
        self.assertAlmostEqual(job["volumes_mm3"][0],81832.20544,places=4)
    def test_invalid_image(self):
        for img in [np.zeros((80,80)), np.ones((80,80))*255]:
            with self.assertRaises(ValueError):
                self.fixture(img)
        with self.assertRaises(ValueError):
            self.fixture(np.where(self.plate()<=0,0,255),turn=True)
    def test_bad_plans(self):
        for value in ["=f(3)","=a.b","=9**10",float("nan"),True,"=unknown+1"]:
            with self.assertRaises(ValueError):
                number(value,{})
        raw=read_json(Path(__file__).resolve().parents[1]/"references"/"flange.json")
        job=compile_plan(raw)
        analyze(job)
        self.assertEqual(len(job["features"][-1]["profiles"]),6)
        raw["features"][1]["z"]=50
        with self.assertRaisesRegex(ValueError,"分离"):
            analyze(compile_plan(raw))
        raw["features"][1]["z"]=0
        raw["params"]["PCD"]["value"]=14
        with self.assertRaisesRegex(ValueError,"重叠"):
            analyze(compile_plan(raw))

class GripTests(unittest.TestCase):
    @staticmethod
    def fixture(angles):
        # Rotate both segments through the ±180° boundary in the camera frame.
        def tip(origin,deg):
            rad=math.radians(deg)
            return [origin[0]+20*math.cos(rad),origin[1]+20*math.sin(rad)]
        a,p=[70,60],[35,35]
        tracks=[]
        for i,angle in enumerate(angles):
            camera=150+12*i
            tracks.append(dict(A=a,C=tip(a,camera+angle),P=p,Q=tip(p,camera)))
        return dict(width=120,height=100,fps=30,frame_count=len(tracks),tracks=tracks,
                    angle_deg=[999]*len(tracks),smooth_deg=[999]*len(tracks))

    def test_relative_angle_and_smoothing(self):
        raw,smooth=project(self.fixture([170,175,180,185,190]))
        np.testing.assert_allclose(raw,[170,175,180,185,190])
        np.testing.assert_allclose(smooth,[171.875,175.3125,180,184.6875,188.125])

    def test_drive_cli(self):
        from sw_image import cli
        with tempfile.TemporaryDirectory() as tmp:
            src,out=Path(tmp)/"轨迹.json",Path(tmp)/"out"
            write_json(src,self.fixture([-10,10,30,50,70]))
            argv=["sw_image.py","grip-drive",str(src),"--observed","0","60",
                  "--target","58","117","--out",str(out)]
            with patch.object(sys,"argv",argv),redirect_stdout(StringIO()):
                cli()
            mapped=read_json(out/"drive.json")
            np.testing.assert_allclose([mapped[0],mapped[2],mapped[-1]],[58,87.5,117])
            self.assertEqual(read_json(out/"mapping.json")["clipped_indices"],[0,4])
            with (out/"drive.csv").open(encoding="utf-8-sig",newline="") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual([int(r["limited"]) for r in rows],[1,0,0,0,1])
            self.assertAlmostEqual(float(rows[2]["seconds"]),2/30)

    def test_unreliable_tracks(self):
        data=self.fixture([0,5,10,15,20])
        data["tracks"][1]["Q"]=[36,36]
        with self.assertRaisesRegex(ValueError,"方向基线"):
            project(data)
        with self.assertRaisesRegex(ValueError,"角度跳变"):
            project(self.fixture([0,5,80,85,90]))

    def test_invalid_coordinate_location(self):
        for bad in [None,["1",1],[0,False],[120,55],[40,float("nan")]]:
            data=self.fixture([0,1,2,3,4])
            data["tracks"][2]["C"]=bad
            with self.assertRaisesRegex(ValueError,"帧索引 2 的 C"):
                project(data)
        data=self.fixture([0,1,2,3,4])
        del data["tracks"][3]["Q"]
        with self.assertRaisesRegex(ValueError,"帧索引 3 的 Q"):
            project(data)


if __name__=="__main__":
    unittest.main(verbosity=2)
