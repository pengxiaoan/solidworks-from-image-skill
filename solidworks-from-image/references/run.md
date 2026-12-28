# 运行与复核

在 PowerShell 7 中将 `$swImage` 设为本技能的 `scripts\sw-image.ps1`。扩展名为 `.py` 的入口可用同一个解释器直接调用。所有命令均在任务目录执行，输出目录只能是空目录或新路径。文件名不要与已打开零件同名。

## 环境

- `& $swImage selftest` 在临时目录运行离线检查，覆盖单图与多视图、环拍网格、六杆拟合、四点跟踪、抓握映射和整机示例的素材、比例及零件放置。不会启动 SOLIDWORKS。多张照片请先看 [多角度重建](multiview.md)。
- `& $swImage doctor` 只检查依赖、COM 注册和已有进程。默认解释器是 `%LOCALAPPDATA%\Codex\solidworks\automation-venv\Scripts\python.exe`，可通过 `SW_IMAGE_PYTHON` 改为实际路径。原生后端查找同级 `solidworks-automation/scripts`，可用 `SW_AUTOMATION_HOME` 指向该技能的根目录。
- 离线基础环境需要 Python 3.11+、Pillow、NumPy、Shapely 2。图像识别、`linkage`、`grip-track` 和自测还需 OpenCV 4 或 5。整机姿态拟合另需 SciPy，彩色 STEP 与逐帧干涉另需 OCP，见 [OpenHand 示例](../examples/openhand/README.md)。原生步骤需要 Windows SOLIDWORKS、相应零件与装配模板、pywin32、comtypes 和上述后端。建模脚本不下载数据，不调用外部图像服务。
- 若缺图像库，在获准使用的 Python 环境补齐即可。下面写到本技能读取的用户级专用目录。已装过的环境不必重复运行。不要把别的 Python 版本的二进制包混入该目录。

```powershell
$py = Join-Path $env:LOCALAPPDATA 'Codex\solidworks\automation-venv\Scripts\python.exe'
$ver = & $py -c 'import sys; print("%d%d"%sys.version_info[:2])'
$dir = Join-Path $env:LOCALAPPDATA "Codex\solidworks\image-tools-py$ver"
& $py -m pip install --only-binary=:all: --target $dir "shapely>=2,<3" "opencv-python-headless>=4,<6" "numpy>=2,<3" Pillow
```

## 识图命令

```powershell
& $swImage trace '.\正面.png' --name Plate --width 120 --thickness 8 --out '.\v1\trace'
& $swImage trace '.\线稿.png' --lines --span 230 220 1130 220 90 --out '.\v2\trace'
& $swImage trace '.\轴套.png' --turn --width 100 --bore 10 --out '.\v3\trace'
& $swImage trace '.\斜拍.png' --quad 140 96 995 165 935 690 84 632 --face-size 120 72 --out '.\v4\trace'
```

像素以 EXIF 校正后的原图左上为原点，右、下为正。打开 `overlay.png` 核对拟合线，`trace.json` 中的序号对应各轮廓。若上传的图只有对话视觉内容，在上下文内读图手工构造参数，无需用户另存。路径和示例数值须替换。

- `--width` 为图中水平总宽，旋转摆放时它可能与零件长边不同。`--span x1 y1 x2 y2 mm` 用两个同平面像素点标尺。`--quad` 按左上、右上、右下、左下给出能确认为矩形的四角，配 `--face-size 宽 高`。三者互斥，后者只矫正该平面。缺少尺度默认水平总宽 100 mm。缺板厚默认 5 mm，均标记为假设。
- `--crop x y w h` 抠出单件并保留背景边缘，标尺坐标仍取原图。不要同时用四角校正。`--threshold 0..255` 指定阈值，默认按灰度直方图选取。实心掩膜支持亮底或暗底。`--lines` 仅用于闭合且分离的细线轮廓，不适用于带中心线、剖面线或连接标注的图。
- `--min-area 40` 控制最小候选面积 px²，`--tolerance 1.8` 控制轮廓拟合像素容差。`--snap 0.5` 示例会把拟合长度按 0.5 mm 取整，默认不取整。阶梯轴上对半径和轴向坐标取整，不代表公差。取整后重新核对总长和孔距。
- `--patterns` 可选，尝试把单组同径孔拟合为中心对称的四角矩形阵列或圆周均布阵列。核对 `HoleD`、`PitchX/Y` 或 `PCD`、`HoleCount`、`StartDeg`。识别仅在孔数和位置能一一对应且偏差较小时启用，仍属估算。用 `trace.json` 中的 `raw_px` 检查拟合前的位置。遇到偏心、多圈或非等距孔时保留原始孔位。
- `--turn` 要求关于水平轴对称的连续侧影。`--bore` 是另有依据的通孔直径。不要从单张外形侧影猜内径。`projection.png` 表示回转截面或板件正投影，不含透视效果。

## 建模与排错

```powershell
& $swImage check '.\v1\trace\plan.json' --out '.\v1\check'
& $swImage build '.\v1\trace\plan.json' --year 2025 --rgb 60 137 159 --export step stl --out '.\v1\cad'
```

- `--year` 可省略。`--rgb` 是外观色，不能据此推定材质、密度或牌号。`--export` 接受 `step stl iges x_t`，其中 IGES 使用 .igs 后缀。原生零件始终生成。用户要求 STL 时还要核实网格尺寸与单位。脚本使用同一实例的新文档，结束时关闭任务文档和本轮启动且已空的实例。多个实例、已有同名文档或当前文档身份变化时先解决冲突。
- `resolved.json` 列出展开后的尺寸、轮廓与每一步预计体积。拉伸体积通过高分辨率平面布尔截面分层积分，回转体积由截面面积和形心计算。对比原生回读体积允许 0.05% 或 0.01 mm³ 中较大者。`GetPartBox` 包络比较允许每轴 0.05% 或 0.03 mm 中较大者。脚本核对独立圆切口的直径与孔轴，阈值均为 0.02 mm。以上只用于发现建模偏差，不代表对原件的测量精度。
- 保存重开后的等厚贯穿件会在内存中增厚 10% 复测体积、孔轴，再恢复，不写回试改值。台阶件、盲切及回转件跳过这项试验。完整等径的回转通孔可以通过圆柱面回读，沉孔、相交或边缘缺口、长圆槽以及复杂内孔需要另核对剖面或几何。`review_required`、`skipped`、`not_applicable` 要分清。
- 自动约束使草图变形时先修复轮廓。仅为定位问题或明确接受欠定义参考件时加 `--no-define`，查看 `sketches` 再决定如何加真实定位和尺寸关系。不要用 Fix 掩盖问题。失败后保留诊断，在新路径恢复。COM 不可用时先给通过校验的参数和投影，按需走本机可用的其他 CAD 接口。
