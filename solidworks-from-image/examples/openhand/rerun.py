"""Rebuild the annotated OpenHand example. Other videos need their own geometry and landmarks."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
SW = ROOT.parents[1] / "scripts"
if __name__ == "__main__":
    sys.path.insert(0, str(SW))


def configure(parser):
    parser.add_argument("video", type=Path, nargs="?", default=ROOT/"OpenHand_Grab6s.mp4",
                        help="仅匹配随包原画幅 6 秒片段，省略时用示例源文件")
    parser.add_argument("--out", type=Path, required=True, help="新目录或空目录")
    parser.add_argument("--link-mm", type=float, default=70, help="近节 A–C 轴距，默认暂定 70 mm")
    parser.add_argument("--step", action="store_true", help="导出彩色 STEP 并回读检查，需要 OCP")
    parser.add_argument("--html", action="store_true", help="生成原片叠加、三维回放与 GLB 导出页，需要 Node.js 及 viewer 依赖")
    parser.add_argument("--check-poses", action="store_true", help="检查 180 帧刚性实体干涉，需要 OCP")
    parser.add_argument("--native", action="store_true", help="在独立 SOLIDWORKS 2025 会话生成两套固定装配")


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)


def assembly(parts, instances, factor):
    """Convert nominal millimetres to the supplied scale, retaining directions and angles."""
    result = json.loads(json.dumps(dict(parts=list(parts.values()), instances=instances)))
    if factor != 1:
        for part in result["parts"]:
            for key in ("depth", "bevel"):
                part[key] *= factor
            profile = part["profile"]
            if isinstance(profile, list):
                part["profile"] = [[x*factor, y*factor] for x, y in profile]
            else:
                profile["r"] *= factor
            part["holes"] = [[v*factor for v in hole] for hole in part["holes"]]
        for item in result["instances"]:
            item["pos"] = [v*factor for v in item["pos"]]
    return result


def check_poses(out, rig, poses, factor):
    from plan import digest
    from interference import test
    results = []
    for pose in poses:
        parts = rig.make(pose["alpha"], pose["beta"])
        report = test(assembly(rig.parts, parts, factor), .002)
        results.append(dict(frame=pose["frame"], pairs=report["pairs_tested"], overlaps=report["hits"]))
        if report["count"] or pose["frame"] % 20 == 0:
            print("Frame", pose["frame"], "overlaps", report["count"], flush=True)
    count = sum(bool(r["overlaps"]) for r in results)
    write(out/"interference.json", dict(
        scope="Discrete rigid poses only. Excludes ball, wires, internal mechanics and between-frame motion.",
        source_sha256=digest(out/"assembly.json"), poses_sha256=digest(out/"poses.json"),
        frames=len(results), min_mm3=.002, interfering_frames=count, measurements=results))
    print("Frames with overlaps > 0.002 mm³:", count)


def run_example(args):
    from plan import digest, fresh, require
    require(math.isfinite(args.link_mm) and args.link_mm > 0, "轴距应为有限正数")
    vid = args.video.resolve()
    seeds = ROOT/"anchors.json"
    sha = digest(vid)
    require(sha == json.loads(seeds.read_text("utf8"))["video_sha256"],
            "仅支持随包的 OpenHand_Grab6s.mp4。其他实拍请重新标注，用 grip-track 或另建几何。")
    require(importlib.util.find_spec("scipy") is not None, "整机拟合需要与 NumPy 兼容的 SciPy")
    if args.step or args.check_poses:
        require(importlib.util.find_spec("OCP") is not None, "请安装 cadquery-ocp-novtk==7.9.3.1.1")
    if args.html:
        node = shutil.which("node")
        require(node, "生成交互页需 Node.js 18 或更新版本，见 examples/openhand/viewer/README.md")
    if args.native:
        from native import backend_path
        require(os.name == "nt" and (backend_path()/"sw_session.py").is_file(),
                "原生建模需要 Windows、SOLIDWORKS 2025 和 solidworks-automation，检查 SW_AUTOMATION_HOME")
    out = fresh(args.out)
    # Forward the version-specific library folder added in plan.py to child processes.
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p and Path(p).is_dir())

    def run(file, *params):
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(file), *map(str, params)],
                       env=env, check=True)

    run(SW/"sw_image.py", "grip-track", vid, "--anchors", seeds, "--out", out/"track")
    run(ROOT/"measure_openhand.py", vid, out/"track/tracking.json", "--out", out/"points.json")
    import rig
    factor = args.link_mm/rig.L
    run(ROOT/"fit.py", out, factor)
    poses = json.loads((out/"poses.json").read_text("utf8"))
    require(len(poses) == 180 and all(p["frame"] == i for i, p in enumerate(poses)), "姿态序列不完整")
    closed = assembly(rig.parts, rig.make(), factor)
    opened = assembly(rig.parts, rig.make(poses[176]["alpha"], poses[176]["beta"]), factor)
    write(out/"assembly.json", closed)
    write(out/"open.json", opened)
    write(out/"record.json", dict(
        video_sha256=sha, example="OpenHand", frames=len(poses), fps=30, link_mm=args.link_mm,
        parts=len(closed["parts"]), instances=len(closed["instances"]),
        scope="Clip-specific manual profiles. The closed pose is nominal. Poses are fits, not motion mates.",
        coordinates="scale in px/mm, ballLocal in mm, origin/ballXY/ballRadius/fit in px, angles in degrees"))
    if args.html:
        subprocess.run([node, str(ROOT/"viewer/build.cjs"), str(out)], check=True)
    if args.step:
        run(ROOT/"export.py", out/"assembly.json", out/"OpenHand.STEP", "--report", out/"readback.json")
    if args.check_poses:
        check_poses(out, rig, poses, factor)
    if args.native:
        run(ROOT/"rebuild_hand.py", out/"assembly.json", "--out", out/"SW", "--state", out/"closed_state")
        run(ROOT/"build_open.py", out/"open.json", out/"SW", "--state", out/"open_state")
    print("Output", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    run_example(parser.parse_args())
