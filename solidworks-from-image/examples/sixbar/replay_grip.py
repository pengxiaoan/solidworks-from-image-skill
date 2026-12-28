"""Play a measured opening/closing signal through the native six-bar reference finger.

Usage in the solidworks-automation Python environment:
    python -B replay_grip.py drive.json --assembly assembly01/SixBar_Finger.SLDASM --out frames

Requires Windows, SOLIDWORKS 2025, pywin32, Pillow and the solidworks-automation
backend. Set SW_AUTOMATION_HOME if the backend is not beside this skill. This
captures the SOLIDWORKS application window, including its UI. Use --check-only
to validate the reference files without connecting to CAD or taking screenshots.
"""
from __future__ import annotations
import argparse
import csv
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from contextlib import contextmanager

from verify_grip import DRIVER, drive_angles, read, reference_pose

LINKS = {"AB": "01_Frame", "ACF": "02_Proximal", "CDE": "03_Middle",
         "BD": "04_Tendon", "FG": "05_Coupler", "EGT": "06_Distal"}
PIVOTS = "ABCDEFG"


def require(test, message):
    if not test:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)


def verify_inputs(asm, path):
    require(asm.name.lower() == "sixbar_finger.sldasm", "Expected SixBar_Finger.SLDASM")
    angles = drive_angles(path)
    meta = read(asm.with_name("cad_check.json"))
    require("pose" in meta, "Expected a successful linkage-cad report")
    reference_pose(meta)
    files = [asm]+[asm.with_name(k+".SLDPRT") for k in [*LINKS.values(), "07_Pin"]]
    require(all(sha(p) == meta["sha256"][p.name] for p in files),
            "Assembly or part modified. Select the unmodified example folder.")
    return meta, angles, files


@contextmanager
def exclusive():
    import msvcrt
    with (Path(tempfile.gettempdir())/"codex-sw-image.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def memory_check(start=False):
    class Status(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (item, ctypes.c_ulonglong) for item in
            ("total", "free", "limit", "commit_free", "vm", "vm_free", "extra")]
    value = Status()
    value.size = ctypes.sizeof(value)
    require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(value)), "Memory status unavailable")
    minimum = min(value.free, value.commit_free)/2**30
    require(minimum > (4.5 if start else 1.25), "Not enough free memory for this capture")


def handle(obj, name):
    import win32gui
    from sw_connect import get_com_member as get
    for option in (name, name+"x64"):
        try:
            if hasattr(obj, "_FlagAsMethod"):
                obj._FlagAsMethod(option)
            hwnd = int(get(obj, option))
            if win32gui.IsWindow(hwnd):
                return hwnd
        except Exception:
            continue
    raise RuntimeError("SOLIDWORKS window not found")


def identity(session, model, asm):
    import pythoncom
    from sw_connect import get_com_member as get
    active = session.sw.ActiveDoc
    require(active is not None and
            active._oleobj_.QueryInterface(pythoncom.IID_IUnknown) ==
            model._oleobj_.QueryInterface(pythoncom.IID_IUnknown) and
            Path(get(model, "GetPathName")).resolve() == asm,
            "The active document changed, stopping playback")


