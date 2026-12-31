"""Image reconstruction. Use a separate, new output directory for each run."""
import argparse
from pathlib import Path
import sys
sys.dont_write_bytecode = True

def cli():
    parser = argparse.ArgumentParser(description="SOLIDWORKS 图片建模、星形发动机动图反推与视频机构重建")
    items = parser.add_subparsers(dest="cmd",required=True)
    items.add_parser("doctor",help="检查环境，不启动 CAD")
    items.add_parser("selftest",help="离线识图、参数和几何回归检查")
    radial = items.add_parser("radial",help="从正视七缸星形机构 GIF 反推销距，留出半圈验证")
    radial.add_argument("input",type=Path,help="等角步进、旋转一周的七缸机构动图")
    radial.add_argument("--crank-radius",type=float,required=True,help="指定曲柄半径 mm，作为标尺")
    radial.add_argument("--pin-radius-px",type=float,default=3.5,help="黑色圆形标记半径，默认 3.5 像素")
    radial.add_argument("--data-only",action="store_true",help="只导出 JSON 和 CSV，不依赖 ezdxf")
    radial.add_argument("--out",required=True,type=Path,help="新目录或空目录")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"examples"/"openhand"))
    import rerun
    rerun.configure(items.add_parser("openhand",help="用随包实拍与标注复现双推杆机械手整机"))
    tracker = items.add_parser("grip-track",help="按手标关键帧双向跟踪近节和推杆的四点轨迹")
    tracker.add_argument("input",type=Path,help="本地等帧率视频")
    tracker.add_argument("--anchors",type=Path,required=True,help="含首末帧的四点标注 JSON")
    tracker.add_argument("--out",type=Path,required=True,help="新目录或空目录")
    grip = items.add_parser("grip-drive",help="将推杆和近节的四点实拍轨迹转换为参考装配的驱动曲线")
    grip.add_argument("input",type=Path,help="逐帧像素坐标 tracking.json")
    grip.add_argument("--observed",type=float,nargs=2,required=True,metavar=("OPEN","CLOSED"),help="画面张开和闭合时的相对投影角，单位度")
    grip.add_argument("--target",type=float,nargs=2,required=True,metavar=("OPEN","CLOSED"),help="参考装配可用的张开和闭合角，单位度")
    grip.add_argument("--out",type=Path,required=True,help="新目录或空目录")
    link = items.add_parser("linkage",help="从固定侧视标记视频拟合平面六杆，留出尾段验证")
    link.add_argument("input",type=Path,help="等帧率视频")
    link.add_argument("--seeds",type=Path,required=True,help="首帧 A B C D E F G T 像素坐标 JSON")
    link.add_argument("--base-mm",type=float,required=True,help="固定铰 A、B 的中心距 (mm)")
    link.add_argument("--holdout",type=int,default=30,help="末尾几帧不参与拟合，默认 30")
    link.add_argument("--pose-frame",type=int,default=0,help="供原生建模的重建帧，从 0 开始")
    link.add_argument("--simulation",action="store_true",help="将输入标为仿真示例")
    link.add_argument("--html",action="store_true",help="根据本地 MP4 生成互动复核页")
    link.add_argument("--out",required=True,type=Path,help="新目录或空目录")
    assembly = items.add_parser("linkage-cad",help="将六杆姿态建成原生装配，按需逐帧回验")
    assembly.add_argument("input",type=Path,help="linkage 输出的 pose.json")
    assembly.add_argument("--motion",type=Path,help="同次输出的 linkage.json，逐帧驱动并读取坐标")
    assembly.add_argument("--out",type=Path,required=True,help="新目录或空目录")
    assembly.add_argument("--version",type=int,default=2025,help="SOLIDWORKS 主版本，默认 2025")
    multi = items.add_parser("multiview",help="对齐正面与侧面、顶底面、背面照片，生成可编辑方案")
    for view,title in [("front","正面"),("back","背面"),("right","右面"),("left","左面"),
                       ("top","顶面"),("bottom","底面")]:
        multi.add_argument("--"+view,required=view=="front",type=Path,help=title+"轮廓照片")
    multi.add_argument("--out",required=True,type=Path,help="新目录或空目录")
    multi.add_argument("--name",default="MultiViewPart")
    multi.add_argument("--width",type=float,help="实测正面总宽 mm")
    multi.add_argument("--thickness",type=float,help="实测前后总厚 mm")
    multi.add_argument("--max-error",type=float,default=.03,help="视图间相对偏差上限，默认 0.03")
    multi.add_argument("--patterns",action="store_true",help="拟合正面单组规则孔阵列")
    multi.add_argument("--threshold",type=int,help="全部照片的分割阈值，默认各自自适应")
    multi.add_argument("--min-area",type=float,default=40,help="最小孔面积 px²")
    multi.add_argument("--tolerance",type=float,default=1.8,help="轮廓拟合像素容差")
    hull = items.add_parser("hull",help="已知方位角的环拍轮廓重建参考 STL")
    hull.add_argument("input",type=Path,help="环拍照片与角度清单 JSON")
    hull.add_argument("--out",required=True,type=Path,help="新目录或空目录")
    report = items.add_parser("review",help="目检后写入核对记录和本地 HTML 报告")
    report.add_argument("input",type=Path,help="本轮 build 输出目录")
    report.add_argument("--note",required=True,help="实际目检结论与剩余问题")
    report.add_argument("--trace",type=Path,help="可选的同源 trace 或 multiview 目录")
    for cmd,title in [("trace","提取单平面轮廓"),("check","校验方案，不启动 CAD"),("build","生成并重新打开原生零件")]:
        p = items.add_parser(cmd,help=title)
        p.add_argument("input",type=Path,help="图像" if cmd=="trace" else "plan.json")
        p.add_argument("--out",required=True,type=Path,help="新目录或空目录")
        if cmd=="trace":
            p.add_argument("--name",default="ImagePart")
            scale = p.add_mutually_exclusive_group()
            scale.add_argument("--width",type=float,help="轮廓外接框水平总宽 mm")
            scale.add_argument("--span",nargs=5,type=float,metavar=("X1","Y1","X2","Y2","MM"))
            scale.add_argument("--quad",nargs=8,type=float,help="已知矩形左上、右上、右下、左下四角像素坐标")
            p.add_argument("--face-size",nargs=2,type=float,metavar=("W","H"),help="用于 --quad 的真实矩形尺寸 mm")
            p.add_argument("--crop",nargs=4,type=int,metavar=("X","Y","W","H"))
            p.add_argument("--thickness",type=float)
            p.add_argument("--patterns",action="store_true",help="尝试把同径圆孔归为同心均布组或四角孔组")
            p.add_argument("--turn",action="store_true",help="水平轴回转件的对称实心侧影")
            p.add_argument("--bore",type=float,help="回转件已知轴向通孔直径 mm")
            p.add_argument("--snap",type=float,default=0,help="像素拟合取整步长 mm")
            p.add_argument("--lines",action="store_true",help="分离的闭合线稿，默认实心剪影")
            p.add_argument("--threshold",type=int,help="指定灰度阈值，默认 Otsu")
            p.add_argument("--min-area",type=float,default=40,help="最小孔面积 px²")
            p.add_argument("--tolerance",type=float,default=1.8,help="轮廓容差 px")
        if cmd=="build":
            p.add_argument("--year",type=int,help="已装版本年份，默认连接当前版本")
            p.add_argument("--rgb",type=int,nargs=3,metavar=("R","G","B"))
            p.add_argument("--export",nargs="+",default=[],choices=["step","stl","iges","x_t"])
            p.add_argument("--no-define",action="store_true",help="跳过自动约束，保留可编辑草图并标为需复核")
    args = parser.parse_args()
    from plan import read_json,prepare,require
    if args.cmd=="radial":
        from radial import reconstruct
        reconstruct(args)
        return
    if args.cmd=="openhand":
        rerun.run_example(args)
        return
    if args.cmd=="grip-track":
        from grip_track import track
        track(args)
        return
    if args.cmd=="grip-drive":
        from grip import drive
        drive(args)
        return
    if args.cmd=="linkage-cad":
        from linkage_cad import build_linkage
        build_linkage(args.input,args.out,args.version,args.motion)
        return
    if args.cmd=="linkage":
        from linkage import reconstruct
        reconstruct(args)
        if args.html:
            from linkage_review import generate
            generate(args.out/"linkage.json",args.input,args.out/"review.html")
        return
    if args.cmd=="selftest":
        import unittest,selftest,test_multiview,test_hull,test_linkage,test_grip_track,test_openhand,test_radial
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(module)
                                   for module in (selftest,test_multiview,test_hull,test_linkage,test_grip_track,test_openhand,test_radial))
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            sys.exit(1)
        return
    if args.cmd=="multiview":
        from multiview import reconstruct
        reconstruct(args)
        return
    if args.cmd=="hull":
        from hull import reconstruct
        reconstruct(args)
        return
    if args.cmd=="review":
        from summary import report
        report(args.input,args.note,args.trace)
        return
    if args.cmd=="doctor":
        import shapely,cv2,numpy,PIL,os
        print(sys.executable,"OpenCV",cv2.__version__,"Shapely",shapely.__version__,"NumPy",numpy.__version__,"Pillow",PIL.__version__)
        from importlib.util import find_spec
        for package,purpose in [("scipy","OpenHand 姿态拟合"),("OCP","OpenHand 彩色 STEP 与离散干涉"),
                                ("ezdxf","星形机构 DXF 与交互复核")]:
            print(purpose, package, "已找到" if find_spec(package) else "可选，未安装")
        if os.name != "nt":
            print("离线模式，可用 trace、multiview、hull、radial、linkage、grip-track、grip-drive、check 和 openhand（需 SciPy）")
            return
        from native import backend_path
        print("backend",backend_path())
        sys.path.insert(0,str(backend_path()))
        from sw_preflight import run_preflight
        run_preflight(allow_install=False)
        from sw_process import solidworks_processes
        print("SOLIDWORKS preflight OK, processes",solidworks_processes())
        return
    if args.cmd=="trace":
        from recognize import trace
        trace(args)
        return
    if args.cmd=="build" and args.rgb:
        require(all(0 <= v <= 255 for v in args.rgb),"RGB 分量应在 0 到 255 之间")
    job,dest = prepare(read_json(args.input),args.out)
    print("XYZ mm",*[round(v,4) for v in job["size_mm"]],"V mm3",round(job["volumes_mm3"][-1],4),dest,flush=True)
    if args.cmd=="build":
        from native import build
        build(job,dest,args)

if __name__=="__main__":
    try:
        cli()
    except Exception as e:
        print(type(e).__name__,str(e),file=sys.stderr)
        sys.exit(1)
