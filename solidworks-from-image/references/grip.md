# 从四点轨迹迁移抓握动作

`grip-drive` 从逐帧像素坐标生成参考装配的驱动角。手持视频的视角和遮挡会影响投影角，仅用于复现张合节奏。若要测杆长或检验指尖位置，请先确认能否使用[固定侧视八点法](linkage.md)。要还原本例实拍中的整只机械手，另见 [OpenHand 整机示例](../examples/openhand/README.md)。

## 准备轨迹

在原始画幅中跟踪同侧手指的近节根部 A、近节末端 C，以及推杆上从后到前的两处基准 P、Q。逐帧检查转动、遮挡和指节重叠的位置，核实点位始终对应同一构件。像素原点在左上，向右为正 X，向下为正 Y。

`tracking.json` 需有画幅 `width`、`height`、等帧率 `fps`、总帧数 `frame_count`，以及按时间排列的 `tracks` 数组，每帧一个对象。至少 5 帧，AC、PQ 各至少 4 像素。下面是示例中的一帧。

```json
{"A":[271.5,324.5],"C":[335.5,304.5],"P":[205,362],"Q":[256.5,311]}
```

## 用新视频跟踪四个点

已有完整的 `tracking.json` 时可直接去下一步。只有视频时，下载并在浏览器中打开[四点标注页](grip-anchors.html)。载入原始等帧率视频，按实际帧率填写数值。避免在剪辑软件中再次裁切、旋转或变速。先标首末两帧，再标快速转向、指骨交叠等容易误追踪的位置，导出 `anchors.json`。

关键帧文件包含 `width`、`height`、`fps`、`frame_count` 和 `anchors` 数组。每条记录在上述四点对象上增加 `frame` 字段，帧号从 0 开始。若附有 `video_sha256`，须匹配源文件。光流跟踪需要 OpenCV。

