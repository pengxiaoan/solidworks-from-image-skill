"""Marked planar finger. Fit six rigid links on a prefix, replay from AC alone."""
import csv
from pathlib import Path

from plan import digest, fresh, read_json, require, write_json
import cv2 as cv
import numpy as np


LABELS = "ABCDEFGT"
LINKS = ("AB", "ACF", "CDE", "BD", "FG", "EGT")
SPANS = ("AB", "AC", "AF", "CF", "CD", "CE", "DE", "BD", "FG", "EG", "ET", "GT")


def seeds(path):
    data = read_json(path)
    require(isinstance(data,dict) and set(data)==set(LABELS), "首帧标注须包含 A B C D E F G T 八个坐标")
    for name,pt in data.items():
        require(isinstance(pt,list) and len(pt)==2 and all(type(n) in (int,float) and np.isfinite(n) for n in pt),
                f"{name} 标注应为像素坐标 [x,y]")
    return np.asarray([complex(*data[name]) for name in LABELS])


def detect(frame):
    """Return centers and diameters of saturated magenta disks, independent of identity."""
    mask = cv.inRange(cv.cvtColor(frame,cv.COLOR_BGR2HSV),(137,105,95),(174,255,255))
    blobs = []
    for ctr in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h = cv.boundingRect(ctr)
        area = cv.contourArea(ctr)
        if min(w,h)<6 or min(w,h)<.65*max(w,h) or area<.51*w*h:
            continue
        if area*4*np.pi < .62*cv.arcLength(ctr,True)**2:
            continue
        require(x>0 and y>0 and x+w<frame.shape[1] and y+h<frame.shape[0], "标记被画面边缘裁切")
        m = cv.moments(ctr)
        blobs.append((complex(m["m10"],m["m01"])/m["m00"],(w+h)/2))
    require(len(blobs)==len(LABELS), f"检出 {len(blobs)} 个洋红圆点，应为 8 个，请检查遮挡、杂色与运动模糊")
    return np.asarray([p for p,_ in blobs]), np.asarray([d for _,d in blobs])


def track(video, initial):
    cap = cv.VideoCapture(str(video))
    points = []
    try:
        require(cap.isOpened(), f"视频无法解码 {video}")
        fps = float(cap.get(cv.CAP_PROP_FPS))
        expected = cap.get(cv.CAP_PROP_FRAME_COUNT)
        require(np.isfinite(fps) and fps>0, "须提供帧率有效的等帧率视频")
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if not points:
                first = frame
            require(frame.shape==first.shape, "视频中途改变分辨率")
            pred = points[-1] if points else initial
            if len(points)>=2:
                pred = pred + (points[-1]-points[-2])
            try:
                centers, diameters = detect(frame)
                distances = abs(pred[:,None]-centers)
                picks = distances.argmin(axis=1)
                require(len(set(picks))==len(LABELS), "标记身份冲突，请核对首帧标注或提高帧率")
                picked = centers[picks]
                limit = 1.5 if not points else 3
                require(np.all(abs(picked-pred)<=limit*diameters[picks]), "偏移过大，请核对首帧标注及帧间连续性")
                points.append(picked)
            except ValueError as e:
                raise ValueError(f"第 {len(points)+1} 帧追踪失败。{e}") from e
    finally:
        cap.release()
    require(points, "视频没有可读帧")
    if np.isfinite(expected) and expected>0:
        require(len(points)==round(expected), f"只读到 {len(points)} 帧，文件记录 {expected:g} 帧，请核对视频完整性")
    return first, fps, np.asarray(points)


def metrics(observed, predicted, ratio):
    error = abs(predicted-observed)
    scores = {}
    for key,group in [("tip",error[:,7]), ("joint",error[:,2:7])]:
        for kind,value in [("rmse",np.sqrt(np.mean(group**2))),("max",group.max())]:
            scores[f"{key}_{kind}_px"] = float(value)
            scores[f"{key}_{kind}_mm"] = float(value*ratio)
    return scores


