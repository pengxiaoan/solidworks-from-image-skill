"""Fuse near-orthogonal silhouettes into the same feature plan used by trace/build."""
import hashlib
import math
import tempfile
from pathlib import Path
from types import SimpleNamespace

from plan import digest, outline, prepare, read_json, require, write_json
from recognize import load, segment, trace
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw
from shapely import affinity
from shapely.geometry import box
from shapely.ops import unary_union

DIRECTIONS = ("front", "back", "right", "left", "top", "bottom")


def face(args, view, work, width):
    """Use the exact same primitive fitting and pattern rules as one-photo jobs."""
    dest = work / view
    cfg = SimpleNamespace(**vars(args))
    cfg.input, cfg.out = getattr(args, view), dest
    cfg.span = cfg.crop = cfg.quad = cfg.face_size = cfg.bore = None
    cfg.turn = cfg.lines = False
    cfg.snap, cfg.width, cfg.thickness = 0, width, 1
    cfg.patterns = args.patterns and view == "front"
    trace(cfg, quiet=True)
    plan = read_json(dest / "plan.json")
    job = read_json(dest / "resolved.json")
    log = read_json(dest / "trace.json")
    record = dict(image=cfg.input.name, sha256=plan["source"]["sha256"],
                  mm_per_pixel=log["mm_per_pixel"], threshold=log["threshold"],
                  origin_px=log["origin_px"], source_size=plan["source"]["calibration"]["source_size"],
                  warnings=log["warnings"], size_mm=job["size_mm"][:2],
                  openings=len(log["profiles"])-1)
    return plan, job, record


def check_back(front, back, tolerance):
    """Compare the full outer curve and all openings, with X reversed on the back."""
    def shapes(job):
        return [outline(p) for f in job["features"] for p in f["profiles"]]
    a, b = shapes(front), [affinity.scale(p, -1, 1, origin=(0, 0)) for p in shapes(back)]
    require(len(a) == len(b), "正背面孔槽数量冲突，检查遮挡、盲孔和分割")
    errors = []
    for i, geom in enumerate(a):
        index = 0 if not i else min(range(len(b)), key=lambda j: geom.centroid.distance(b[j].centroid))
        other = b.pop(index)
        deviation = geom.boundary.hausdorff_distance(other.boundary)
        size = max(geom.bounds[2]-geom.bounds[0], geom.bounds[3]-geom.bounds[1])
        limit = tolerance * min(front["size_mm"][:2]) if not i else min(
            tolerance * min(front["size_mm"][:2]), .25 * size)
        require(deviation <= limit,
                f"正背面轮廓 {i} 水平镜像后偏差 {deviation:.3f} mm，超过 {limit:.3f} mm，检查朝向或孔位")
        errors.append(deviation)
    return errors


def side(args, view, work):
    """Canonical side image: columns front to back, rows +axis to -axis."""
    cfg = SimpleNamespace(input=getattr(args, view), width=None, quad=None, face_size=None,
                          crop=None, span=None, lines=False, min_area=args.min_area,
                          threshold=args.threshold)
    gray, _, _, _ = load(cfg)
    entries, threshold, warnings = segment(gray, cfg)
    require(len(entries) == 1, f"{view} 有侧向开口，需另建侧孔或改用环拍参考")
    contour = entries[0][0]
    x, y, w, h = cv.boundingRect(contour)
    mask = np.zeros((h, w), np.uint8)
    cv.drawContours(mask, [contour], -1, 1, -1, offset=(-x, -y))
    if view == "left":
        mask = mask[:, ::-1]
    elif view == "top":
        mask = mask.T[::-1, ::-1]
    elif view == "bottom":
        mask = mask.T[::-1, :]
    n, d = mask.shape
    low, high = mask[::-1].argmax(axis=0), n - mask.argmax(axis=0)
    require(np.all(high-low == mask.sum(axis=0)), f"{view} 存在分叉或凹口，无法解释为连续台阶")
    # Pixel-edge intervals keep an N-pixel step exactly N pixels thick.
    bounds = np.stack((low, high), axis=1)
    jumps = np.flatnonzero(np.abs(np.diff(bounds, axis=0)).max(axis=1) > max(2, n*.012)) + 1
    edges = [0, *jumps.tolist(), d]
    require(len(edges) <= 14, f"{view} 台阶过多，请对齐视向或用 hull")
    spans = []
    for start, end in zip(edges, edges[1:]):
        samples = bounds[start:end]
        median = np.median(samples, axis=0)
        require(end-start >= 2 and np.max(abs(samples-median)) <= max(2, n*.012),
                f"{view} 含斜面、曲线或拍摄倾斜，需对齐照片或改用 hull")
        spans.append([start/d, end/d, *(median/n-.5).tolist()])
    thumb = Image.fromarray(gray).convert("RGB")
    thumb.thumbnail((900, 700))
    draw = ImageDraw.Draw(thumb)
    def pixel(depth, level):
        u, v = {"right": (depth, .5-level), "left": (1-depth, .5-level),
                "top": (level+.5, 1-depth), "bottom": (level+.5, depth)}[view]
        return ((x+w*u)*thumb.width/gray.shape[1], (y+h*v)*thumb.height/gray.shape[0])
    for a, b, lo, hi in spans:
        draw.line([pixel(a,lo), pixel(b,lo), pixel(b,hi), pixel(a,hi), pixel(a,lo)],
                  fill="#00ad83", width=2)
    thumb.save(work / (view+".png"))
    return dict(image=cfg.input.name, sha256=digest(cfg.input), threshold=threshold,
                bbox_px=[x,y,w,h], source_size=list(gray.shape[::-1]),
                warnings=warnings, shared_axis="Y" if view in ("right","left") else "X",
                shared_px=n, depth_px=d, spans=spans)


