"""Reference visual hull from level, known-azimuth photographs. No CAD session."""
from itertools import combinations, permutations, product
import math
from pathlib import Path
import struct
from types import SimpleNamespace

from plan import Image, digest, fields, finite, fresh, read_json, require, write_json
from recognize import cv, load, np, segment


def silhouette(path, spec, n, height):
    """Normalize Y by object height. X is measured relative to the turntable axis."""
    threshold = spec.get("threshold")
    require(threshold is None or type(threshold) is int, "threshold 应为 0 至 255 的整数")
    options = SimpleNamespace(input=path, width=None, span=None, quad=None, face_size=None,
                              crop=None, lines=False, threshold=threshold, min_area=4)
    gray, _, _, _ = load(options)
    entries, used, warnings = segment(gray, options)
    x, y, w, h = cv.boundingRect(entries[0][0])
    axis = finite(spec.get("axis_px", x+(w-1)/2))
    require(0 <= axis < gray.shape[1], "axis_px 须在原图范围内")
    # Drawing all contours together preserves holes by the even-odd rule.
    mask = np.zeros((h,w), np.uint8)
    cv.drawContours(mask, [c for c,_ in entries], -1, 255, -1, offset=(-x,-y))
    width = w*n/h
    require(2 <= width <= 1024, "视图相对高度过宽或过细，请调整 resolution 或改用分件建模")
    target = cv.resize(mask, (round(width),n), interpolation=cv.INTER_AREA)[::-1] >= 128
    require(target.any(), "分辨率过低，未保留实体轮廓")
    left = (x-.5-axis)*n/h
    report = dict(image=spec["image"], sha256=digest(path), azimuth=spec["azimuth"],
                  axis_px=axis, axis_source="given" if "axis_px" in spec else "bbox_center",
                  bbox_px=[x,y,w,h], mm_per_pixel=height/h, threshold=used, warnings=warnings)
    return target, (left,left+width), report


def grid(directions, limits, n):
    """The intersection of all silhouette strips bounds X/Z, even without 0°/90°."""
    points = []
    for i,j in combinations(range(len(directions)),2):
        matrix = directions[[i,j]]
        if abs(np.linalg.det(matrix)) > 1e-6:
            points.extend(np.linalg.solve(matrix, np.array(list(product(limits[i],limits[j]))).T).T)
    points = np.asarray(points)
    projected = points @ directions.T
    valid = ((projected >= limits[:,0]-1e-6) & (projected <= limits[:,1]+1e-6)).all(axis=1)
    require(valid.any(), "视图范围没有交集，请核对 azimuth 与 axis_px")
    lo,hi = points[valid].min(axis=0),points[valid].max(axis=0)
    size = np.rint(hi-lo).astype(int)
    require(min(size)>=2 and size[0]*size[1]*n <= 12_000_000,
            "交集过薄或网格过大，请调整角度、轴线或 resolution")
    # Voxel centres in units of the sample pitch. The object sits on Y=0.
    origin = (lo+hi-size+1)/2
    x,z = [np.arange(length)+start for length,start in zip(size,origin)]
    return x[:,None],z[None,:]


