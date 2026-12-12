"""Serial Windows COM build. The CAD backend is the sibling solidworks-automation skill."""
from __future__ import annotations
import datetime as dt
import math
import os
from pathlib import Path
import sys
import tempfile
from contextlib import contextmanager
from plan import require, primitives, write_json, digest, outline
from PIL import Image

def backend_path():
    default = Path(__file__).resolve().parents[2]/"solidworks-automation"
    return Path(os.getenv("SW_AUTOMATION_HOME",str(default)))/"scripts"

@contextmanager
def exclusive():
    import msvcrt
    with (Path(tempfile.gettempdir())/"codex-sw-image.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as e:
            raise RuntimeError("另一个单图建模任务正在运行，请串行执行") from e
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

def draw(model, s):
    from sw_part import sketch_circle,sketch_line,sketch_arc,sketch_rectangle
    from sw_connect import mm
    if s["type"]=="rect" and not s["angle"] and not s["r"]:
        require(sketch_rectangle(model,*(mm(s[k]) for k in ("x","y","w","h"))) is not None, "矩形失败")
        return
    for kind,*args in primitives(s):
        if kind=="circle":
            entity = sketch_circle(model,mm(args[0][0]),mm(args[0][1]),mm(args[1]))
        else:
            coords = [mm(t) for pt in args for t in pt]
            entity = sketch_arc(model,*coords,1) if kind=="arc" else sketch_line(model,*coords)
        require(entity is not None, f"{kind} 创建失败")

def feature(model, op, define):
    from sw_part import sketch,extrude_boss,extrude_cut
    from sw_connect import mm,get_com_member as get
    from sw_sketch_quality import fully_define_sketch
    model.ClearSelection2(True)
    with sketch(model,"Front Plane") as ref:
        manager = model.SketchManager
        old = manager.AddToDB
        try:
            # Interactive snapping can break tangent arcs even at matching endpoints.
            manager.AddToDB = True
            if op["op"]=="revolve":
                xs = [p[0] for p in op["profiles"][0]["points"]]
                pad = (max(xs)-min(xs))*.1
                axis = manager.CreateCenterLine(mm(min(xs)-pad),0,0,mm(max(xs)+pad),0,0)
                require(axis is not None,"未能建立 X 方向中心线")
            for shape in op["profiles"]:
                draw(model,shape)
        finally:
            manager.AddToDB = old
        status = {"status":"skipped"}
        if define:
            try:
                status = fully_define_sketch(model)
            except (ValueError,RuntimeError) as e:
                status = {"status":"review_required","error":str(e)}
    depth = mm(op.get("depth",0))
    if op["op"]=="revolve":
        from sw_part import _ensure_sketch_selected
        model.ClearSelection2(True)
        _ensure_sketch_selected(model,ref)
        data = get(model.SelectionManager,"CreateSelectData")
        data.Mark = 4
        require(axis.Select4(True,data),"回转中心线选择失败")
        feat = model.FeatureManager.FeatureRevolve2(
            True,True,False,False,False,False,0,0,math.tau,0.,False,False,0.,0.,0,0.,0.,True,True,True)
    elif op["op"]=="cut":
        thru = op["lo"] is None
        feat = extrude_cut(model,ref,depth,direction=(not thru and op["lo"]==0),both_directions=thru)
    else:
        reverse = op["hi"] == 0
        feat = extrude_boss(model,ref,depth,direction=reverse,merge=True,
                            start_offset=0 if reverse else mm(op["lo"]))
    require(feat is not None,f"{op['name']} 创建失败，请复核草图和拉伸方向")
    feat.Name = op["name"]
    actual = str(get(feat,"Name"))
    require(actual == op["name"], f"特征命名冲突 {op['name']} / {actual}")
    model.ClearSelection2(True)
    return status

def measure(model,target):
    from sw_measure import collect_mass_properties,collect_bounding_box
    from sw_connect import get_com_member as get
    require(model.ForceRebuild3(False),"重建失败")
    bodies = len(get(model,"GetBodies2",0,False) or [])
    require(bodies == 1,f"需要一个连通实体，实际 {bodies}")
    vol = collect_mass_properties(model)["volume_mm3"]
    size = collect_bounding_box(model)["size_mm"]
    require(vol and size and all(d > 0 for d in size), "无法回读实体体积或包围盒")
    require(math.isclose(vol,target,abs_tol=.01,rel_tol=.0005),
            f"体积不符。原生实体 {vol} mm³，分层预估 {target:.6f} mm³，请检查约束是否改变几何")
    return dict(bodies=bodies,volume_mm3=vol,size_mm=size,expected_volume_mm3=target)

def hole_checks(job, geometry):
    from sw_review import validate_hole_positions
    cuts = [f for f in job["features"] if f["op"]=="cut"]
    if not cuts:
        if job["features"][0]["op"]=="revolve":
            pts = job["features"][0]["profiles"][0]["points"]
            r = min(y for x,y in pts)
            xs = [x for x,y in pts]
            if r>0 and any(a[1]==b[1]==r and math.isclose(abs(a[0]-b[0]),max(xs)-min(xs))
                           for a,b in zip(pts,pts[1:]+pts[:1])):
                axial = [h for h in geometry.get("holes",[]) if abs(h["axis"][0])>.99999
                         and abs(h["axial_length_mm"]-(max(xs)-min(xs)))<=.02]
                return validate_hole_positions({"holes":axial},[
                    dict(id="bore",diameter_mm=2*r,position_mm=[0,0,0])],.02,.02)
        return {"status":"not_applicable"}
    # Only demand full cylindrical walls for isolated, enclosed holes.
    base = outline(job["features"][0]["profiles"][0])
    shapes = [(s,outline(s)) for f in cuts for s in f["profiles"]]
    expected = []
    skipped = []
    for i,(s,g) in enumerate(shapes):
        if s["type"] != "circle":
            continue
        if not base.contains_properly(g) or any(g.intersects(h) for j,(_,h) in enumerate(shapes) if i!=j):
            skipped.append(i+1)
            continue
        expected.append(dict(id=f"C{i+1}",diameter_mm=s["d"],position_mm=[s["x"],s["y"],0]))
    result = validate_hole_positions(geometry,expected,.02,.02) if expected else {"status":"not_applicable"}
    result["skipped_nonisolated"] = skipped
    return result

def save_as(model,path):
    from sw_connect import create_empty_dispatch_variant,VARIANT,pythoncom
    require(not path.exists(),f"文件已存在 {path}")
    errors,warnings = [VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0) for _ in range(2)]
    model.ClearSelection2(True)
    ok = model.Extension.SaveAs(str(path),0,1,create_empty_dispatch_variant(),errors,warnings)
    require(ok and not errors.value and path.is_file() and path.stat().st_size > 0,
            f"保存失败 {path}，错误 {errors.value} 警告 {warnings.value}")
    if path.suffix.lower()==".step":
        with path.open("rb") as f:
            require(b"ISO-10303-21" in f.read(128),"STEP 文件头错误")
    return dict(path=str(path),bytes=path.stat().st_size,sha256=digest(path),warnings=warnings.value,
                modified=dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat())