def layers(sides, tolerance):
    """Intersect orthogonal projections at each shared depth break."""
    breaks = sorted((span[1], 1/s["depth_px"]) for s in sides.values() for span in s["spans"][:-1])
    groups = []
    for point, pitch in breaks:
        if groups and point - groups[-1][0][0] <= max(pitch, groups[-1][0][1])*.75:
            groups[-1].append((point, pitch))
        else:
            groups.append([(point, pitch)])
    edges = [0, *(sum(p for p, _ in g)/len(g) for g in groups), 1]
    regions = []
    for start, end in zip(edges, edges[1:]):
        ranges = {}
        for view, s in sides.items():
            axis = s["shared_axis"]
            lo, hi = next((lo,hi) for a,b,lo,hi in s["spans"] if a <= (start+end)/2 < b)
            if axis in ranges:
                require(max(abs(lo-ranges[axis][0]), abs(hi-ranges[axis][1])) <= tolerance,
                        f"{view} 台阶位置与对面照片冲突，检查前后方向")
            else:
                ranges[axis] = (lo,hi)
        regions.append((start,end,ranges.get("X",(-.5,.5)),ranges.get("Y",(-.5,.5))))
    return regions


def add_steps(plan, job, regions, axes, tolerance):
    if len(regions) == 1:
        return
    shape = job["features"][0]["profiles"][0]
    circular = shape["type"] == "circle"
    require(circular or (shape["type"] == "rect" and not shape["r"] and not shape["angle"]),
            "阶梯模式需正面为圆或轴对齐矩形，异形轮廓请改用环拍参考或分特征建模")
    width, height = job["size_mm"][:2]
    cuts = [outline(p) for f in job["features"][1:] for p in f["profiles"]]
    slabs, features = [], []
    def scaled(v):
        return f"={v:.12g}*S"
    for i, (a,b,(xl,xh),(yl,yh)) in enumerate(regions):
        if circular:
            spans = {"X":(xl,xh), "Y":(yl,yh)}
            diameters = [spans[axis][1]-spans[axis][0] for axis in sorted(axes)]
            require(all(abs(sum(spans[axis])) <= tolerance for axis in axes) and
                    max(diameters)-min(diameters) <= tolerance,
                    f"第 {i+1} 层与同轴圆台假设冲突，请检查偏心或侧向尺寸")
            fraction = sum(diameters)/len(diameters)
            if max(diameters) == 1:
                fraction = 1.
            slab = outline(dict(shape,d=width*fraction))
            profile = dict(type="circle", d=scaled(width*fraction))
        else:
            slab = box(xl*width,yl*height,xh*width,yh*height)
            profile = dict(type="rect", w=scaled((xh-xl)*width), h=scaled((yh-yl)*height),
                           x=scaled((xl+xh)*width/2), y=scaled((yl+yh)*height/2))
        require(all(slab.contains_properly(p) or slab.disjoint(p) for p in cuts),
                f"第 {i+1} 层边界切开了正面孔槽，检查视图、孔位与层宽")
        slabs.append(slab)
        features.append(dict(op="boss" if i else "base", name=f"阶梯层{i+1}",
                             z=f"=-{b:.14g}*T", depth=f"={b:.14g}*T-{a:.14g}*T",
                             profiles=[profile]))
    missing = outline(shape).symmetric_difference(unary_union(slabs)).area
    require(missing <= 1e-6*width*height, "侧面和顶面组合后与正面轮廓冲突，请核对层次和方向")
    plan["features"] = features + plan["features"][1:]
    plan["assumptions"].append("圆形正面与居中台阶按同轴圆柱分层，需核对各段外径。" if circular else
                               "各层按可见范围的矩形截面重建，未拍到的横向尺寸沿用正面全宽或全高。")