def fit(training):
    """Complex coordinates represent image-plane x + iy. The sign of y stays down."""
    a,b,c,d,e,f,g,t = training.T
    for span in SPANS:
        x,y = span
        length = abs(training[:,LABELS.index(y)]-training[:,LABELS.index(x)])
        require(length.min()>3, f"{span} 的测点过近")
        nominal = np.median(length)
        require(abs(length-nominal).max() <= max(3,.02*nominal), f"训练段 {span} 不满足刚体假设，请核对铰点与视角")
    require(np.ptp(np.unwrap(np.angle(c-a)))>=np.deg2rad(5), "训练段主动杆 AC 转角不足 5°")
    def plate(x,y,z):
        # Project z into a frame with x at the origin, positive axis toward y.
        axis = y-x
        offset = (z-x)*np.conj(axis)/abs(axis)
        return abs(axis).mean(), offset.mean()
    def branch(x,y,z,name):
        side = np.sign(((z-x)*np.conj(y-x)).imag)
        require(abs(side.sum())==len(side), f"训练段 {name} 经过死点或切换装配分支")
        return side[0]
    return dict(a=a.mean(), b=b.mean(), proximal=plate(a,c,f), middle=plate(c,d,e),
                distal=plate(e,g,t), bd=abs(b-d).mean(), fg=abs(f-g).mean(),
                d_side=branch(c,b,d,"CBD"), g_side=branch(e,f,g,"EFG"))


def intersect(x,y,r,s,side,name):
    """Signed intersection of circles (x,r) and (y,s). Never clip unreachable poses."""
    length = abs(y-x)
    valid = (length>abs(r-s)) & (length<r+s)
    if not np.all(valid):
        raise ValueError(f"第 {np.flatnonzero(~valid)[0]+1} 帧 {name} 无解或处于死点，请检查标记、视角与拓扑")
    along = (r*r - s*s + length**2)/(2*length)
    h2 = r*r - along**2
    require(np.all(h2>0), f"{name} 接近死点，无法可靠求解")
    return x + (y-x)/length * (along + 1j*side*np.sqrt(h2))


def forward(model, angles):
    """Only one input angle per frame, no measured distal coordinates."""
    a = np.full_like(angles,model["a"],dtype=complex)
    b = np.full_like(a,model["b"])
    ac,af = model["proximal"]
    cd,ce = model["middle"]
    eg,et = model["distal"]
    axis = np.exp(1j*angles)
    c,f = a + ac*axis, a + af*axis
    d = intersect(c,b,cd,model["bd"],model["d_side"],"D")
    e = c + ce*(d-c)/cd
    g = intersect(e,f,eg,model["fg"],model["g_side"],"G")
    t = e + et*(g-e)/eg
    return np.column_stack((a,b,c,d,e,f,g,t))


def rows(points):
    return [{n:[float(p.real),float(p.imag)] for n,p in zip(LABELS,frame)} for frame in points]


def solve(points,base_mm,holdout):
    require(np.isfinite(base_mm) and base_mm>0, "实测 AB 长度须为正数")
    require(3<=holdout<=len(points)-10, "尾段至少留出 3 帧，训练段至少保留 10 帧")
    n = len(points)-holdout
    model = fit(points[:n])
    span = abs(model["b"]-model["a"])
    require(span>=20, "基座 AB 像素间距至少为 20 px")
    ratio = base_mm/span
    angles = np.unwrap(np.angle(points[:,2]-points[:,0]))
    predicted = forward(model,angles)
    require(abs(predicted[:,:2]-points[:,:2]).max()<=2.5, "基座漂移超过 2.5 px，请固定机位和基座")
    poses = (predicted-model["a"])*ratio
    pose = dict(zip(LABELS,poses[0]))
    result = dict(links=list(LINKS), frame_count=len(points), train_frames=n, holdout=holdout,
                  base_mm=base_mm, mm_per_px=float(ratio),
                  lengths_mm={x+y:float(abs(pose[y]-pose[x])) for x,y in SPANS},
                  train_metrics=metrics(points[:n],predicted[:n],ratio),
                  holdout_metrics=metrics(points[n:],predicted[n:],ratio),
                  input_ac_deg=np.rad2deg(angles).tolist(), tracks=rows(points),
                  reconstruction=rows(predicted), poses_mm=rows(poses))
    return result, predicted