def check_identity(sw,model):
    import pythoncom
    from sw_connect import get_com_member as get
    def identity(doc):
        return doc._oleobj_.QueryInterface(pythoncom.IID_IUnknown)
    require(model is not None and identity(sw.ActiveDoc)==identity(model),"活动文档已发生变化，已停止")
    title = str(get(model,"GetTitle"))
    same = [d for d in (get(sw,"GetDocuments") or []) if str(get(d,"GetTitle"))==title]
    require(len(same)==1 and identity(same[0])==identity(model),"文档身份或标题不唯一")

def test_edit(model,job,report):
    """Exercise the in-memory copy only when the thickness is the whole stack."""
    from sw_connect import get_com_member as get
    from sw_review import collect_geometry_measurements
    fs = job["features"]
    if fs[0]["op"]!="base" or fs[0]["hi"]!=0 or any(f["op"]!="cut" or f["lo"] is not None for f in fs[1:]):
        return {"status":"skipped","reason":"仅自动试改等厚贯穿件"}
    dim = get(model,"Parameter","D1@"+fs[0]["name"])
    require(dim is not None,"未找到基体拉伸尺寸")
    old = float(get(dim,"SystemValue"))
    require(math.isclose(old*1000,fs[0]["depth"],abs_tol=.0001),"拉伸尺寸身份不符")
    try:
        dim.SystemValue = old * 1.1
        result = measure(model,job["volumes_mm3"][-1]*1.1)
        check = hole_checks(job,collect_geometry_measurements(model))
        require(check["status"]!="fail","改厚后孔位异常")
        require(math.isclose(result["size_mm"][2],old*1100,abs_tol=.02), "厚度修改未生效")
        return {"status":"pass","before_mm":old*1000,"trial_mm":old*1100,"holes":check["status"]}
    finally:
        dim.SystemValue = old
        measure(model,job["volumes_mm3"][-1])

