"""Build a six-bar demonstration mechanism from one fitted planar pose.

Input: {"points_mm":{"A":[x,y], ... ,"T":[x,y]}} in image axes (+y down).
One fixed frame, five moving links, seven revolute joints. The profile outlines,
axial layers and hollow pins are illustrative choices, not measurements.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
from itertools import combinations
import math
import os
from pathlib import Path
import sys

from plan import fresh, require, read_json, write_json, digest
from native import backend_path, check_identity, exclusive
from PIL import Image
from shapely.geometry import MultiPoint
from shapely.geometry.polygon import orient

# Link ID, local horizontal datum, stack layer, appearance and profile radius.
LINKS = {
    "AB":  ("AB", 1, "#164568", 7.8),
    "ACF": ("AC", 2, "#CFDEED", 7.3),
    "CDE": ("CE", 1, "#418DBC", 7.3),
    "BD":  ("BD", 0, "#158ED8", 5.4),
    "FG":  ("FG", 3, "#F58523", 5.3),
    "EGT": ("ET", 2, "#E2EAF3", 7.1),
}
PIVOTS = "ABCDEFG"
NAMES = dict(AB="01_Frame", ACF="02_Proximal", CDE="03_Middle", BD="04_Tendon",
             FG="05_Coupler", EGT="06_Distal", pin="07_Pin")
PAIR = {j: sorted((name for name in LINKS if j in name), key=lambda k: LINKS[k][1])
        for j in PIVOTS}
# Omit the two redundant planar constraints at D and G.
SEQUENCE = "ACBFEDG"


def xy(z):
    return [z.real, z.imag]


def unit(z):
    return z/abs(z)


def rotation(a):
    return complex(math.cos(a), math.sin(a))


@dataclass
class Part:
    name: str
    file: str
    origin: complex
    axis: complex
    z: float
    thickness: float
    color: str
    centers: dict
    radius: float

    def transform(self, angle=0.):
        a = self.axis*rotation(angle)
        return [a.real, a.imag, 0., -a.imag, a.real, 0., 0., 0., 1.,
                self.origin.real/1000, self.origin.imag/1000, self.z/1000, 1., 0., 0., 0.]


def design(pose):
    points = pose["points_mm"]
    require(set(points) == set(PIVOTS+"T"), "Expected A B C D E F G T")
    p = {}
    for key, (x, y) in points.items():
        require(all(type(v) in (int, float) and math.isfinite(v) for v in (x, y)),
                "Invalid coordinates: "+key)
        p[key] = complex(x, -y)
    p = {key: value-p["A"] for key, value in p.items()}
    shortest = min(abs(p[a]-p[b]) for name in LINKS for a, b in combinations(name, 2))
    require(2 <= shortest and max(map(abs, p.values())) < 3000, "Check pose dimensions in mm")
    scale = min(shortest/15., abs(p["C"])/57.)
    h, bore = 4.0*scale, 3.0*scale
    parts = {}
    for name, (datum, layer, color, radius) in LINKS.items():
        origin = p[datum[0]]
        axis = unit(p[datum[1]]-origin)
        centers = {j: (p[j]-origin)/axis for j in name}
        parts[name] = Part(name, NAMES[name], origin, axis, (layer-1)*h, h, color,
                           centers, radius*scale)
    for j, (lo, hi) in PAIR.items():
        require(LINKS[hi][1]-LINKS[lo][1] == 1, "Bad layer definition")
        parts[j] = Part(j, NAMES["pin"], p[j], 1+0j, (parts[lo].z+parts[hi].z)*.5,
                        2*h, "#506071", {j: 0j}, bore*.985)
    return parts, scale


def rounded_hull(sm, points, radius):
    """Exact tangent arcs around a line, triangle or convex polygon."""
    shape = MultiPoint([xy(v) for v in points]).convex_hull
    coords = orient(shape, sign=1.).exterior.coords[:-1] if shape.geom_type == "Polygon" else shape.coords
    verts = [complex(x, y) for x, y in coords]
    def at(v):
        return (v.real*.001, v.imag*.001, 0.)
    prev = [verts[-1]]+verts[:-1]
    normals = [-1j*unit(b-a)*radius for a, b in zip(prev, verts)]
    for a, b, n1, n2 in zip(prev, verts, normals, normals[1:]+normals[:1]):
        require(sm.CreateLine(*at(a+n1), *at(b+n1)) is not None, "Line failed")
        require(sm.CreateArc(*at(b), *at(b+n1), *at(b+n2), 1) is not None, "Arc failed")


def draw(sm, part, scale):
    def circle(p, r):
        ok = sm.CreateCircleByRadius(p.real*.001, p.imag*.001, 0., r*.001)
        require(ok is not None, "Circle failed")
    if part.name not in LINKS:
        circle(0j, part.radius)
        vertices = [rotation(j*math.pi/3)*1.63*scale for j in range(6)]
        for a, b in zip(vertices, vertices[1:]+vertices[:1]):
            require(sm.CreateLine(a.real*.001, a.imag*.001, 0., b.real*.001, b.imag*.001, 0.)
                    is not None, "Pin bore failed")
        return
    v = part.centers
    centers = list(v.values())
    if part.name == "AB":
        side = (1j if part.axis.imag >= 0 else -1j)*22*scale
        mount = [v[j]+side for j in "AB"]
        centers.extend(mount)
        for pt in mount:
            circle(pt, 2.25*scale)
    rounded_hull(sm, centers, part.radius)
    for j, center in v.items():
        circle(center, (3. if j != "T" else 1.85)*scale)
    if part.name == "AB":
        rounded_hull(sm, [pt*.5+v[j]*.5 for j, pt in zip("AB", mount)], 3*scale)
        return
    # A through slot lies wholly inside the convex profile. Keep webs at every bore.
    a, b = (v[j] for j in LINKS[part.name][0])
    r = part.radius*.34
    left, right = a.real+10*scale, b.real-10*scale
    for j in set(v)-set(LINKS[part.name][0]):
        if abs(v[j].imag) < r+6*scale:
            right = min(right, v[j].real-10*scale)
    if right-left > 4*scale:
        rounded_hull(sm, [complex(left), complex(right)], r)


def build_part(ss, spec, scale, path):
    from sw_part import sketch, extrude_midplane
    from sw_appearance import set_document_appearance
    from sw_connect import get_com_member as get
    from sw_sketch_quality import fully_define_sketch, inspect_model_sketches
    print("PART", spec.file, flush=True)
    m = ss.new_part()
    check_identity(ss.sw, m)
    with sketch(m, "Front Plane") as ref:
        sm = m.SketchManager
        old = sm.AddToDB
        try:
            sm.AddToDB = True
            draw(sm, spec, scale)
        finally:
            sm.AddToDB = old
        try:
            fully_define_sketch(m)
        except (ValueError, RuntimeError) as error:
            print("Sketch review required:", error, flush=True)
    boss = extrude_midplane(m, ref, spec.thickness*.001)
    require(boss is not None, "Extrusion failed: "+spec.file)
    boss.Name = spec.file+"_plate"
    m.ClearSelection2(True)
    require(set_document_appearance(m, spec.color), "Appearance failed")
    require(m.ForceRebuild3(False) and len(get(m, "GetBodies2", 0, False) or []) == 1,
            "Expected a rebuilt single solid")
    get(m, "ViewZoomtofit2")
    check_identity(ss.sw, m)
    require(ss.save(m, str(path)) and path.is_file(), "Save failed")
    report = inspect_model_sketches(m)
    ss.close(m)
    return report


def insert(m, parts, paths):
    from sw_connect import pythoncom, VARIANT
    arr = lambda typ, values: VARIANT(pythoncom.VT_ARRAY | typ, values)
    if hasattr(m, "_FlagAsMethod"):
        m._FlagAsMethod("AddComponents3")
    rows = [x for item in parts.values() for x in item.transform()]
    files = [str(paths[item.file]) for item in parts.values()]
    added = m.AddComponents3(arr(pythoncom.VT_BSTR, files), arr(pythoncom.VT_R8, rows),
                             arr(pythoncom.VT_BSTR, [""]*len(files)))
    require(len(added or []) == len(parts), "Component insertion failed")
    require(m.ForceRebuild3(False), "Insertion rebuild failed")


def transform(c):
    from sw_connect import get_com_member as get
    return list(get(c.Transform2, "ArrayData"))


def bind(m, parts, paths):
    from sw_connect import get_com_member as get
    components = list(get(m, "GetComponents", True) or [])
    require(len(components) == len(parts), "Missing component")
    result = {}
    for name, part in parts.items():
        wanted = part.transform()
        options = [(i, max(abs(x-y) for x, y in zip(transform(c), wanted)))
                   for i, c in enumerate(components)
                   if Path(get(c, "GetPathName")) == paths[part.file]]
        require(options, "Wrong reference: "+name)
        index, delta = min(options, key=lambda pair: pair[1])
        require(delta < 1e-5, f"Unexpected component pose: {name} {delta}")
        result[name] = components.pop(index)
    return result


def faces(c, part, scale):
    """Select real cylinder walls and planar faces by their local B-rep geometry."""
    from sw_assembly import get_assembly_entity, get_component_model
    from sw_connect import get_com_member as get
    model = get_component_model(c)
    bodies = list(get(model, "GetBodies2", 0, False) or [])
    require(len(bodies) == 1, "Missing link solid")
    found = {}
    for face in get(bodies[0], "GetFaces"):
        surf = get(face, "GetSurface")
        if get(surf, "IsCylinder"):
            x, y, _, _, _, _, r = get(surf, "CylinderParams")
            radius = part.radius if part.name not in LINKS else scale*3
            if abs(r*1000-radius) > .001:
                continue
            for key, center in part.centers.items():
                if key in PIVOTS and abs(complex(x, y)*1000-center) < .001:
                    found[key] = get_assembly_entity(c, face)
        elif get(surf, "IsPlane"):
            _, _, nz, _, _, z = get(surf, "PlaneParams")
            if abs(nz) > .9999 and abs(abs(z)*2000-part.thickness) < .001:
                found["+" if z > 0 else "-"] = get_assembly_entity(c, face)
    expected = (set(part.centers) & set(PIVOTS)) | {"+", "-"}
    require(set(found) == expected, f"Faces {part.name}: {set(found)} != {expected}")
    return found


def mate_parts(m, components, parts, scale):
    from sw_assembly import (select_entities_for_mate, add_mate5_checked,
                             SW_MATE_CONCENTRIC, SW_MATE_COINCIDENT,
                             get_component_feature_entity, iter_feature_tree)
    from sw_connect import get_com_member as get, create_empty_dispatch_variant
    for name, c in components.items():
        fixed = name == "AB"
        if bool(get(c, "IsFixed")) != fixed:
            m.ClearSelection2(True)
            require(c.Select4(False, create_empty_dispatch_variant(), False), "Cannot select "+name)
            get(m, "FixComponent" if fixed else "UnfixComponent")
            m.ClearSelection2(True)
        require(bool(get(c, "IsFixed")) == fixed, "Unexpected fixed state: "+name)
    f = {name: faces(c, parts[name], scale) for name, c in components.items()}
    def mate(first, second, concentric=False, lock=False):
        select_entities_for_mate(m, first, second)
        add_mate5_checked(m, SW_MATE_CONCENTRIC if concentric else SW_MATE_COINCIDENT,
                          align=2, lock_rotation=lock)
    for j in SEQUENCE:
        lo, hi = PAIR[j]
        print("JOINT", j, lo, hi, flush=True)
        if j not in "DG":
            mate(f[lo]["+"], f[hi]["-"])
        mate(f[lo][j], f[hi][j], True)
    for j, (_, hi) in PAIR.items():
        print("PIN", j, flush=True)
        mate(f[hi]["+"], f[j]["+"])
        mate(f[hi][j], f[j][j], True, True)
    # Keep a single editable driver so the native solver moves all passive links.
    datums = [get_component_feature_entity(components[n], "Top Plane") for n in ("AB", "ACF")]
    select_entities_for_mate(m, *datums)
    raw = driver_angle(parts)
    add_mate5_checked(m, 6, align=0, angle=abs(raw))
    driver = next(feature for feature, _ in iter_feature_tree(m)
                  if get(feature, "GetTypeName2") == "MatePlanarAngleDim")
    driver.Name = "Input_A"
    require(m.Parameter("D1@Input_A") is not None, "Input angle not found")
    m.ClearSelection2(True)
    require(m.ForceRebuild3(False), "Closed chain rebuild failed")


def world(part, tr, j):
    center = part.centers[j]
    return (center.real*complex(*tr[0:2])+center.imag*complex(*tr[3:5])
            +1000*complex(*tr[9:11]))


def closure(parts, components):
    transforms = {n: transform(c) for n, c in components.items()}
    errors = []
    for j, (lo, hi) in PAIR.items():
        a, b, pin = [world(parts[key], transforms[key], j) for key in (lo, hi, j)]
        errors.extend([abs(a-b), abs(a-pin)])
    for n, tr in transforms.items():
        errors.append(abs(tr[11]*1000-parts[n].z))
        require(abs(tr[8]-1) < 1e-6, "Tilted link: "+n)
    require(max(errors) < .002, f"Joint closure exceeds 2 µm: {max(errors)} mm")
    return max(errors), transforms


def driver_angle(parts):
    value = parts["AB"].axis/parts["ACF"].axis
    return math.atan2(value.imag, value.real)


def drive(ss, m, parts, components, angle_deg):
    """Move only ACF. SOLIDWORKS solves both loops and all uncommanded links."""
    target = parts["ACF"].transform(math.radians(angle_deg))
    dim = m.Parameter("D1@Input_A")
    base = driver_angle(parts)
    value = base-math.radians(angle_deg)
    require(value*base > 0 and abs(value) < math.pi, "Input crossed an angular singularity")
    dim.SystemValue = abs(value)
    require(m.ForceRebuild3(False), "Motion rebuild failed")
    error, tr = closure(parts, components)
    require(abs(float(dim.SystemValue)-abs(value)) < 1e-6, "Input angle readback mismatch")
    require(max(abs(x-y) for x, y in zip(target, tr["ACF"])) < 1e-5, "Input didn't move")
    tip = world(parts["EGT"], tr["EGT"], "T")
    moved = {n: max(abs(x-y) for x, y in zip(tr[n][:9], parts[n].transform()[:9]))
             for n in LINKS}
    return dict(input_delta_deg=angle_deg, tip_mm=[tip.real, -tip.imag],
                max_joint_residual_mm=error, rotation_matrix_delta=moved)


def verify_motion(ss, m, parts, components):
    check_identity(ss.sw, m)
    probe = drive(ss, m, parts, components, math.copysign(3., driver_angle(parts)))
    print("Probe", probe, flush=True)
    shifts = probe["rotation_matrix_delta"]
    require(shifts["AB"] < 1e-7 and min(v for n, v in shifts.items() if n != "AB") > .0001,
            "Unexpected movement: verify native mates")
    reset = drive(ss, m, parts, components, 0.)
    require(max(reset["rotation_matrix_delta"].values()) < 1e-5, "Return pose mismatch")
    return [probe, reset]


def validate_trace(pose, trace):
    n = trace["frame_count"]
    require(trace["video_sha256"] == pose.get("video_sha256") and
            trace["poses_mm"][pose["frame"]] == pose["points_mm"],
            "Pose and trace must come from the same tracking run")
    require(0 < trace["train_frames"] < n and trace["holdout"] == n-trace["train_frames"],
            "Invalid validation split")
    require(all(len(trace[key]) == n for key in ("tracks", "reconstruction", "input_ac_deg", "poses_mm")),
            "Frame count mismatch")
    require(trace["mm_per_px"] > 0 and trace["fps"] > 0 and
            all(math.isfinite(a) for a in trace["input_ac_deg"]), "Invalid input angle or scale")


def replay_trace(ss, m, parts, components, trace):
    """Run the measured AC input through the saved mates and read every position back.

    Fit and tracking data are used for checks only, never as follower commands.
    """
    ref = math.degrees(math.atan2(parts["ACF"].axis.imag, parts["ACF"].axis.real))
    base = math.degrees(driver_angle(parts))
    fps, mm_per_px = trace["fps"], trace["mm_per_px"]
    start = complex(*trace["reconstruction"][0]["A"])
    split = trace["train_frames"]
    frames = []
    previous = 0.

    def step(goal):
        nonlocal previous
        # Aim at the adjacent solution branch by approaching in small increments.
        count = max(1, math.ceil(abs(goal-previous)/4.))
        for k in range(1, count+1):
            result = drive(ss, m, parts, components, previous+(goal-previous)*k/count)
        previous = goal
        return result

    for i, angle in enumerate(trace["input_ac_deg"]):
        check_identity(ss.sw, m)
        # SW rotates counterclockwise in XY, image angles increase clockwise.
        command = math.remainder(-angle-ref, 360.)
        state = step(command)
        err, transforms = closure(parts, components)
        actual = {key: world(parts[key], transforms[key], key).conjugate() for key in PIVOTS}
        actual["T"] = world(parts["EGT"], transforms["EGT"], "T").conjugate()
        analytic = trace["poses_mm"][i]
        worst = max(abs(point-complex(*analytic[j])) for j, point in actual.items())
        require(worst < .002, f"Native solver differs from fitted branch at frame {i}")
        observed = complex(*trace["tracks"][i]["T"])
        error_px = abs(start+actual["T"]/mm_per_px-observed)
        frames.append(dict(frame=i, seconds=i/fps, angle_ac_deg=angle,
                           split="train" if i < split else "holdout", drive_deg=abs(base-command),
                           points_mm={key: xy(p) for key, p in actual.items()},
                           tip_error_px=error_px, max_reference_delta_mm=worst,
                           max_joint_residual_mm=max(err, state["max_joint_residual_mm"])))
        if i % 30 == 0:
            print("Native frame", i, "tip residual (px)", error_px, flush=True)
    step(0.)
    rmse = math.sqrt(sum(row["tip_error_px"]**2 for row in frames[split:])/(len(frames)-split))
    return dict(input="D1@Input_A from AC only", source=trace.get("source", "unspecified"),
                video_sha256=trace["video_sha256"], frame_count=len(frames), holdout=len(frames)-split,
                drive_min_deg=min(row["drive_deg"] for row in frames),
                drive_max_deg=max(row["drive_deg"] for row in frames),
                holdout_tip_rmse_px=rmse, holdout_tip_rmse_mm=rmse*mm_per_px,
                max_reference_delta_mm=max(row["max_reference_delta_mm"] for row in frames),
                scope="Image reprojection under a planar model. Not manufacturing accuracy.",
                coordinates="mm from A, +X right, +Y down", frames=frames)


def view(sw, m, yaw=0., pitch=0., fit=True):
    from sw_connect import get_com_member as get
    from sw_assembly import create_math_transform
    a, b = math.radians(yaw), math.radians(pitch)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    values = [ca, -sa*sb, sa*cb, 0., cb, sb, -sa, -ca*sb, ca*cb, 0., 0., 0., 1., 0., 0., 0.]
    m.ActiveView.Orientation3 = create_math_transform(sw, values)
    if fit:
        get(m, "ViewZoomtofit2")
    get(m, "GraphicsRedraw2")


def screenshot(m, path):
    bmp = path.with_suffix(".bmp")
    require(not bmp.exists() and m.SaveBMP(str(bmp), 2560, 1440), "Preview failed")
    with Image.open(bmp) as src:
        require(src.size == (2560, 1440), "Preview size mismatch")
        src.save(path)
    bmp.unlink()


def run(ss, pose, out, report, trace=None):
    from sw_connect import get_com_member as get
    from sw_assembly import inspect_native_mates
    from sw_sketch_quality import inspect_model_sketches
    from sw_assembly import get_component_model
    require(not get(ss.sw, "GetDocuments"), "Use an empty SOLIDWORKS session")
    parts, scale = design(pose)
    report["layout"] = dict(scale=scale, thickness_mm=4*scale, bore_diameter_mm=6*scale,
                            pin_diameter_mm=5.91*scale, pivot_layers=PAIR,
                            link_local_centers_mm={n: {j: xy(x) for j, x in parts[n].centers.items()}
                                                   for n in LINKS})
    paths = {name: out/(name+".SLDPRT") for name in NAMES.values()}
    for key in NAMES:
        part = parts[key if key != "pin" else "A"]
        build_part(ss, part, scale, paths[part.file])
    assembly = out/"SixBar_Finger.SLDASM"
    m = ss.new_assembly()
    check_identity(ss.sw, m)
    insert(m, parts, paths)
    components = bind(m, parts, paths)
    mate_parts(m, components, parts, scale)
    bind(m, parts, paths)
    if get(m, "GetLightSourceCount"):
        m.SetAmbientLightProperties(m.GetLightSourceName(0), .82, .68, .35, 16777215, True, False)
    view(ss.sw, m, -26, 16)
    check_identity(ss.sw, m)
    require(ss.save(m, str(assembly)) and assembly.is_file(), "Assembly save failed")
    ss.close(m)
    m = ss.open(str(assembly), read_only=True, silent=True)
    check_identity(ss.sw, m)
    require(m.ForceRebuild3(False), "Reopen rebuild failed")
    components = bind(m, parts, paths)
    report["instances"] = len(components)
    report["sketches"] = {}
    for n in [*LINKS, "A"]:
        faces(components[n], parts[n], scale)
        report["sketches"][parts[n].file] = inspect_model_sketches(get_component_model(components[n]))
    checks = inspect_native_mates(m)
    report["native_mates"] = checks
    require(checks["status"] == "pass" and len(checks["mates"]) == 27, "Mate count failed")
    report["driver"] = dict(parameter="D1@Input_A",
                            start_deg=math.degrees(abs(driver_angle(parts))))
    require(all(not item["suppressed"] and item["health"]["health_status"] == "healthy"
                and len(item["entities"]) == 2 for item in checks["mates"]), "Unhealthy mate")
    report["motion_test"] = verify_motion(ss, m, parts, components)
    if trace is not None:
        playback = replay_trace(ss, m, parts, components, trace)
        write_json(out/"cad_motion.json", playback)
        report["replay"] = {k: v for k, v in playback.items() if k != "frames"}
    bind(m, parts, paths)
    check_identity(ss.sw, m)
    step = assembly.with_suffix(".STEP")
    require(ss.export(m, str(step)) and step.is_file(), "STEP failed")
    with step.open("rb") as stream:
        require(b"ISO-10303-21" in stream.read(128), "STEP header missing")
    for name, yaw, pitch in [("front", 0, 0), ("oblique", -26, 16)]:
        view(ss.sw, m, yaw, pitch)
        screenshot(m, out/(name+".png"))
    ss.close(m)
    report["sha256"] = {p.name: digest(p) for p in [assembly, step, *paths.values()]}
    report["geometry_check"] = ("pass" if all(x["status"] == "pass"
                                             for x in report["sketches"].values()) else "review_required")


def build_linkage(pose_path, output, version=2025, motion=None):
    require(os.name == "nt", "Windows + SOLIDWORKS required")
    backend = backend_path()
    require((backend/"sw_session.py").is_file(), "Set SW_AUTOMATION_HOME to your solidworks-automation skill")
    sys.path.insert(0, str(backend))
    os.environ["SW_AUTO_INSTALL_DEPENDENCIES"] = "off"
    from sw_preflight import run_preflight
    from sw_session import SolidWorksSession
    from sw_process import solidworks_processes
    run_preflight(allow_install=False)
    pose = read_json(pose_path)
    design(pose)
    trace = read_json(motion) if motion is not None else None
    if trace is not None:
        validate_trace(pose, trace)
    out = fresh(output)
    report = dict(geometry_check="failed", visual_review="pending", pose=pose,
                  units="mm", source_sha256=digest(Path(pose_path)),
                  scope="Planar 6-bar demonstration only. Plate shapes, holes, pin stock and depths are assumed.")
    try:
        with exclusive():
            instances = solidworks_processes()
            require(instances is not None and len(instances) <= 1, "Check existing SOLIDWORKS sessions")
            require(not instances or version in instances.values(), "Different SOLIDWORKS version is active")
            with SolidWorksSession(version=version, wait_seconds=90, max_documents=24) as ss:
                run(ss, pose, out, report, trace)
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        write_json(out/"cad_check.json", report)
    print("Geometry:", report["geometry_check"], out, flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pose", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", type=int, default=2025)
    parser.add_argument("--motion", type=Path, help="Optional linkage.json from the same video run")
    args = parser.parse_args()
    build_linkage(args.pose, args.out, args.version, args.motion)
