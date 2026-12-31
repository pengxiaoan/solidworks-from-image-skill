"""Fixed-front radial mechanism GIF to measured pin geometry and held-out trajectories."""
import csv
import hashlib
import json

import numpy as np
from PIL import Image

from plan import fresh, require

TAU = 2 * np.pi
ANGLES = np.arange(7) * TAU / 7
AXES = np.column_stack([-np.sin(ANGLES), -np.cos(ANGLES)])
NAMES = ["C"] + [f"A{i}" for i in range(2, 8)] + [f"B{i}" for i in range(1, 8)]


def norm(x):
    return np.linalg.norm(x, axis=-1)


def refine(pixels, x, radius):
    """Trim interrupted outlines, including strokes from adjacent lines or text."""
    for width in (1.54, 1.18, .95, .93, .93, .93):
        offsets = pixels[np.abs(norm(pixels-x) - radius) < width] - x
        if len(offsets) < 9:
            break
        design = np.column_stack((2*offsets, np.ones(len(offsets))))
        delta = np.linalg.lstsq(design, np.sum(offsets**2, axis=1), rcond=None)[0]
        x = x + delta[:2]
    ring = pixels[abs(norm(pixels-x) - radius) < .9] - x
    angles = np.angle(ring[:, 0] + 1j * ring[:, 1]) % TAU
    return x, len(np.unique((angles*16/TAU).astype(int))), len(ring)


