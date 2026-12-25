"""Fit one unobstructed planar silhouette or nested linework. Never infers hidden faces."""
import math
from pathlib import Path
import numpy as np
import cv2 as cv
from PIL import Image,ImageOps
from plan import prepare, require, write_json, digest, outline

def load(args):
    with Image.open(args.input) as im:
        require(20 <= min(im.size) and im.width*im.height<=40_000_000,"图片过小或超过 4000 万像素")
        im = ImageOps.exif_transpose(im).convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA",im.size,"white"),im).convert("L")
        gray = np.asarray(im)
    h,w = gray.shape
    require(bool(args.face_size)==bool(args.quad),"--quad 和 --face-size 一起使用")
    require(not (args.crop and args.quad),"四角校正已限定平面，不再叠加 crop")
    meta = dict(source_size=[w,h],crop=args.crop,quad=args.quad,face_mm=args.face_size,span=args.span)
    def inside(coords):
        return all(0<=x<w and 0<=y<h for x,y in coords)
    if args.crop:
        x,y,cw,ch = args.crop
        require(cw>=20 and ch>=20 and inside([(x,y),(x+cw-1,y+ch-1)]),"裁剪范围超出了原图")
        gray = gray[y:y+ch,x:x+cw]
    scale = None
    anchor = args.width
    if args.span:
        x,y,u,v,anchor = args.span
        require(inside([(x,y),(u,v)]) and math.hypot(x-u,y-v)>=10,"标尺需在原图内且至少 10 px")
        scale = anchor/math.hypot(x-u,y-v)
    if args.quad:
        corners = np.array(args.quad,np.float32).reshape((4,2))
        W,H = args.face_size
        require(inside(corners) and cv.isContourConvex(corners) and cv.contourArea(corners,oriented=True)>400,
                "四角须按左上、右上、右下、左下顺序，且围成有面积的凸四边形")
        require(all(math.isfinite(t) and t>0 for t in (W,H)) and max(W,H)/min(W,H)<60,
                "请给出有效的矩形真实宽高")
        scale = max(W,H)/1800
        anchor = W
        du,dv = W/scale,H/scale
        dst = np.array([[100,100],[100+du,100],[100+du,100+dv],[100,100+dv]],np.float32)
        matrix = cv.getPerspectiveTransform(corners,dst)
        gray = cv.warpPerspective(gray,matrix,(201+round(du),201+round(dv)),borderMode=cv.BORDER_REPLICATE)
        meta["homography"] = matrix.tolist()
    if anchor is not None:
        require(math.isfinite(anchor) and anchor>0,"宽度或标尺必须为正数")
    return gray,scale,anchor,meta

def segment(gray,args):
    flag = cv.THRESH_BINARY
    if args.threshold is None:
        flag |= cv.THRESH_OTSU
    else:
        require(0 <= args.threshold <= 255,"灰度阈值范围为 0 至 255")
    threshold,mask = cv.threshold(gray,args.threshold or 0,255,flag)
    border = np.concatenate((mask[0],mask[-1],mask[:,0],mask[:,-1]))
    if np.median(border)>0:
        mask = cv.bitwise_not(mask)
    contours,tree = cv.findContours(mask,cv.RETR_TREE,cv.CHAIN_APPROX_NONE)
    require(tree is not None and len(contours)>0,"没有分离出前景，检查对比度或阈值")
    tree = tree[0]
    area = [cv.contourArea(c) for c in contours]
    def nodes(parent,minimum):
        return sorted((i for i,t in enumerate(tree) if t[3]==parent and area[i]>=minimum),
                      key=lambda i:-area[i])
    roots = nodes(-1,100)
    require(roots and area[roots[0]]>=gray.size*.005,"未找到足够大的封闭主体，请裁剪单件")
    main = roots[0]
    require(len(roots)==1 or area[roots[1]] < .08*area[main],"画面中有多个主体，请裁剪单个视图或改用按图读数")
    x,y,w,h = cv.boundingRect(contours[main])
    require(x>0 and y>0 and x+w<gray.shape[1] and y+h<gray.shape[0],"主体碰到边框，无法确认轮廓完整性")
    require(min(w,h)>=20,"目标太小，请提供更清楚的单件视图")
    warnings = []
    if len(roots)>1:
        warnings.append(f"已忽略主体外 {len(roots)-1} 个较小区域，请核对是否遗漏分件。")
    children = nodes(main,args.min_area)
    # Hole contours in RETR_TREE lie on the surrounding material. Fit their inner
    # boundary with the opposite half-pixel correction to the outside profile.
    def line_pair(i):
        sub = nodes(i,args.min_area)
        require(len(sub)==1 and area[sub[0]] > .4*area[i],
                "线稿的内外线未配对，请移除中心线、文字或改由视觉读图")
        return sub[0]
    def pair(i):
        j = line_pair(i)
        x0,y0,w0,h0 = cv.boundingRect(contours[i])
        x1,y1,w1,h1 = cv.boundingRect(contours[j])
        require(abs(x0+w0/2-x1-w1/2)+abs(y0+h0/2-y1-h1/2)<max(3,.04*max(w0,h0)),
                "线稿两侧偏心，请检查是否为环形实体")
        return (contours[i],0.5*(math.sqrt(area[j]/area[i])-1),j)
    if args.lines:
        outer,ratio,inside = pair(main)
        holes = nodes(inside,args.min_area)
        entries = [(outer,ratio)]
        for i in holes:
            c,ratio,j = pair(i)
            require(not nodes(j,args.min_area),"有多重套圈，请判断沉孔、台阶或其他结构")
            entries.append((c,ratio))
    else:
        require(not any(nodes(i,args.min_area) for i in children),
                "检测到多层套圈。闭合线稿加 --lines，台阶和沉孔需单独读图")
        entries = [(contours[main],None)]+[(contours[i],None) for i in children]
    require(len(entries)<=129,"候选过多，检查背景、标注和最小面积")
    ignored = sum(0<a<args.min_area for a in area)
    if ignored:
        warnings.append(f"已忽略 {ignored} 个面积小于 {args.min_area:g} px² 的区域。")
    return entries,threshold,warnings

