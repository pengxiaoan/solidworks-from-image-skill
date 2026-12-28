"""Check the supplied six-bar example offline, optionally against native motion.json.

Use a pose.json from the marked side view, or a cad_check.json from linkage-cad.
No SOLIDWORKS installation, screen capture or third-party Python modules required.
"""
import argparse
import cmath
import csv
import hashlib
import json
import math
from pathlib import Path

SIDE_SHA256 = "3ea3aad3e0a6aaf9dec49bd17e8083c7594d036ae619074a2d84ee299e39d65d"
DRIVER = "D1@Input_A"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def drive_angles(path):
    angles = read(path)
    if not (isinstance(angles, list) and len(angles) == 180 and
            all(type(x) in (float, int) and 58 <= x <= 117 for x in angles)):
        raise ValueError("Expected 180 angle values in [58, 117] degrees for the 30 fps example")
    return angles


def reference_pose(data):
    if "pose" in data and (data.get("geometry_check") != "pass" or
                           data["driver"]["parameter"] != DRIVER):
        raise ValueError("Expected a successful linkage-cad report for the reference finger")
    pose = data.get("pose", data)
    if pose.get("video_sha256") != SIDE_SHA256 or pose.get("frame") != 25:
        raise ValueError("Use sixbar_side.mp4 with --pose-frame 25")
    p = {k: complex(*pose["points_mm"][k]) for k in "ABCDEFGT"}
    if not all(cmath.isfinite(z) for z in p.values()) or abs(abs(p["B"] - p["A"]) - 20) > 1e-5:
        raise ValueError("Expected finite coordinates and a 20 mm AB baseline")
    return p


def solve(p, command):
    def unit(x):
        return x/abs(x)

    def follower(first, second, point, tip):
        s, q = result[first], result[second]
        x, y = p[first], p[second]
        r, l = abs(p[point]-x), abs(p[point]-y)
        d = abs(q-s)
        if not abs(r-l) < d < r+l:
            raise ValueError("Outside the selected assembly branch")
        along = (r*r-l*l+d*d)/(2*d)
        offset = math.sqrt(r*r-along*along)
        side = math.copysign(1., ((y-x).conjugate()*(p[point]-x)).imag)
        j = s+unit(q-s)*complex(along, side*offset)
        result[point] = j
        result[tip] = s+(p[tip]-x)*(j-s)/(p[point]-x)

    result = {k:p[k] for k in "AB"}
    # In downward image coordinates a positive command turns AB clockwise towards AC.
    rot = unit(p["B"]-p["A"])*cmath.exp(1j*math.radians(command))/unit(p["C"]-p["A"])
    for k in "CF":
        result[k] = result["A"] + (p[k]-p["A"])*rot
    follower("C","B","D","E")
    follower("E","F","G","T")
    residual = max(abs(abs(p[a]-p[b])-abs(result[a]-result[b])) for a,b in
                   ("AB","AC","AF","CF","CD","CE","DE","BD","FG","EG","ET","GT"))
    return result,residual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drive",type=Path)
    parser.add_argument("reference",type=Path,help="pose.json or cad_check.json from this example")
    parser.add_argument("--native",type=Path,help="Optional verified motion.json from this assembly")
    parser.add_argument("--out",type=Path,required=True)
    opts=parser.parse_args()
    angles=drive_angles(opts.drive)
    drive_hash=hashlib.sha256(opts.drive.read_bytes()).hexdigest()
    check=read(opts.reference)
    p=reference_pose(check)
    ref=None
    if opts.native:
        if "pose" not in check:
            raise ValueError("Use cad_check.json with --native")
        raw=read(opts.native)
        if (raw["assembly_sha256"] != check["sha256"]["SixBar_Finger.SLDASM"] or
                raw["drive_sha256"] != drive_hash or raw["driver"] != DRIVER):
            raise ValueError("Mismatched reference assembly, drive file or driver")
        ref=raw["frames"]
        if raw["fps"] != 30 or raw["frame_count"] != len(angles) or len(ref) != len(angles):
            raise ValueError("Expected 180 native readings at 30 fps")
    records=[]
    errors=[]
    for i,command in enumerate(angles):
        result,r=solve(p,command)
        n=ref[i] if ref is not None else None
        delta=None
        if ref is not None:
            if n["frame"] != i or n["requested_deg"] != command or not math.isclose(n["seconds"],i/30.,abs_tol=1e-6):
                raise ValueError(f"Native frame, time or command mismatch at {i}")
            errors_mm=[abs(result[j]-complex(*n["points_mm"][j])) for j in result]
            if not all(value <= .002 for value in errors_mm):
                raise ValueError(f"Joint residual at {i} exceeds tolerance")
            delta=max(errors_mm)
            errors.append(delta)
        records.append(dict(frame=i,seconds=i/30.,requested_deg=command,points_mm={k:[result[k].real,result[k].imag]
                       for k in "ABCDEFGT"},closure_mm=r,native_matching_frame=n["frame"] if n else None,
                       native_delta_mm=delta))
    rep=dict(scope="Offline planar kinematics on reference links. Not native CAD readback or a measurement of OpenHand geometry.",
             coordinates="mm from A, +X right, +Y down",frame_count=len(records),native_same_angle_frames=len(errors),
             max_reference_delta_mm=max(errors,default=None),max_segment_error_mm=max(r["closure_mm"] for r in records),
             min_deg=min(angles),max_deg=max(angles),drive_sha256=drive_hash)
    if opts.out.exists() and (not opts.out.is_dir() or any(opts.out.iterdir())):
        raise ValueError("Choose a new or empty output folder")
    opts.out.mkdir(parents=True,exist_ok=True)
    with (opts.out/"kinematic_check.json").open("x",encoding="utf-8") as f:
        json.dump(dict(**rep,frames=records),f,ensure_ascii=False,indent=2)
    with (opts.out/"kinematic_check.csv").open("x",encoding="utf-8-sig",newline="") as f:
        dst=csv.writer(f)
        dst.writerow(["frame","seconds","command_deg","calculated_tip_x_mm","calculated_tip_y_mm","closure_mm","native_matching_frame","native_delta_mm"])
        for row in records:dst.writerow([row["frame"],row["seconds"],row["requested_deg"],*row["points_mm"]["T"],row["closure_mm"],row["native_matching_frame"],row["native_delta_mm"]])
    print(rep)


if __name__=="__main__":
    main()