def grab(frame, model, pid):
    """Capture the owned SOLIDWORKS frame only, never the desktop."""
    import win32gui, win32process, win32ui
    from PIL import Image
    require(win32process.GetWindowThreadProcessId(frame)[1] == pid
            and win32gui.IsWindowVisible(frame) and win32gui.IsWindowEnabled(frame)
            and win32gui.IsChild(frame, handle(model.ActiveView, "GetViewHWnd")),
            "Unexpected, hidden or blocked application window")
    left, top, right, bottom = win32gui.GetWindowRect(frame)
    width, height = right-left, bottom-top
    require(500 < width < 8000 and 400 < height < 5000, "Unsupported window size")
    paint = ctypes.windll.user32.PrintWindow
    paint.argtypes = wintypes.HWND, wintypes.HDC, wintypes.UINT
    paint.restype = wintypes.BOOL
    raw = win32gui.GetWindowDC(frame)
    screen = win32ui.CreateDCFromHandle(raw)
    dc = screen.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(screen, width, height)
        old = dc.SelectObject(bitmap)
        try:
            require(paint(frame, dc.GetSafeHdc(), 2), "PrintWindow failed")
            return Image.frombytes("RGB", (width, height), bitmap.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        finally:
            dc.SelectObject(old)
    finally:
        dc.DeleteDC()
        win32gui.DeleteObject(bitmap.GetHandle())
        win32gui.ReleaseDC(frame, raw)


def setup_view(session, model):
    from sw_connect import get_com_member as get
    from sw_assembly import create_math_transform
    # Fixed, nearly side-on. Leave room for extension and flexion.
    a, b = map(math.radians, (-15., 9.))
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    values = [ca, -sa*sb, sa*cb, 0., cb, sb, -sa, -ca*sb, ca*cb, 0., 0., 0., 1., 0., 0., 0.]
    model.ActiveView.Orientation3 = create_math_transform(session.sw, values)
    get(model, "ViewZoomtofit2")
    model.ActiveView.Scale2 *= .748
    get(model, "GraphicsRedraw2")


def matrix(component):
    from sw_connect import get_com_member as get
    tr = list(get(component.Transform2, "ArrayData"))
    require(len(tr) == 16 and abs(tr[8]-1.) < 1e-6, "Unexpected or tilted component")
    return tr


def world(tr, x=0., y=0.):
    # Coordinates in mm, +x right, +y down. These come from native transforms.
    return (x*complex(*tr[0:2])+y*complex(*tr[3:5])+1000*complex(*tr[9:11])).conjugate()


def bind(model, asm, meta):
    from sw_connect import get_com_member as get
    instances = list(get(model, "GetComponents", True) or [])
    require(len(instances) == 13, "Expected six links and seven pins")
    result = {}
    def take(name, desired):
        path = asm.with_name(name+".SLDPRT")
        options = [(abs(world(matrix(c))-complex(*desired)), i)
                   for i, c in enumerate(instances) if Path(get(c, "GetPathName")).resolve() == path]
        require(options, "Missing local part "+name)
        delta, index = min(options)
        require(delta < .002, "Changed initial pose for "+name)
        return instances.pop(index)
    start = meta["pose"]["points_mm"]
    for key, name in LINKS.items():
        result[key] = take(name, start[key[0]])
    for pivot in PIVOTS:
        result[pivot] = take("07_Pin", start[pivot])
    return result


def measure(components, meta, target, current, initial_z):
    mat = {k: matrix(c) for k, c in components.items()}
    local = meta["layout"]["link_local_centers_mm"]
    points = {j: world(mat[j]) for j in PIVOTS}
    points["T"] = world(mat["EGT"], *local["EGT"]["T"])
    residuals = [abs((v[11]-initial_z[k])*1000) for k, v in mat.items()]
    for name, locations in local.items():
        residuals.extend(abs(world(mat[name], *coords)-points[j]) for j, coords in locations.items())
    start = meta["pose"]["points_mm"]
    residuals.extend(abs(points[k]-complex(*start[k])) for k in "AB")
    require(max(residuals) < .002, "Joint closure or base drift exceeds 0.002 mm")
    # Compare the driven angle with independent geometric readback from A, B and C.
    delta = (points["C"]-points["A"])/(points["B"]-points["A"])
    measured = math.degrees(math.atan2(delta.imag, delta.real))
    require(max(abs(target-current), abs(target-measured)) < .0001, "Angle readback failed")
    return {"requested_deg": target, "parameter_deg": current, "measured_deg": measured,
            "max_closure_mm": max(residuals), "points_mm": {k: [v.real, v.imag] for k, v in points.items()}}


def ensure_mates(model):
    from sw_assembly import inspect_native_mates
    report = inspect_native_mates(model)
    require(report["status"] == "pass" and len(report["mates"]) == 27 and
            all(not v["suppressed"] and v["health"]["health_status"] == "healthy" for v in report["mates"]),
            "Mate readback was incomplete or unhealthy")


def play(session, asm, out, angles, meta):
    import win32gui
    from sw_connect import get_com_member as get
    require(session.connection_info.get("started_by_cad_studio") and not get(session.sw, "GetDocuments"),
            "Use a fresh SOLIDWORKS process")
    model = session.open(str(asm), read_only=True, silent=True)
    identity(session, model, asm)
    require(model.ForceRebuild3(False), "Cannot rebuild example")
    ensure_mates(model)
    cc = bind(model, asm, meta)
    initial_z = {key: matrix(c)[11] for key, c in cc.items()}
    setup_view(session, model)
    frame = handle(get(session.sw, "Frame"), "GetHWnd")
    pid = session.connection_info["process_id"]
    l, t, r, b = win32gui.GetWindowRect(frame)
    x, y, u, v = win32gui.GetWindowRect(handle(model.ActiveView, "GetViewHWnd"))
    write(out/"rect.json", [r-l, b-t, x-l, y-t, u-l, v-t])
    previous = start = math.degrees(model.Parameter(DRIVER).SystemValue)
    require(abs(start-meta["driver"]["start_deg"]) < 1e-5, "Initial angle mismatch")

    def move(target):
        nonlocal previous
        count = max(1, math.ceil(abs(target-previous)/4.))
        dim = model.Parameter(DRIVER)
        for j in range(1, count+1):
            identity(session, model, asm)
            # The only modelling write is D1@Input_A, in memory on a read-only document.
            dim.SystemValue = math.radians(previous+(target-previous)*j/count)
            require(model.ForceRebuild3(False), "Rebuild failed")
        previous = target
        return measure(cc, meta, target, math.degrees(dim.SystemValue), initial_z)

    records = []
    for i, target in enumerate(angles):
        memory_check()
        row = move(target)
        get(model, "GraphicsRedraw2")
        time.sleep(.55 if i == 0 else .08)
        identity(session, model, asm)
        image = grab(frame, model, pid)
        require(image.size == (r-l, b-t), "Frame size changed")
        image.save(out/f"move{i:03d}.png", compress_level=1)
        records.append(dict(frame=i, seconds=i/30., **row))
        if i % 15 == 0:
            print("Frame", i, round(row["measured_deg"], 4), "deg", flush=True)
    move(start)
    ensure_mates(model)
    bind(model, asm, meta)
    session.close(model)
    return records


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("drive", type=Path, help="JSON array of 180 angle commands in degrees")
    cli.add_argument("--assembly", type=Path, required=True)
    cli.add_argument("--out", type=Path, help="New or empty folder for screenshots and motion data")
    cli.add_argument("--version", type=int, default=2025)
    cli.add_argument("--check-only", action="store_true", help="Check input files without starting SOLIDWORKS")
    args = cli.parse_args()
    asm, curve = args.assembly.resolve(), args.drive.resolve()
    meta, angles, files = verify_inputs(asm, curve)
    if args.check_only:
        print("Validated", len(angles), "angles and", len(files), "native files.")
        return
    if args.out is None:
        cli.error("--out is required for replay")
    out = args.out.resolve()
    require(sys.platform == "win32", "Windows required")
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        pass
    backend = Path(os.environ.get("SW_AUTOMATION_HOME", Path(__file__).resolve().parents[3]/"solidworks-automation"))
    require((backend/"scripts/sw_session.py").is_file(), "Set SW_AUTOMATION_HOME to solidworks-automation")
    sys.path.insert(0, str(backend/"scripts"))
    private = Path(os.environ["LOCALAPPDATA"])/"Codex"/"solidworks"/f"image-tools-py{sys.version_info.major}{sys.version_info.minor}"
    if private.is_dir():
        sys.path.append(str(private))
    os.environ["SW_AUTO_INSTALL_DEPENDENCIES"] = "off"
    from sw_preflight import run_preflight
    from sw_session import SolidWorksSession
    from sw_process import solidworks_processes
    run_preflight(allow_install=False)
    memory_check(start=True)
    with exclusive():
        require(solidworks_processes() == {}, "SOLIDWORKS already open or instance list unavailable")
        require(not out.exists() or not any(out.iterdir()), "Choose a new output folder")
        out.mkdir(parents=True, exist_ok=True)
        with SolidWorksSession(version=args.version, wait_seconds=90, max_documents=24) as session:
            records = play(session, asm, out, angles, meta)
    require(all(sha(p) == meta["sha256"][p.name] for p in files), "Native file digest mismatch")
    summary = dict(scope="Temporal transfer to a pre-existing six-bar finger. No geometry recovery from OpenHand.",
                   driver=DRIVER, fps=30, frame_count=len(records), coordinates="mm from A, +X right, +Y down",
                   drive_sha256=sha(curve), assembly_sha256=sha(asm), source_files_unchanged=True,
                   min_deg=min(angles), max_deg=max(angles),
                   max_angle_error_deg=max(abs(x["requested_deg"]-x["measured_deg"]) for x in records),
                   max_closure_mm=max(x["max_closure_mm"] for x in records))
    write(out/"motion.json", dict(**summary, frames=records))
    with (out/"motion.csv").open("x", encoding="utf-8-sig", newline="") as file:
        rows = csv.writer(file)
        rows.writerow(["frame", "time_s", "command_deg", "native_deg", "tip_x_mm", "tip_y_mm", "max_closure_mm"])
        for row in records:
            rows.writerow([row["frame"], row["seconds"], row["requested_deg"], row["measured_deg"],
                           *row["points_mm"]["T"], row["max_closure_mm"]])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