def fit(contour, ratio, inner, tol):
    """Fit metric primitives to subpixel contour samples, falling back to a closed polygon."""
    pts = contour[:,0,:].astype(float)
    (x,y),(w,h),angle = cv.minAreaRect(contour)
    if w<h:
        w,h,angle = h,w,angle+90
    angle = (angle+90)%180-90
    if abs(angle)<.025:
        angle = 0.0
    require(h>3,"局部特征过细，不能可靠拟合")
    correction = (-1 if inner else 1) if ratio is None else ratio*h
    center = np.array([x,y])
    rot = np.radians(angle)
    local = np.abs((pts-center)@np.array([[np.cos(rot),-np.sin(rot)],[np.sin(rot),np.cos(rot)]]))
    def residual(radius):
        q = local-np.array([w,h])/2+radius
        sd = np.hypot(np.maximum(q[:,0],0),np.maximum(q[:,1],0))+np.minimum(q.max(axis=1),0)-radius
        return float(np.sqrt(np.mean(sd*sd))),float(np.max(np.abs(sd)))
    def accepts(err):
        return err[0]<=min(tol*.65,max(.65,h*.014)) and err[1]<=max(tol,1.3)
    radii = np.linalg.norm(pts-center,axis=1)
    err = (float(np.std(radii)),float(np.max(np.abs(radii-np.mean(radii)))))
    def result(kind,error,**kwargs):
        return dict(type=kind,x=float(x),y=float(y),**kwargs), {"rms_px":round(error[0],3),"max_px":round(error[1],3)}
    if abs(w-h) < max(1.5,.015*w) and accepts(err):
        return result("circle",err,d=float(2*np.mean(radii)+correction))
    L,W = w+correction,h+correction
    slot = residual(h/2)
    if w>h+1 and accepts(slot):
        return result("slot",slot,length=L,width=W,angle=-angle)
    sharp = residual(0)
    r,err = 0,sharp
    if not accepts(sharp):
        # Corner setback along the diagonal gives a stable seed even for thick outlines.
        setback = (w+h)/2-float((local[:,0]+local[:,1]).max())
        seed = min(h/2,max(0,setback/(2-math.sqrt(2))))
        r = min(np.linspace(max(0,seed-4),min(h/2,seed+4),33),key=lambda q:residual(q)[0])
        err = residual(r)
    if accepts(err) and r < h/2-0.5:
        if abs(angle)>45:
            L,W = W,L
            angle -= math.copysign(90,angle)
        return result("rect",err,w=L,h=W,r=float(max(0,r+correction/2)) if r else 0,angle=-angle)
    polygon = cv.approxPolyDP(contour,tol,True)
    require(3<=len(polygon)<=96,"外形复杂或有噪声，需人工按特征重构，避免大量短折线")
    return {"type":"poly","points":polygon[:,0,:].tolist(),"x":0,"y":0},{"poly_tolerance_px":tol}


