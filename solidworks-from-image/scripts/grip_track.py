"""Four-point tracking between manually labelled frames, in original video pixels."""
import math
from pathlib import Path

from plan import digest, fields, fresh, read_json, require, write_json
from grip import project
import cv2 as cv
import numpy as np

KEYS = "ACPQ"
MAX_GRAY_BYTES = 128 * 1024**2


def validate(cfg):
    required = "width height fps frame_count anchors"
    fields(cfg,required+" video_sha256",required)
    w,h,n,fps = (cfg[k] for k in ("width","height","frame_count","fps"))
    require(all(type(v) is int and v>0 for v in (w,h,n)) and n>=5, "画幅须为正整数，帧数至少 5")
    require(type(fps) in (int,float) and math.isfinite(fps) and fps>0, "无效帧率")
    rows = cfg["anchors"]
    require(isinstance(rows,list) and len(rows)>=2, "至少标注首帧和末帧")
    anchors = {}
    prev = -1
    for index,row in enumerate(rows):
        i = row.get("frame") if isinstance(row,dict) else None
        require(type(i) is int and prev<i<n, f"anchors[{index}] 的 frame 必须是递增且不越界的整数")
        require(set(row)==set(KEYS)|{"frame"}, f"帧索引 {i} 须且只须 frame 和 A C P Q 四点")
        for key in KEYS:
            xy = row[key]
            require(isinstance(xy,list) and len(xy)==2 and
                    all(type(v) in (int,float) and 0<=v<limit for v,limit in zip(xy,(w,h))),
                    f"帧索引 {i} 的 {key} 点无效或越界")
        for a,b in ("AC","PQ"):
            require(math.dist(row[a],row[b])>=4, f"帧索引 {i} 的 {a}{b} 基线不足 4 像素")
        anchors[i] = {k:row[k] for k in KEYS}
        prev = i
    require(0 in anchors and n-1 in anchors, f"须标注首帧 0 与末帧 {n-1}")
    for a,b in zip(anchors,list(anchors)[1:]):
        require((b-a+1)*w*h<=MAX_GRAY_BYTES,
                f"区间 {a}–{b} 的灰度缓存超过 128 MiB，请在帧索引 {(a+b)//2} 补标四点或缩小画面")
    return anchors


def walk(gray, start, first, step):
    pts = np.float32([start[k] for k in KEYS])
    out = []
    h,w = gray[0].shape
    # Stop at the last interior frame. No optical estimate can overwrite an anchor.
    for j in range(1,len(gray)-1):
        pts,status,_ = cv.calcOpticalFlowPyrLK(gray[j-1],gray[j],pts,None,
            winSize=(15,15),maxLevel=2,criteria=(cv.TERM_CRITERIA_EPS|cv.TERM_CRITERIA_COUNT,30,.01))
        i = first+j*step
        require(pts is not None and status is not None,f"光流丢失，请在帧索引 {i} 补标四点")
        for key,ok,(x,y) in zip(KEYS,status.ravel(),pts):
            require(ok and 0<=x<w and 0<=y<h, f"{key} 点跟踪丢失，请在帧索引 {i} 补标四点")
        out.append(pts)
    return np.asarray(out,dtype=float)


def decode(cap,cfg,anchors):
    def read(i):
        ok,im = cap.read()
        require(ok and im.shape[:2]==(cfg["height"],cfg["width"]),f"帧索引 {i} 无法解码或画幅不一致")
        return cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    tracks,gaps = [anchors[0]],[None]
    last = read(0)
    for a,b in zip(anchors,list(anchors)[1:]):
        gray = [last]
        gray.extend(read(i) for i in range(a+1,b+1))
        last = gray[-1]
        if b>a+1:
            fwd = walk(gray,anchors[a],a,1)
            bwd = walk(gray[::-1],anchors[b],b,-1)[::-1]
            delta = np.linalg.norm(fwd-bwd,axis=2)
            j,k = np.unravel_index(delta.argmax(),delta.shape)
            require(delta[j,k]<=3, f"{KEYS[k]} 点双向偏差 {delta[j,k]:.2f} px，请在帧索引 {a+1+j} 补标四点")
            w = np.linspace(0,1,b-a+1)[1:-1,None,None]
            for pts,err in zip((1-w)*fwd+w*bwd,delta):
                tracks.append(dict(zip(KEYS,pts.tolist())))
                gaps.append(dict(zip(KEYS,err.tolist())))
        tracks.append(anchors[b])
        gaps.append(None)
    require(not cap.read()[0], "视频帧数多于标注的 frame_count")
    return tracks,gaps


def track(args):
    cfg = read_json(args.anchors)
    anchors = validate(cfg)
    path = Path(args.input)
    require(path.is_file(),f"找不到本地视频 {path}")
    sha = digest(path)
    require(cfg.get("video_sha256",sha)==sha,"视频与标注中的 video_sha256 不匹配")
    cap = cv.VideoCapture(str(path))
    try:
        require(cap.isOpened(),"无法打开视频")
        require(math.isclose(cap.get(cv.CAP_PROP_FPS),cfg["fps"],abs_tol=.001),"视频与标注的 fps 不一致")
        tracks,gaps = decode(cap,cfg,anchors)
    finally:
        cap.release()
    report = {k:cfg[k] for k in ("width","height","frame_count","fps")}
    report.update(video_sha256=sha,anchors_sha256=digest(args.anchors),keyframes=list(anchors),
                  tracks=tracks,flow_gap_px=gaps)
    raw,smooth = project(report)
    report.update(angle_deg=raw.tolist(),smooth_deg=smooth.tolist())
    dest = fresh(args.out)
    write_json(dest/"tracking.json",report)
    print("tracking",dest/"tracking.json",len(tracks),"frames",len(anchors),"anchors")