以下命令在 PowerShell 7 的同一工作目录执行。示例使用随包的 [OpenHand 实拍](../examples/openhand/OpenHand_Grab6s.mp4)和[四点标注](../examples/openhand/anchors.json)。替换视频时一并更换标注，保留原始画幅。依赖见[运行说明](run.md)。

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$skill = Join-Path $homeDir 'skills\solidworks-from-image'
$sw = Join-Path $skill 'scripts\sw-image.ps1'
$clip = Join-Path $skill 'examples\openhand'
& $sw grip-track "$clip\OpenHand_Grab6s.mp4" --anchors "$clip\anchors.json" --out '.\track01'
if ($LASTEXITCODE -ne 0) { throw '按提示核对素材、帧号或补充标注' }
```

检查 `track01/tracking.json`。双向光流偏差反映了正向和反向跟踪的一致程度，不能作为实物测量误差。若提示跟丢，在标注页导入刚才的标注，检查指定帧，补点后导出并重跑。遇到完全遮挡应改用可辨认的片段。

OpenHand 抓球示例从 48 帧手工标注补全到 180 帧，原片为 464 × 848、30 fps。标注中记录了视频文件的 SHA-256，重编码或裁切后的片段无法通过配对检查。

## 生成驱动曲线

两组参数都按张开、闭合的顺序给出，单位为度。`--observed` 是画面中 AC 相对 PQ 的投影角端点，顺时针为正。`--target` 是参考装配实测可用的驱动角端点。以下数值只适用于这段示例和对应参考装配。

```powershell
& $sw grip-drive '.\track01\tracking.json' --observed 0 60 --target 58 117 --out '.\grip01'
if ($LASTEXITCODE -ne 0) { throw '核对点位和张合范围' }
```

脚本从坐标重算角度，消除 ±180° 跳变，用 `[1, 4, 6, 4, 1] / 16` 做五帧平滑，两端重复边界值。把平滑角换算成 0 到 1 的闭合比例，超出范围时限幅，再线性映射到驱动角。若相邻帧角度突变达到 60°，检查是否跟错点。

## 核对结果

- `drive.csv` 逐帧列出时间、原始角、平滑角、闭合比例、驱动角和限幅标识。对照原视频复核抓住、持球和松开时刻。
- `mapping.json` 记录帧率、端点与从 0 开始的限幅帧索引。此例有 18 帧限幅，分别为 15–19 和 167–179。限幅过多时复核标注和端点。
- `drive.json` 只含逐帧驱动角数组。此命令离线运行。交付实际装配运动前，还需单独驱动参考装配并核验关节行程。

## 复核六杆示例

以下两段专用于随包的六杆参考手指。先在同一工作目录运行[仿真侧视示例](linkage.md)的 `linkage` 命令，得到 `run01/pose.json`。参考几何来自仿真，实拍只提供开合节奏。示例脚本核对仿真视频哈希、帧索引 25、轴距 20 mm，并按 30 fps 解读 180 个介于 58° 和 117° 的指令。其他机构须另行验证拓扑、行程与时间基准。

[离线闭环脚本](../examples/sixbar/verify_grip.py)只需 Python 标准库。它按原姿态的闭环分支求出各铰点和指尖坐标。

```powershell
$six = Join-Path $skill 'examples\sixbar'
$py = $env:SW_IMAGE_PYTHON
if (-not $py) { $py = Join-Path $env:LOCALAPPDATA 'Codex\solidworks\automation-venv\Scripts\python.exe' }
& $py -B -X utf8 "$six\verify_grip.py" '.\grip01\drive.json' '.\run01\pose.json' --out '.\verify01'
if ($LASTEXITCODE -ne 0) { throw '检查参考姿态、驱动范围和闭环分支' }
```

检查 `kinematic_check.json` 和 `kinematic_check.csv`。示例实际驱动角约为 58° 到 115.56°。`max_segment_error_mm` 只检验杆长不变性，不能作为实拍测量精度。未提供原生回读时 `native_same_angle_frames` 为 0。

## 原生回放与逐帧比对

需要真实 SOLIDWORKS 回放时，先按[六杆建模步骤](linkage.md)运行 `linkage-cad` 生成 `assembly01`。保留同目录下的 `cad_check.json`、装配体和 7 个零件。[回放脚本](../examples/sixbar/replay_grip.py)的 `--check-only` 可离线核对驱动数据、建模报告、驱动尺寸名称和 8 个原生文件的 SHA-256，不启动软件或截图。

```powershell
$asm = '.\assembly01\SixBar_Finger.SLDASM'
& $py -B -X utf8 "$six\replay_grip.py" '.\grip01\drive.json' --assembly $asm --check-only
if ($LASTEXITCODE -ne 0) { throw '输入或装配文件核对未通过' }
```

回放要求交互式 Windows 桌面、SOLIDWORKS 2025、[原生后端](run.md)、pywin32、comtypes 和 Pillow。启动前须无其他 SOLIDWORKS 进程，保留用户已打开的文档。脚本检查可用物理内存和提交余量，启动时均需超过 4.5 GiB。它在独立会话中以只读模式打开参考装配，在内存中改变 `D1@Input_A`，由配合解算其余构件。

**截图范围**包括该 SOLIDWORKS 主窗口的模型、特征树、标题栏及界面文字，可能包含本机路径或账号信息。脚本不采集整个桌面。录制期间保持窗口可见、尺寸固定，分享前检查并按需裁切。只需要数据时可停在离线闭环步骤。

```powershell
& $py -B -X utf8 "$six\replay_grip.py" '.\grip01\drive.json' --assembly $asm --out '.\sw01'
if ($LASTEXITCODE -ne 0) { throw '原生回放未完成，保留输出用于排错' }
& $py -B -X utf8 "$six\verify_grip.py" '.\grip01\drive.json' '.\assembly01\cad_check.json' --native '.\sw01\motion.json' --out '.\verify02'
if ($LASTEXITCODE -ne 0) { throw '原生回读与离线解算不一致' }
```

`sw01` 中的 `move000.png` 到 `move179.png` 是逐姿态截图，`rect.json` 记录窗口尺寸和模型视区。`motion.json` 和 `motion.csv` 记录原生回读，时间列是源视频时间。比对脚本先核对装配及驱动文件哈希，再逐帧核对时刻、指令和点位，任一关节或指尖偏差大于 0.002 mm 即失败。检查 `verify02/kinematic_check.json` 的比对帧数应为 180。原生回放仅验证该参考装配的运动一致性。