def trace(args, quiet=False):
    require(math.isfinite(args.snap) and args.snap>=0 and 0<args.tolerance<100 and args.min_area>=1,
            "检查取整步长、像素容差和最小面积")
    gray,scale,anchor,meta = load(args)
    entries,threshold,warnings = segment(gray,args)
    if args.turn:
        require(not args.patterns, "--turn 与 --patterns 不能同时指定")
        return turn_side(args,gray,scale,anchor,meta,entries,threshold,warnings)
    require(args.bore is None,"--bore 仅用于 --turn 的通孔直径")
    fitted = [fit(c,ratio,i>0,args.tolerance) for i,(c,ratio) in enumerate(entries)]
    first = fitted[0][0]
    c = entries[0][0]
    x,y,w,h = cv.boundingRect(c)
    cx,cy = x+(w-1)/2,y+(h-1)/2
    if first["type"]!="poly":
        cx,cy = first["x"],first["y"]
        bb = outline(dict(first,angle=first.get("angle",0))).bounds
        width = bb[2]-bb[0]
    else:
        width = w-1
    if scale is None:
        scale = (anchor or 100)/width
    assumptions = ["按单一平面等厚件重建，内部闭合轮廓按通孔或通槽处理。", "轮廓、孔位及未注明的尺寸由像素拟合，需与实物复核。"]
    if anchor is None:
        assumptions.append("无已知尺度，暂取图中水平总宽 100 mm。可修改标尺参数并重新生成。")
    if args.thickness is None:
        assumptions.append("厚度不可由正面确定，暂取 5 mm。")
    if args.snap:
        assumptions.append(f"拟合长度按 {args.snap:g} mm 步长取整。")
    if any(s["type"]=="poly" for s,err in fitted):
        warnings.append("含折线拟合的异形轮廓，请核对弧边和尖角。")
    def snapped(v):
        return round(round(v/args.snap)*args.snap if args.snap else v,6)
    def scaled(v):
        val = snapped(v*scale)
        return f"={val:g}*S" if val and val.is_integer() and abs(val)<1e5 else (f"={val}*S" if val else 0)
    def convert(s):
        if s["type"]=="poly":
            return {"type":"poly","points":[[scaled(u-cx),scaled(cy-v)] for u,v in s["points"]]}
        result = dict(type=s["type"],x=scaled(s["x"]-cx),y=scaled(cy-s["y"]))
        for k in ("r","w","h","length","width","d"):
            if k in s:
                result[k] = scaled(s[k])
        if s.get("angle"):
            result["angle"] = round(s["angle"],5)
        return result
    shapes = [convert(s) for s,error in fitted]
    features = [dict(op="base",name="基体",depth="=T",profiles=[shapes[0]])]
    labels = {"circle":"圆孔","slot":"长圆槽","rect":"矩形开口","poly":"异形开口"}
    for kind,title in labels.items():
        group = [s for s in shapes[1:] if s["type"]==kind]
        if group:
            features.append(dict(op="cut",name=title,depth="through",profiles=group))
    ref = anchor if anchor is not None else 100
    label = "同平面两点实际间距" if args.span else ("校正矩形宽度" if args.quad else "水平外接宽度")
    plan = dict(version=1,name=args.name,units="mm",mode="reference",
        source=dict(image=args.input.name,sha256=digest(args.input),pixel_fit=True,view="front",calibration=meta),
        params={"Ref":{"value":ref,"source":"given" if anchor is not None else "assumed","note":label},
                "S":{"value":f"=Ref/{ref}","source":"derived","note":"平面缩放系数，修改 Ref 后重建"},
                "T":{"value":5 if args.thickness is None else args.thickness,
                     "source":"given" if args.thickness is not None else "assumed","note":"厚度"}},
        assumptions=assumptions+warnings,unknowns=["未显示的背面和孔底结构"],features=features)
    from plan import compile_plan
    if args.patterns:
        result = regularize(plan,scale,args,scaled)
        if result:
            assumptions.append(result)
            plan["assumptions"].append(result)
        else:
            warnings.append("未找到符合误差限制的单组均布孔，保留独立孔位。")
            plan["assumptions"].append(warnings[-1])
    draft = compile_plan(plan)
    outer = outline(draft["features"][0]["profiles"][0])
    for f in draft["features"][1:]:
        for s in f["profiles"]:
            require(outer.contains_properly(outline(s)),f"{f['name']} 碰到外轮廓，请检查标尺、分割或取整")
    job,dest = prepare(plan,args.out)
    # Diagnostic overlay in pixel coordinates, with predicted CAD contours and numbered features.
    overlay = cv.cvtColor(gray,cv.COLOR_GRAY2BGR)
    shapes_log = []
    i = 0
    for f in job["features"]:
        kind = f["profiles"][0]["type"]
        source = fitted[:1] if f["op"]=="base" else [p for p in fitted[1:] if p[0]["type"]==kind]
        for s in f["profiles"]:
            j = min(range(len(source)),key=lambda j: math.hypot(
                source[j][0]["x"]-cx-s["x"]/scale, source[j][0]["y"]-cy+s["y"]/scale))
            raw,error = source.pop(j)
            points = np.array([(cx+u/scale,cy-v/scale) for u,v in outline(s).exterior.coords])
            color = (65,180,60) if i==0 else (0,106,255)
            stroke = max(1,round(max(gray.shape)/550))
            cv.polylines(overlay,[np.rint(points).astype(np.int32)],True,color,stroke,cv.LINE_AA)
            where = np.mean(points,axis=0) if i else (cx,y+22)
            x0,y0 = map(round,where)
            cv.putText(overlay,str(i),(x0-6,y0+5),cv.FONT_HERSHEY_SIMPLEX,.58,(200,85,18),2,cv.LINE_AA)
            shapes_log.append(dict(id=i,feature=f["name"],fit=error,shape_mm=s,raw_px=raw))
            i+=1
    Image.fromarray(cv.cvtColor(overlay,cv.COLOR_BGR2RGB)).save(dest/"overlay.png")
    write_json(dest/"trace.json",dict(mm_per_pixel=scale,origin_px=[cx,cy],threshold=threshold,
               mode="lines" if args.lines else "filled",snap_mm=args.snap,warnings=warnings,profiles=shapes_log))
    if quiet:
        return
    print("reference",len(shapes)-1,"openings",*[round(v,4) for v in job["size_mm"]],"mm",dest)
    for w in assumptions+warnings:
        print("-",w)