def run(session,job,dest,args,ev):
    from sw_connect import get_com_member as get
    from sw_review import run_review,set_standard_view
    from sw_appearance import set_document_appearance,verify_appearance
    sw = session.sw
    name = job["name"]
    native = dest/(name+".SLDPRT")
    before = list(get(sw,"GetDocuments") or [])
    ev["existing_document_count"] = len(before)
    for doc in before:
        title = str(get(doc,"GetTitle")).casefold()
        require(title not in (native.name.casefold(),name.casefold()),"同名文档已打开，请换名")
    model = session.new_part()
    check_identity(sw,model)
    require(not get(model,"GetPathName") and get(model,"GetType")==1, "无法确认是新零件")
    for i,op in enumerate(job["features"]):
        print("创建",op["name"],flush=True)
        check_identity(sw,model)
        entry = dict(name=op["name"])
        ev["stages"].append(entry)
        entry["sketch"] = feature(model,op,not args.no_define)
        entry.update(measure(model,job["volumes_mm3"][i]))
    if args.rgb:
        require(set_document_appearance(model,args.rgb) and verify_appearance(model,args.rgb)["ok"],"设置外观失败")
    check_identity(sw,model)
    set_standard_view(model)
    ev["files"].append(save_as(model,native))
    require(Path(get(model,"GetPathName")).resolve()==native,"另存路径回读失败")
    session.close(model)
    require(not sw.GetOpenDocumentByName(str(native)), "未能关闭本轮文件，无法确认重开")
    model = session.open(str(native),silent=True)
    check_identity(sw,model)
    require(Path(get(model,"GetPathName")).resolve()==native,"重开路径不匹配")
    ev["reopened"] = measure(model,job["volumes_mm3"][-1])
    actual = ev["reopened"]["size_mm"]
    require(all(math.isclose(a,b,abs_tol=.03,rel_tol=.0005) for a,b in zip(actual,job["size_mm"])),
            f"包围盒差异，实际 {actual}，计划 {job['size_mm']}，请复查边界极值")
    if args.rgb:
        ev["appearance"] = verify_appearance(model,args.rgb)
        require(ev["appearance"]["ok"],"保存后颜色不一致")
    failures = []
    for ext in dict.fromkeys(args.export):
        check_identity(sw,model)
        suffix = "igs" if ext=="iges" else ext
        try:
            ev["files"].append(save_as(model,dest/(name+"."+suffix)))
        except Exception as exc:
            failures.append(str(exc))
    if failures:
        ev["export_errors"] = failures
    check_identity(sw,model)
    report,path = run_review(model,dest/"review",basename=name,expected_outputs=[item["path"] for item in ev["files"]])
    ev.update(report=str(path),review=report["evaluation"],sketches=report["sketch_quality"],
              holes=hole_checks(job,report["cad_spec"]))
    require(ev["review"]["status"]!="fail",f"审查失败 {path} {ev['review']['issues']}")
    require(ev["holes"]["status"]!="fail",f"孔轴回读不匹配 {ev['holes']}")
    for item in report["previews"]:
        p = Path(item["path"])
        with Image.open(p) as im:
            im.save(dest/(p.stem.split("_")[-1]+".png"))
    check_identity(sw,model)
    ev["edit_test"] = test_edit(model,job,report)
    require(digest(native)==ev["files"][0]["sha256"],"重开验证期间原生文件发生变化")
    require(not failures, "部分导出失败，详见 evidence.json。"+" / ".join(failures))
    ev["geometry_check"] = "pass"
    if ev["sketches"]["status"]!="pass" or ev["review"]["status"]!="pass" or any(i["warnings"] for i in ev["files"]):
        ev["geometry_check"] = "review_required"

def build(job,dest,args):
    require(os.name=="nt","SOLIDWORKS 原生建模需要 Windows")
    require((backend_path()/"sw_session.py").is_file(),"请配置同级 solidworks-automation，或指定 SW_AUTOMATION_HOME")
    sys.path.insert(0,str(backend_path()))
    os.environ["SW_AUTO_INSTALL_DEPENDENCIES"] = "off"
    from sw_preflight import run_preflight
    run_preflight(allow_install=False)
    from sw_process import solidworks_processes
    from sw_session import SolidWorksSession
    ev = dict(geometry_check="failed",visual_review="pending",mode=job["mode"],stages=[],files=[])
    try:
        with exclusive():
            instances = solidworks_processes()
            require(instances is not None and len(instances)<=1,"无法确定唯一 CAD 实例")
            if instances and args.year:
                require(args.year in instances.values(),"正在运行其他版本，不能另开实例")
            with SolidWorksSession(version=args.year,wait_seconds=60,visible=True) as session:
                ev["session"] = session.connection_info
                run(session,job,dest,args,ev)
    except Exception as exc:
        ev["error"] = str(exc)
        raise
    finally:
        write_json(dest/"evidence.json",ev)
    print("geometry_check",ev["geometry_check"],"visual_review pending",dest,flush=True)