def montage(work, dest, views):
    canvas = Image.new("RGB", (960, 360*((len(views)+1)//2)), "#edf1f5")
    draw = ImageDraw.Draw(canvas)
    for i, view in enumerate(views):
        x, y = 480*(i%2), 360*(i//2)
        src = work/view/"overlay.png" if view in ("front","back") else work/(view+".png")
        with Image.open(src) as photo:
            photo.thumbnail((464, 312))
            canvas.paste(photo, (x+240-photo.width//2, y+175-photo.height//2))
        draw.text((x+14, y+336), view.upper(), fill="#193a50")
    canvas.save(dest/"overlay.png")


def reconstruct(args):
    paths = {v:getattr(args,v) for v in DIRECTIONS if getattr(args,v,None)}
    require("front" in paths and len(paths)>=2, "需提供正面及至少一个其他视图")
    require(len({p.resolve() for p in paths.values()})==len(paths), "不同视图不能重复使用同一个文件")
    require(0 < args.max_error <= .15, "--max-error 应大于 0 且不超过 0.15")
    require(math.isfinite(args.min_area) and args.min_area >= 1, "最小孔面积须为有限正数且至少 1 px²")
    for value in (args.width,args.thickness):
        require(value is None or (math.isfinite(value) and value>0), "宽度和厚度必须是正数")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        plan, front, rec = face(args, "front", work, args.width)
        sides = {v:side(args,v,work) for v in paths if v not in ("front","back")}
        for s in sides.values():
            s["mm_per_pixel"] = rec["size_mm"]["XY".index(s["shared_axis"])] / s["shared_px"]
            s["depth_mm"] = s["depth_px"] * s["mm_per_pixel"]
        depths = [s["depth_mm"] for s in sides.values()]
        if depths and args.width is None and args.thickness is not None:
            # The only known length lies on Z. Propagate its scale back to X and Y.
            ratio = args.thickness / float(np.median(depths))
            plan, front, rec = face(args, "front", work/"calibrated", 100*ratio)
            plan["params"]["Ref"].update(source="estimated",note="由已知厚度和跨视图比例反推正面宽度")
            for s in sides.values():
                s["mm_per_pixel"] *= ratio
                s["depth_mm"] *= ratio
            depths = [s["depth_mm"] for s in sides.values()]
        width, height = rec["size_mm"]
        depth = args.thickness or (float(np.median(depths)) if depths else 5.)
        readings = [*depths, depth]
        spread = (max(readings)-min(readings))/depth
        detail = "，".join(f"{v} {s['depth_mm']:.4g}" for v,s in sides.items())
        require(spread <= args.max_error+1e-10,
                f"厚度冲突（mm）：{detail}，目标 {depth:.4g}，相对差 {spread:.2%}，请核对照片方向或实测值")
        views = {"front":rec, **sides}
        if "back" in paths:
            _, back, rear = face(args, "back", work, width)
            rear["mirror_error_mm"] = check_back(front,back,args.max_error)
            views["back"] = rear
        identity = hashlib.sha256("".join(v+views[v]["sha256"] for v in sorted(views)).encode()).hexdigest()
        plan["source"] = dict(image=rec["image"], sha256=identity, pixel_fit=True,
                              view="multiview", views=views)
        plan["assumptions"] = ["按近似正投影对齐，各视图完整且物体姿态一致。正面闭合开口暂按贯穿处理。",
                               "像素拟合与跨视图推算为估计值，关键尺寸应实测。"]
        if args.width is None and not (depths and args.thickness):
            plan["assumptions"].append("缺少正面标尺，参考宽度暂用 100 mm。")
        if args.thickness is not None:
            t = dict(value=depth,source="given",note="实测前后总厚")
        elif depths:
            t = dict(value=f"={depth:.14g}*S",source="estimated",note="侧面或顶底面比例推算，随标尺变化")
        else:
            t = dict(value=depth,source="assumed",note="正背面无法推断厚度")
            plan["assumptions"].append("无侧面或顶底面，厚度暂取 5 mm。")
        plan["params"]["T"] = t
        plan["unknowns"] = ["内部空腔、遮挡区域、盲孔和沉孔深度"]
        for view, info in views.items():
            plan["assumptions"].extend(f"{view} {w}" for w in info["warnings"])
        if args.patterns:
            plan["assumptions"].append("正面孔阵列按拟合结果推定，请核对孔数、直径及间距。")
        regions = layers(sides, args.max_error)
        add_steps(plan, front, regions, {s["shared_axis"] for s in sides.values()}, args.max_error)
        plan["checks"] = dict(size=["=Ref", f"={height:.12g}*S", "=T"])
        job, dest = prepare(plan, args.out)
        montage(work, dest, views)
        write_json(dest/"multiview.json",dict(version=1,mode="reference", views=views,
                   sha256=identity, size_mm=job["size_mm"], depth_spread=spread,
                   max_error=args.max_error, layers=regions, assumptions=plan["assumptions"]))
        print("reference", ", ".join(views), "XYZ mm", *[round(v,4) for v in job["size_mm"]], dest)
        for note in plan["assumptions"]:
            print("-",note)