def turn_side(args,gray,scale,anchor,meta,entries,threshold,warnings):
    require(len(entries)==1 and not args.lines and args.thickness is None,
            "--turn 需要单个实心侧影，不填厚度或 --lines。含剖面、内轮廓或螺纹时改用手工截面")
    require(args.bore is None or (math.isfinite(args.bore) and args.bore>=0), "内孔直径不合理")
    contour = entries[0][0]
    x,y,w,h = cv.boundingRect(contour)
    cx,cy = x+(w-1)/2,y+(h-1)/2
    scale = scale or (anchor or 100)/w
    mask = np.zeros((h,w),np.uint8)
    cv.drawContours(mask,[contour],-1,1,-1,offset=(-x,-y))
    top = mask.argmax(axis=0)
    bottom = mask[::-1].argmax(axis=0)
    require(np.all(mask.sum(axis=0)==h-top-bottom),"侧影有遮挡或凹入，无法逐列求外半径")
    symmetry = np.abs(top-bottom)
    require(symmetry.max()<=max(3,h*.02) and symmetry.mean()<=max(1,h*.005),
            "上下轮廓不关于水平轴对称，先确认视图和轴线")
    radius = (h-top-bottom)/2
    require((args.bore or 0)<2*radius.min()*scale,"通孔大于最小外径")
    # Insert a vertical step at the boundary between two adjacent sample columns.
    samples = []
    for i,r in enumerate(radius):
        if not i or radius[i-1] != r:
            samples.append((i-w/2,r))
        if i+1==w or radius[i+1] != r:
            samples.append((i+1-w/2,r))
    arr = cv.approxPolyDP(np.array(samples,dtype=np.float32),args.tolerance,False).reshape(-1,2)
    def snap(q):
        return round(round(q/args.snap)*args.snap if args.snap else q,6)
    pts = []
    for u,v in arr:
        pt = (snap(float(u)*scale),snap(float(v)*scale))
        if not pts or pt!=pts[-1]:
            pts.append(pt)
    require(2<=len(pts)<=80,"侧影过于复杂，按台阶、锥面和圆弧重新分段")
    ref = anchor if anchor is not None else 100
    assumptions = ["水平轴回转对称，外形由侧影半径拟合，曲线按折线近似。"]
    if anchor is None:
        assumptions.append("无标尺，暂按轴向长度 100 mm。")
    if args.bore is None:
        assumptions.append("看不到轴向孔，按实心建模。")
    if args.snap:
        assumptions.append(f"轴向坐标与半径拟合按 {args.snap:g} mm 步长取整。")
    section = [[f"={u}*S",f"={v}*S"] for u,v in pts]
    section = [[section[0][0],"=Bore/2"],*section,[section[-1][0],"=Bore/2"]]
    plan = dict(version=1,name=args.name,units="mm",mode="reference",
        source=dict(image=args.input.name,sha256=digest(args.input),pixel_fit=True,view="side",calibration=meta),
        params={"Ref":{"value":ref,"source":"given" if anchor is not None else "assumed",
                       "note":"平面标尺" if args.span or args.quad else "总长"},
                "S":{"value":f"=Ref/{ref}","source":"derived"},
                "Bore":{"value":args.bore or 0,"source":"given" if args.bore is not None else "assumed","note":"轴向通孔直径"}},
        assumptions=assumptions+warnings,unknowns=["侧面不可见的内部结构"],
        features=[dict(op="revolve",name="回转主体",section=section)])
    job,dest = prepare(plan,args.out)
    overlay = cv.cvtColor(gray,cv.COLOR_GRAY2BGR)
    cv.line(overlay,(x,round(cy)),(x+w,round(cy)),(220,137,45),2)
    for sign in [-1,1]:
        curve = np.array([[round(cx+u/scale),round(cy+sign*v/scale)] for u,v in pts],np.int32)
        cv.polylines(overlay,[curve],False,(0,144,255),2,cv.LINE_AA)
    Image.fromarray(cv.cvtColor(overlay,cv.COLOR_BGR2RGB)).save(dest/"overlay.png")
    write_json(dest/"trace.json",dict(mm_per_pixel=scale,origin_px=[cx,cy],threshold=threshold,
               mode="turn",symmetry_max_px=int(symmetry.max()),snap_mm=args.snap,outer_profile_mm=pts,warnings=warnings))
    print("reference revolve",*[round(v,4) for v in job["size_mm"]],"mm",dest)
    for msg in assumptions+warnings:
        print("-",msg)