def detect(img, radius):
    # A dark outline on a light interior votes for a center on a half-pixel grid.
    pixels = np.column_stack(np.nonzero((img[:, :, 0] < 40) & (img[:, :, 1] < 40) &
                                       (img[:, :, 2] < 40)))[:, ::-1]
    require(140 <= len(pixels) <= 18000, "需浅底、黑色空心销孔的稀疏线图")
    size = int(np.ceil(radius+1))
    grid = np.arange(-size, size+.01, .5)
    dx, dy = np.meshgrid(grid, grid)
    distance = np.hypot(dx, dy)
    h, w = img.shape[:2]
    stride = 2*(w+2*size)
    base = 2*((pixels[:, 1]+size)*stride + pixels[:, 0]+size)
    votes = np.zeros(2*(h+2*size)*stride, np.int32)
    for mask, weight in [(abs(distance-radius) < .74, 1), (distance < radius-.95, -1)]:
        deltas = (2*dy[mask]*stride + 2*dx[mask]).astype(np.int32)
        for start in range(0, len(base), 1024):
            idx = (base[start:start+1024, None]+deltas).ravel()
            np.add.at(votes, idx, weight)
    peaks = np.flatnonzero(votes >= max(8, round(3.14*radius)))
    require(14 <= len(peaks) <= 40000, "圆心候选数量异常，请核对 --pin-radius-px")
    results = []
    for idx in peaks[np.argsort(-votes[peaks])]:
        pos = np.array([idx % stride, idx // stride])*.5 - size
        if any((pos[0]-c[0])**2 + (pos[1]-c[1])**2 < radius**2-.25 for c in results):
            continue
        local = pixels[(np.abs(pixels-pos) < size+1).all(axis=1)]
        xy, bins, n = refine(local, pos, radius+.02)
        results.append((*xy, bins, n))
        require(len(results) <= 120, "候选圆心过多，请先裁掉无关图形")
    candidates = np.array(results)
    good = candidates[(candidates[:, 2] >= 10) & (candidates[:, 3] >= 3*radius)]
    require(len(good) >= 14, "未找到完整的 14 个销心，请检查标记、遮挡及半径")
    return good


def cluster(candidates, mark_radius):
    """Look for the center with six surrounding candidates of a common radius."""
    xy = candidates[:, :2]
    distance = norm(xy[:, None]-xy[None, :])
    quality = candidates[:, 2] + .25*np.minimum(23, candidates[:, 3])
    centers, neighbors = np.where(distance > 3.8*mark_radius)
    require(len(centers) > 0, "主杆周围缺少独立的小销孔")
    signed = distance[centers]-distance[centers, neighbors, None]
    delta = abs(signed)
    w = np.maximum(0, 1 - (delta / 2)**2)
    # A second near-equidistant group may be the seven much more distant
    # wrist pins. It encloses the entire satellite cluster, not just the hub.
    score = w @ quality + quality[centers] - abs(w.sum(axis=1)-6)*3
    score[np.sum(signed < -2, axis=1) >= 6] = -np.inf
    require(np.isfinite(score).any(), "副杆销孔的分布半径不明确")
    j = np.argmax(score)
    k = centers[j]
    mask = delta[j] < 1.65
    require(mask.sum() >= 6, "未找到六个同圆副杆销心")
    return k, float(np.median(distance[k, mask]))


def label(candidates, hub, radius, origin):
    """Use radial axes and each image's own pin cluster, never predicted B points."""
    xy = candidates[:, :2]
    score = candidates[:, 2] + .25*np.minimum(23, candidates[:, 3])
    rel = xy - origin
    along = rel @ AXES.T
    side = abs(rel @ np.column_stack((-AXES[:, 1], AXES[:, 0])).T)
    delta = xy - xy[hub]
    valid = (along > radius*1.6) & (side < 2.5) & (norm(delta)[:, None] > radius*2)
    require(valid.any(axis=0).all(), "七条中心线上未识别出完整活塞销")
    pistons = np.argmax(np.where(valid, score[:, None]-side*3, -np.inf), axis=0)
    up = delta[pistons[0]] / norm(delta[pistons[0]])
    targets = radius * (AXES[1:] @ np.array([[-up[1], up[0]], [-up[0], -up[1]]]))
    distances = norm(delta[:, None]-targets[None, :])
    require((distances.min(axis=0) < 3).all(), "六个副杆铰点与主杆方位不符")
    roots = np.argmin(distances, axis=0)
    chosen = np.r_[hub, roots, pistons]
    require(len(set(chosen)) == 14, "存在重复销心，无法区分铰点")
    return candidates[chosen]


def origin_fit(centers):
    design = np.column_stack([2*centers, np.ones(len(centers))])
    fit, _, rank, _ = np.linalg.lstsq(design, np.sum(centers**2, axis=1), rcond=None)
    require(rank == 3, "曲柄各位置不足以确定旋转中心")
    return fit[:2]


def read_gif(path, marker):
    with Image.open(path) as image:
        require(image.format == "GIF", "radial 需要七缸机构正视 GIF")
        w, h = image.size
        count = image.n_frames
        require(24 <= count <= 721 and w*h <= 4000000, "支持 24–720 个有效姿态，每帧最多 400 万像素")
        print(f"01  读取 {path.name}  ·  {w} × {h}  ·  {count} 帧", flush=True)
        image.seek(0)
        first = image.convert("RGB").tobytes()
        image.seek(count-1)
        duplicate = first == image.convert("RGB").tobytes()
        unique = count - int(duplicate)
        require(unique % 2 == 0, "去除相同末帧后，请提供偶数帧的等角步进完整一圈")
        half = unique // 2
        interval = []
        identified = []
        for i in range(unique):
            image.seek(i)
            interval.append(image.info.get("duration"))
            try:
                c = detect(np.asarray(image.convert("RGB")), marker)
                k, r = cluster(c, marker)
                identified.append((c, k, r))
            except ValueError as exc:
                raise ValueError(f"第 {i+1} 帧识别失败，{exc}") from exc
            if i + 1 == half:
                print(f"    已读取前半圈  ·  {half} 帧  ·  开始提取验证帧的销心", flush=True)
        require(len(set(interval)) == 1, "动画帧时长不同，请先整理为等帧率、等角步进")
    origin = origin_fit(np.array([c[k, :2] for c, k, _ in identified[:half]]))
    obs = []
    for i, (c, k, r) in enumerate(identified):
        try:
            obs.append(label(c, k, r, origin))
        except ValueError as exc:
            raise ValueError(f"第 {i+1} 帧标记失败，{exc}") from exc
    if duplicate:
        obs.append(obs[0])
    info = dict(title=path.name, width=w, height=h, frame_count=count, frame_duration_ms=interval[0],
                unique_rotation_frames=unique, duplicate_end=duplicate)
    with path.open("rb") as f:
        info["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    return np.array(obs), info


def predict(p, n):
    x, y, r, master, slave, bolt, start, step = p
    origin = np.array([x, y])
    theta = start + np.arange(n)*step
    require(master > r > 0 and min(master, slave) > bolt >= 0, "杆长或分销半径与曲柄位置不相容")
    center = origin + r*np.column_stack([np.sin(theta), np.cos(theta)])
    tilt = np.arcsin(r/master * np.sin(theta))
    a = tilt[:, None] + ANGLES
    roots = center[:, None, :] + bolt*np.stack([-np.sin(a), -np.cos(a)], axis=-1)
    roots[:, 0] = center
    v = roots-origin
    z = (v*AXES).sum(axis=-1)
    d2 = z**2 + np.r_[master, np.full(6, slave)]**2 - (v*v).sum(axis=-1)
    require(np.all(d2 > 0), "活塞销与连杆没有可行交点")
    sliders = origin + AXES*(z+np.sqrt(d2))[:, :, None]
    return np.concatenate([roots, sliders], axis=1)


def fit(train):
    """Estimate from measured pin centers then refine all eight variables by Gauss-Newton."""
    c = train[:, 0]
    origin = origin_fit(c)
    radius = norm(c-origin).mean()
    rods = norm(train[:, :7]-train[:, 7:])
    bolt = norm(train[:, 1:7]-train[:, :1]).mean()
    angles = np.unwrap(np.arctan2(c[:, 0]-origin[0], c[:, 1]-origin[1]))
    step, start = np.polyfit(np.arange(len(c)), angles, 1)
    require(abs(abs(step)*len(c)-np.pi) < .05, "前段轨迹未覆盖等步长半圈")
    p = np.r_[origin, radius, rods[:, 0].mean(), rods[:, 1:].mean(), bolt, start, step]
    for _ in range(12):
        model = predict(p, len(c))
        jacobian = np.column_stack([((predict(p+d, len(c))-model)/1e-6).ravel()
                                    for d in np.eye(8)*1e-6])
        dp = np.linalg.lstsq(jacobian, (train-model).ravel(), rcond=None)[0]
        p += dp
        if norm(dp) < 1e-8:
            break
    require(np.sqrt(np.mean((train-predict(p, len(c)))**2)) < 1.25,
            "前半圈拟合残差过大，请核对 14 个销心及运动拓扑")
    return p


def nominal(p, n, crank_mm):
    """Preserve scale, snap dimensions only within about 0.2 px of a whole millimetre."""
    q = p.copy()
    scale = crank_mm / p[2]
    for j in (3, 4, 5):
        mm = p[j] * scale
        if round(mm) > 0 and abs(mm-round(mm)) <= .2*scale:
            q[j] = round(mm) / scale
    q[-1] = np.copysign(TAU/n, p[-1])
    initial = np.degrees(q[-2])
    if abs(initial-round(initial)) < .05:
        q[-2] = np.radians(round(initial))
    return q


def parameters(p, crank_mm):
    x, y, r, main, slave, bolt, start, step = p
    scale = crank_mm/r
    return dict(O_px=[x, y], R_px=r, master_px=main, slave_px=slave, satellite_px=bolt,
                theta0_deg=np.degrees(start), step_deg=np.degrees(step), mm_per_pixel=scale,
                scale_reference="crank radius supplied by caller, not inferred from pixels",
                R_mm=crank_mm, master_mm=scale*main, slave_mm=scale*slave, satellite_mm=scale*bolt)


def stats(points):
    return dict(count=points.size, mean=points.mean(), max=points.max(),
                p95=np.quantile(points, .95), rmse=np.sqrt((points**2).mean()))


def summary(errors, n):
    check = errors[n//2:n]
    b = check[:, 7:]
    i, j = np.unravel_index(np.argmax(b), b.shape)
    return dict(test_pistons=stats(b),
                test_pistons_worst=dict(frame=int(i+n//2), name=NAMES[7+j]),
                test_by_piston={NAMES[k]: stats(check[:, k]) for k in range(7, 14)},
                test_crank=stats(check[:, 0]), test_satellites=stats(check[:, 1:7]),
                test_all=stats(check), fit_pistons=stats(errors[:n//2, 7:]))


def plain(obj):
    if isinstance(obj, np.ndarray):
        return plain(obj.tolist())
    if isinstance(obj, (tuple, list)):
        return [plain(x) for x in obj]
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return round(float(obj), 7)
    return obj


def solve(data, info, crank_mm):
    n = info["unique_rotation_frames"]
    half = n//2
    obs = data[:, :, :2]
    p = fit(obs[:half])
    model = nominal(p, n, crank_mm)
    direct = model.copy()
    direct[4], direct[5] = direct[3], 0
    models = {"fit": p, "film": model, "alternate_equal_rods": direct}
    tracks = {k: predict(v, len(obs)) for k, v in models.items()}
    errors = {k: norm(y-obs) for k, y in tracks.items()}
    metrics = {k: summary(e, n) for k, e in errors.items()}
    # A direct-link model has no satellite pins. Only its pistons can be compared.
    metrics["alternate_equal_rods"] = {k: v for k, v in metrics["alternate_equal_rods"].items()
                                       if "piston" in k}
    conv = dict(xy="pixel centers, upper left=(0,0), +x right, +y down", id_order=NAMES,
                C="crank pin", B1="top, then counterclockwise", crank_angle_deg="CCW from bottom",
                error="Euclidean distance in original pixels", fit_frames_inclusive=[0, half-1],
                test_frames_inclusive=[half, n-1], ignored_duplicate_frame=n if len(obs)>n else None)
    report = dict(source=info, conventions=conv, metrics=metrics, frames=[])
    for key, values in models.items():
        report[key] = parameters(values, crank_mm)
    ms = info["frame_duration_ms"]
    for i in range(len(obs)):
        role = "fit" if i < half else "test" if i < n else "duplicate"
        report["frames"].append(dict(
            i=i, t_s=i*ms/1000 if ms else None, split=role,
            theta_deg=np.degrees(model[6]+i*model[7]), obs=obs[i],
            film=tracks["film"][i], err=errors["film"][i],
            fit=tracks["fit"][i], fit_err=errors["fit"][i],
            equal_rods_B=tracks["alternate_equal_rods"][i, 7:],
            equal_rods_B_err=errors["alternate_equal_rods"][i, 7:],
            circle_bins=data[i, :, 2].astype(int), circle_pixels=data[i, :, 3].astype(int)))
    return plain(report)


def write_data(dest, report):
    with (dest/"measurements.csv").open("x", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(("frame,split,theta_deg,pin,measured_x,measured_y,film_x,film_y,film_error_px,"
                    "fit_x,fit_y,fit_error_px,equal_rods_x,equal_rods_y,equal_rods_error_px,"
                    "occupied_angular_bins,outline_pixels").split(","))
        for row in report["frames"]:
            for j, pin in enumerate(NAMES):
                alt = [*row["equal_rods_B"][j-7], row["equal_rods_B_err"][j-7]] if j>=7 else [""]*3
                w.writerow([row["i"], row["split"], row["theta_deg"], pin, *row["obs"][j],
                            *row["film"][j], row["err"][j], *row["fit"][j], row["fit_err"][j],
                            *alt, row["circle_bins"][j], row["circle_pixels"][j]])
    config = dict(topology="radial-7", master_cylinder=1, cylinder_count=7,
                  cylinder_axis_deg_ccw_from_top=plain(np.degrees(ANGLES)),
                  model=report["film"], unsnapped_fit=report["fit"],
                  validation_px=report["metrics"]["film"]["test_pistons"],
                  scope="Planar center distances only. Axial depth, bore and housing unknown.")
    for name, payload in (("measurement.json", report), ("parameters.json", config)):
        with (dest/name).open("x", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=None if name=="measurement.json" else 2,
                      allow_nan=False)


def reconstruct(args):
    require(np.isfinite(args.crank_radius) and args.crank_radius > 0, "曲柄半径必须为正数，单位 mm")
    require(2.5 <= args.pin_radius_px <= 8, "标记圆半径需在 2.5–8 像素内")
    require(args.input.is_file(), f"找不到输入动图 {args.input}")
    if not args.data_only:
        try:
            from radial_preview import write_preview
            import ezdxf
        except ImportError as exc:
            raise ValueError("导出 DXF 需要 ezdxf，请安装 ezdxf 或用 --data-only 输出数据") from exc
    dest = fresh(args.out)
    data, info = read_gif(args.input, args.pin_radius_px)
    n = info["unique_rotation_frames"] // 2
    print(f"02  识别 14 个销心  ·  前 {n} 帧拟合  ·  后 {n} 帧独立复核", flush=True)
    report = solve(data, info, args.crank_radius)
    dims = report["film"]
    print(f"03  曲柄半径 {dims['R_mm']:g} mm（输入）  ·  主杆 {dims['master_mm']:g} mm"
          f"  ·  副杆 {dims['slave_mm']:g} mm  ·  分销圆半径 {dims['satellite_mm']:g} mm", flush=True)
    err = report["metrics"]["film"]["test_pistons"]
    print(f"04  核对 {err['count']} 个活塞销位置  ·  平均 {err['mean']:.2f} px"
          f"  ·  最大 {err['max']:.2f} px", flush=True)
    write_data(dest, report)
    if not args.data_only:
        write_preview(dest, report)
        print("05  导出 radial.dxf  ·  radial.html")
    print(f"建模参数与轨迹数据已保存到 {dest}")