def preview(path,first,points,predicted,report):
    """Source frame with observed paths, reserved tip path and paired error plot."""
    scale = min(1.5,1600/first.shape[1])
    src = cv.resize(first,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
    h,w = src.shape[:2]
    out = np.full((h+166,max(w,860),3),(36,28,19),np.uint8)
    dx = (out.shape[1]-w)//2
    out[0:h,dx:dx+w] = cv.addWeighted(src,.71,out[0:h,dx:dx+w],.29,0)
    def xy(z):
        return (round(dx+z.real*scale),round(z.imag*scale))
    def caption(text,pt,color=(246,244,239),size=.57):
        cv.putText(out,text,pt,cv.FONT_HERSHEY_SIMPLEX,size,(24,16,10),4,cv.LINE_AA)
        cv.putText(out,text,pt,cv.FONT_HERSHEY_SIMPLEX,size,color,1,cv.LINE_AA)
    n = report["train_frames"]
    observed, replay = (246,202,64), (41,188,252)
    for i,trajectory in enumerate(points.T):
        cv.polylines(out,[np.int32([xy(z) for z in trajectory])],False,observed,3 if i==7 else 1,cv.LINE_AA)
    cv.polylines(out,[np.int32([xy(z) for z in predicted[n:,7]])],False,replay,2,cv.LINE_AA)
    for key,z in zip(LABELS,points[0]):
        x,y = xy(z)
        cv.circle(out,(x,y),6,(247,240,236),2,cv.LINE_AA)
        caption(key,(min(x+10,dx+w-18),max(y-9,19)))
    errors = abs(predicted[n:,7]-points[n:,7])
    rmse = report["holdout_metrics"]["tip_rmse_px"]
    caption("Observed paths",(22,h+27),observed)
    caption("Replayed tip",(206,h+27),replay)
    caption(f"Holdout  {len(errors)} frames   /   Tip RMSE  {rmse:.3f} px",(379,h+27))
    caption(f"{errors.max():.3f} px",(20,h+64),size=.5)
    caption("0 px",(20,h+137),size=.5)
    for y in (h+59,h+95,h+131):
        cv.line(out,(115,y),(out.shape[1]-25,y),(78,65,50),1,cv.LINE_AA)
    x = np.linspace(115,out.shape[1]-25,len(errors))
    y = h+131-72*errors/max(1.e-6,errors.max())
    cv.polylines(out,[np.int32(np.column_stack((x,y)))],False,replay,2,cv.LINE_AA)
    with path.open("xb") as f:
        f.write(cv.imencode(".png",out)[1].tobytes())


def reconstruct(args):
    video = Path(args.input).resolve()
    require(video.is_file(), f"找不到本地视频 {video}")
    initial = seeds(args.seeds)
    dest = fresh(args.out)
    first,fps,points = track(video,initial)
    report, predicted = solve(points,args.base_mm,args.holdout)
    pose_frame = getattr(args,"pose_frame",0)
    require(0 <= pose_frame < len(points), "建模帧超出视频范围，从 0 开始")
    report.update(version=1, fps=fps, width=first.shape[1], height=first.shape[0],
                  source="simulation" if getattr(args,"simulation",False) else "unspecified",
                  video_sha256=digest(video), seeds_sha256=digest(args.seeds),
                  coordinates="tracks/reconstruction: px from top left. poses_mm: mm from A. +X right, +Y down.",
                  limitations=["平面六杆，固定侧视，已给拓扑与标记身份；仅估计关节几何，不识别实体外形与厚度。",
                               "尾段仍读入 AC 主动角。误差是相对图像观测的平面重投影偏差，不代表实物加工精度。"])
    write_json(dest/"linkage.json",report)
    write_json(dest/"pose.json", {"points_mm": report["poses_mm"][pose_frame],
                                  "frame": pose_frame, "video_sha256": report["video_sha256"]})
    with (dest/"tracks.csv").open("x",encoding="utf-8",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("frame","time_s","split","point","observed_x_px","observed_y_px",
                         "replay_x_px","replay_y_px","replay_x_mm","replay_y_mm","error_px"))
        for i,(frame,replay) in enumerate(zip(points,predicted)):
            part = "train" if i<report["train_frames"] else "holdout"
            for key,z,p in zip(LABELS,frame,replay):
                writer.writerow((i,i/fps,part,key,z.real,z.imag,p.real,p.imag,*report["poses_mm"][i][key],abs(p-z)))
    preview(dest/"preview.png",first,points,predicted,report)
    print("planar linkage",dest/"linkage.json","frames",len(points),"holdout",args.holdout)
    print("holdout tip RMSE px",round(report["holdout_metrics"]["tip_rmse_px"],4))
    return report