def regularize(plan,scale,args,scaled):
    """Opt-in inference. Never absorb an unmatched hole, and retain raw fits for review."""
    from plan import compile_plan
    job = compile_plan(plan)
    idx = next((i for i,f in enumerate(job["features"]) if f["name"]=="圆孔"),None)
    if idx is None:
        return
    profiles = job["features"][idx]["profiles"]
    tol = max(scale*args.tolerance, args.snap*.72)
    ids = [i for i,s in enumerate(profiles) if math.hypot(s["x"],s["y"])>tol]
    if len(ids)<3:
        return
    coords = np.array([[profiles[i]["x"],profiles[i]["y"]] for i in ids])
    diam = np.array([profiles[i]["d"] for i in ids])
    if np.ptp(diam)>tol or tol > float(np.min(diam))*.2:
        return
    n = len(ids)
    def dim(length):
        return scaled(float(length)/scale)
    params = {}
    def parameter(k,v):
        params[k] = {"source":"estimated","value":v,"note":"由同组孔拟合，结合原图核对"}
    parameter("HoleD",dim(diam.mean()))
    other = [s for i,s in enumerate(plan["features"][idx]["profiles"]) if i not in ids]
    if n==4 and len(set(map(tuple,np.sign(coords))))==4 and np.max(np.ptp(abs(coords),axis=0))<=tol:
        px,py = 2*abs(coords).mean(axis=0)
        parameter("PitchX",dim(px))
        parameter("PitchY",dim(py))
        pattern = dict(kind="grid",nx=2,ny=2,dx="=PitchX",dy="=PitchY")
        label = "四角矩形孔组"
    else:
        angles = np.arctan2(coords[:,1],coords[:,0])
        phi = np.angle(np.mean(np.exp(1j*n*angles)))/n
        start = math.degrees(phi)
        if abs(start)<.005:
            start = 0
        parameter("PCD",dim(2*np.linalg.norm(coords,axis=1).mean()))
        parameter("HoleCount",n)
        parameter("StartDeg",round(start,5))
        pattern = dict(kind="polar",count="=HoleCount",radius="=PCD/2",start="=StartDeg")
        label = "圆周均布孔组"
    import copy
    trial = copy.deepcopy(plan)
    trial["params"].update(params)
    trial["features"][idx]["profiles"] = other+[dict(type="circle",d="=HoleD",pattern=pattern)]
    try:
        new = compile_plan(trial)["features"][idx]["profiles"][len(other):]
    except ValueError:
        return
    positions = np.array([[s["x"],s["y"]] for s in new])
    distances = np.linalg.norm(positions[:,None,:]-coords[None,:,:],axis=2)
    error = float(np.max(np.min(distances,axis=1)))
    if len(set(np.argmin(distances,axis=1)))!=n or error>tol:
        return
    plan.update(trial)
    return f"假设 {n} 孔为{label}，相对各拟合孔位最大调整 {error:.5g} mm，复核首孔角及中心距。"