def carve(views, directions, limits, n, dest):
    x,z = grid(directions,limits,n)
    occupied = np.ones((n,x.size,z.size), dtype=bool)

    def columns(i):
        lo,hi = limits[i]
        c,s = directions[i]
        columns = views[i][0].shape[1]
        index = np.floor((c*x+s*z-lo)*columns/(hi-lo)).astype(int)
        # Last column is a background sentinel for out-of-bounds samples.
        return np.where((index<0)|(index>=columns),columns,index)

    for i,(mask,_,_) in enumerate(views):
        occupied &= np.pad(mask,((0,0),(0,1)))[:,columns(i)]

    for i,(mask,_,report) in enumerate(views):
        index = columns(i)
        reprojection = np.zeros_like(mask)
        for row,layer in zip(reprojection,occupied):
            row[index[layer]] = True
        matched = mask & reprojection
        report["iou"] = float(matched.sum() / (mask|reprojection).sum())
        report["overlay"] = f"view_{i+1:02d}.png"
        rgb = np.full((*mask.shape,3), (241,245,249), np.uint8)
        rgb[mask] = (219,63,49)
        rgb[matched] = (24,132,110)
        scale = max(1,640//max(mask.shape))
        Image.fromarray(rgb[::-1]).resize((mask.shape[1]*scale,n*scale),Image.Resampling.NEAREST).save(dest/report["overlay"])
    return occupied.transpose(1,0,2), np.array([x[0,0],.5,z[0,0]])


# A globally consistent six-tetrahedron split avoids open seams and edge-only
# contacts of naive cube-face meshes. Interpolate half way through each crossing.
CORNERS = np.array(list(product((0,1),repeat=3)))
RECORD = np.dtype([("normal","<f4",3),("vertices","<f4",(3,3)),("attr","<u2")])


def triangles(code):
    result = []
    for i,j in permutations((1,2,4),2):
        tetra = [0,i,i+j,7]
        inside = [k for k in tetra if code & (1<<k)]
        outside = [k for k in tetra if k not in inside]
        if not inside or not outside:
            continue
        pairs = list(product(inside,outside))
        if len(pairs)==4:
            pairs[2],pairs[3] = pairs[3],pairs[2]  # cyclic order on a quadrilateral
        mid = [(CORNERS[a]+CORNERS[b])/2 for a,b in pairs]
        outward = CORNERS[outside[0]]-CORNERS[inside[0]]
        for k in range(1,len(mid)-1):
            a,b,c = mid[0],mid[k],mid[k+1]
            if np.cross(b-a,c-a) @ outward < 0:
                b,c = c,b
            result.append([a,b,c])
    return np.array(result)


def mesh(path, solid, origin, pitch):
    padded = np.pad(solid.astype(np.uint8),1)
    nx,ny,nz = np.array(solid.shape)+1
    codes = np.zeros((nx,ny,nz),dtype=np.uint8)
    for i,(x,y,z) in enumerate(CORNERS):
        codes |= padded[x:x+nx,y:y+ny,z:z+nz] << i
    active = np.flatnonzero((codes!=0)&(codes!=255))
    require(0<len(active)<=600_000, "网格边界为空或过于复杂，请降低 resolution 或清理背景")
    cases = codes.ravel()[active]
    active = active[np.argsort(cases)]
    values,counts = np.unique(cases,return_counts=True)
    shapes = [triangles(int(v)) for v in values]
    total = sum(len(t)*int(c) for t,c in zip(shapes,counts))
    require(total<=3_000_000, "网格三角形过多，请降低 resolution")
    lo,hi = np.full(3,np.inf),np.full(3,-np.inf)
    with path.open("xb") as f:
        f.write(struct.pack("<80sI", b"Reference visual hull in mm, Y up",total))
        cursor = 0
        for shape,count in zip(shapes,counts):
            indices = active[cursor:cursor+count]
            cursor += count
            for start in range(0,len(indices),8192):
                cells = np.stack(np.unravel_index(indices[start:start+8192],codes.shape),axis=1)
                verts = (cells[:,None,None,:]+shape+origin-1).reshape(-1,3,3)*pitch
                lo = np.minimum(lo,verts.min(axis=(0,1)))
                hi = np.maximum(hi,verts.max(axis=(0,1)))
                normals = np.cross(verts[:,1]-verts[:,0],verts[:,2]-verts[:,0])
                data = np.zeros(len(verts),dtype=RECORD)
                data["vertices"] = verts
                data["normal"] = normals/np.linalg.norm(normals,axis=1)[:,None]
                f.write(data.tobytes())
    require(path.stat().st_size==84+50*total, "STL 写入不完整")
    return dict(file=path.name, sha256=digest(path), triangles=total, size_mm=(hi-lo).tolist(),
                bounds_mm=[lo.tolist(),hi.tolist()])


def reconstruct(args):
    manifest = Path(args.input)
    cfg = read_json(manifest)
    fields(cfg,"version name height_mm height_source resolution views","version name views")
    require(type(cfg["version"]) is int and cfg["version"]==1, "仅支持 version=1")
    require(isinstance(cfg["name"],str) and 1<=len(cfg["name"].strip())<=60,"name 应为 1 至 60 字符")
    n = cfg.get("resolution",96)
    height = finite(cfg.get("height_mm",100))
    require("height_source" not in cfg or ("height_mm" in cfg and cfg["height_source"] in ("given","estimated")),
            "height_source 须与 height_mm 一起提供，且只能为 given 或 estimated")
    require(type(n) is int and 32<=n<=160 and height>0,"resolution 为 32 至 160 的整数，height_mm 须为正")
    specs = cfg["views"]
    require(isinstance(specs,list) and 3<=len(specs)<=24, "需要 3 至 24 个水平视角")
    paths,angles = [],[]
    for item in specs:
        fields(item,"image azimuth axis_px threshold","image azimuth")
        require(isinstance(item["image"],str) and item["image"].strip(),"缺少图像路径")
        path = (manifest.parent/item["image"]).resolve()
        angle = finite(item["azimuth"])%360
        require(path not in paths and angle not in angles,"照片路径或拍摄角度重复")
        paths.append(path)
        angles.append(angle)
    a = np.asarray(angles)
    separation = abs((a[:,None]-a[None,:]+90)%180-90)
    require(any(separation[i,j]>=60 and np.minimum(separation[i],separation[j]).max()>=5
                for i,j in combinations(range(len(a)),2)),
            "视角不足。按 180° 周期需两方向相距至少 60°，第三方向距两者均至少 5°")
    views = []
    for path,spec in zip(paths,specs):
        try:
            views.append(silhouette(path,spec,n,height))
        except (OSError,ValueError) as err:
            raise ValueError(f"{path.name} 识图失败。{err}") from err
    dest = fresh(args.out)
    directions = np.stack([np.cos(np.deg2rad(a)),-np.sin(np.deg2rad(a))],axis=1)
    limits = np.array([lim for _,lim,_ in views])
    solid,origin = carve(views,directions,limits,n,dest)
    reports = [r for _,_,r in views]
    report = dict(name=cfg["name"], mode="reference", units="mm", height_mm=height,
                  height_source=cfg.get("height_source","given") if "height_mm" in cfg else "assumed",
                  resolution=n,pitch_mm=height/n, views=reports, min_iou_required=.85,
                  limitations=["水平近似正交，方位角和转轴需核实，默认各图外框水平居中。",
                               "轮廓交集仅为参考外形，遮挡、凹陷和内部细节不能由外影确定。",
                               "重投影比较采样点与归一化轮廓，不能证明尺寸精度或加工可用性。"])
    rejected = [r["image"] for r in reports if r["iou"]<.85]
    if rejected:
        report.update(status="conflict", rejected=rejected)
        write_json(dest/"hull.json",report)
        raise ValueError(f"视图重投影不一致 {rejected}。请检查转轴、角度、阈值或遮挡，见 {dest/'hull.json'}")
    report.update(status="review_required",mesh=mesh(dest/"reference.stl",solid,origin,height/n))
    write_json(dest/"hull.json",report)
    print("reference STL",dest/"reference.stl","XYZ mm",*[round(v,4) for v in report["mesh"]["size_mm"]])
    print("minimum IoU",round(min(r["iou"] for r in reports),4),"height",height,report["height_source"])
