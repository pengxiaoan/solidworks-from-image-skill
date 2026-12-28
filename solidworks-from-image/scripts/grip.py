"""Map four observed points to a dimensionless finger closure and a reference CAD driver."""
import csv
from pathlib import Path
import math
from plan import require, fresh, read_json, write_json, digest
import numpy as np


def project(data):
    require(isinstance(data,dict), "轨迹文件需为 JSON 对象")
    rows,n = data.get("tracks"),data.get("frame_count")
    require(isinstance(rows,list) and type(n) is int and n == len(rows) and n >= 5,
            "四点轨迹长度不足或帧数不一致")
    fps = data.get("fps")
    require(type(fps) in (float,int) and math.isfinite(fps) and fps > 0, "无效帧率")
    width,height = data.get("width"),data.get("height")
    require(all(type(v) is int and v > 0 for v in (width,height)), "无效画幅")
    for i,row in enumerate(rows):
        for key in "ACPQ":
            v = row.get(key) if isinstance(row,dict) else None
            require(isinstance(v,list) and len(v)==2 and
                    all(type(x) in (float,int) and math.isfinite(x) for x in v),
                    f"帧索引 {i} 的 {key} 点缺失或坐标无效")
            require(0 <= v[0] < width and 0 <= v[1] < height,
                    f"帧索引 {i} 的 {key} 点超出视频画面")
    xy = np.array([[r[k] for k in "ACPQ"] for r in rows], dtype=float)
    ac, pq = xy[:,1]-xy[:,0], xy[:,3]-xy[:,2]
    require(min(np.linalg.norm(x,axis=1).min() for x in [ac,pq]) >= 4, "方向基线过短")
    cross = pq[:,0]*ac[:,1] - pq[:,1]*ac[:,0]
    dot = (ac*pq).sum(axis=1)
    deg = np.rad2deg(np.unwrap(np.arctan2(cross,dot)))
    require(np.max(abs(np.diff(deg))) < 60, "检测到角度跳变，请检查点位、遮挡和帧间隔")
    # Recompute from coordinates so a stored angle array cannot override the observation.
    smooth = np.convolve(np.pad(deg,2,mode="edge"),np.array([1,4,6,4,1])/16,mode="valid")
    return deg,smooth


def drive(args):
    src = Path(args.input)
    job = read_json(src)
    raw,smoothed = project(job)
    low,high = args.observed
    start,end = args.target
    require(all(math.isfinite(v) for v in (low,high,start,end)), "角度范围必须是有限数字")
    require(abs(high-low) > 1e-6 and abs(end-start) > 1e-6, "张、合端点不能相同")
    value = (smoothed-low)/(high-low)
    frac = np.clip(value,0,1)
    require(np.ptp(frac) > 1e-5, "输入曲线在指定范围内没有变化")
    angle = start + (end-start)*frac
    dest = fresh(args.out)
    write_json(dest/'drive.json',angle.tolist())
    write_json(dest/'mapping.json',dict(
        frames=len(angle),fps=job['fps'],tracking_sha256=digest(src),video_sha256=job.get('video_sha256'),
        observed_deg=[low,high],driver_deg=[start,end],clipped_indices=np.flatnonzero(frac!=value).tolist(),
        method='clockwise angle of AC relative to PQ in image coordinates, [1,4,6,4,1]/16 smoothing, clamped linear map',
        scope='2D motion transfer only. The reference assembly and drive limits must be supplied separately.'))
    with (dest/'drive.csv').open('x',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f)
        w.writerow(['frame','seconds','relative_deg','smoothed_deg','closure','driver_deg','limited'])
        for i,x in enumerate(angle):
            w.writerow([i,i/job['fps'],raw[i],smoothed[i],frac[i],x,int(frac[i]!=value[i])])
    print('reference driver',dest/'drive.json',len(angle),'frames, limited',int(np.count_nonzero(frac!=value)))
