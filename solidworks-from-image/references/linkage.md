# 固定侧视视频反推六连杆仿生手指

## 先确认是否适用

只支持一套指定拓扑的平面机构。六个构件包含固定机架。A 到 G 是七个转动铰，T 是末节上的固定观测点。不能用整手的投影自动恢复五根手指的空间结构。按实际连接关系给点命名，不能按坐标左右排序。

| 构件 | 标记 | 作用 |
|---|---|---|
| 机架 | A、B | 两轴固定，已知 AB 中心距 |
| 近节 | A、C、F | 绕 A 转，AC 的方向是唯一驱动输入 |
| 中节 | C、D、E | C 连近节，E 连末节 |
| 拉杆一 | B、D | 机架连中节 |
| 拉杆二 | F、G | 近节连末节 |
| 末节 | E、G、T | T 是指尖观测点，不另设铰链 |

- 摄像机固定，光轴垂直运动平面。使用等帧率、无剪辑的清晰视频。镜头远一点再取景，避免广角。不同轴头的标记应尽量处于同一深度。固定轴距的图像投影至少 20 像素，建议大于 80 像素。
- 给 7 个轴心和指尖各贴一个高饱和洋红色圆点，避免背景同色。追踪器使用 OpenCV 的 HSV 区间 H 137–174、S ≥105、V ≥95。圆点直径至少 6 像素，建议 16–26 像素，各帧彼此分离、没有遮挡。不得用插值点伪装成观测。
- 先提取首帧核对拓扑和标签。能明确判断时直接创建坐标文件。也可用浏览器打开 [首帧标注页](linkage-seeds.html)，选择本地视频，依次点 A B C D E F G T，导出 first.json。若标签有歧义，只问哪个铰连接哪个构件。点坐标使用原始视频像素，左上为原点，向右和向下为正。
- 需要实测的 AB 中心距。无标尺时可以像素标注和分析连杆关系，但不要虚构实物尺寸。缺标记、机位在移动或拓扑不符时，说明阻碍，给出补拍要求。仅能判断外形时按参考建模处理，不能声称做了定量运动验证。

## 本机执行

需要 Python 3.11+，沿用 [本机运行环境](run.md)。视频解码要求 OpenCV 能读取所选文件。HTML 复核页内嵌上限 96 MiB 的 MP4 或 WebM，推荐 H.264 MP4。较大视频可移除 `--html`，保留 JSON、CSV 和预览。每次输出至新目录。

随包提供[固定侧视仿真视频](../examples/sixbar/sixbar_side.mp4)和[首帧种子](../examples/sixbar/first.json)。视频为 1920 × 1080、30 fps、180 帧，虚拟机架 AB 为 20 mm。`first.json` 只给出首帧近似坐标。

```json
{"A":[627,386],"B":[645,260],"C":[960,238],"D":[990,336],"E":[1222,153],"F":[961,142],"G":[1214,249],"T":[1434,100]}
```

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$skill = Join-Path $homeDir 'skills\solidworks-from-image'
$sw = Join-Path $skill 'scripts\sw-image.ps1'
$six = Join-Path $skill 'examples\sixbar'
& $sw linkage "$six\sixbar_side.mp4" --seeds "$six\first.json" --base-mm 20 --holdout 60 --pose-frame 25 --simulation --html --out '.\run01'
if ($LASTEXITCODE -ne 0) { throw '追踪失败，请先检查出错帧' }
```

用前 120 帧拟合，后 60 帧做留出验证。示例的指尖均方根偏差约 0.19 像素，解码器不同可能略有变化。`run01/pose.json` 记录第 25 帧（从 0 计）的拟合姿态，可直接用于[实拍抓握驱动的离线闭环核对](grip.md#复核六杆示例)。

实拍请去掉 `--simulation`。按视频时长、帧率重新确定 `--holdout` 的帧数，尾段至少 3 帧，前段至少 10 帧且主动角跨度至少 5°。`--pose-frame` 为从 0 开始的帧索引，默认 0，建议选两处闭环都远离共线的中间姿态。

1. 检查 preview.png、tracks.csv、linkage.json，在 review.html 逐帧看关节身份、轨迹和误差峰值。前段按刚体不变距离拟合，两个圆交点的分支在前段确定。尾段只取观测 AC 方向驱动，其他观测点用于对照。不预测未知驱动输入。
2. 核对 lengths_mm、输入角跨度、留出段指尖和可动铰点的均方根及最大偏差。换算毫米只表示图像平面误差。错误比例、相机畸变、深度差可能让模型尺寸整体偏差，低像素误差不能证明加工精度。
3. 仅需离线分析时到此为止。要生成原生装配，先按[本机运行环境](run.md)检查 Windows、SOLIDWORKS、零件和装配体模板及 solidworks-automation。当前脚本要求空的 SOLIDWORKS 会话，保留用户已打开的文档。

```powershell
& $sw linkage-cad '.\run01\pose.json' --motion '.\run01\linkage.json' --version 2025 --out '.\assembly01'
if ($LASTEXITCODE -ne 0) { throw '原生装配未通过检查' }
```

不需要逐帧核对可省略 `--motion`。检查 cad_check.json 的几何、草图、配合状态、输入角变化及恢复，查看 front.png 和 oblique.png，单独记录目检结果。核对 cad_motion.json 的帧数和误差。只调整 D1@Input_A，其余杆件由原生配合求解。不要把本例的可用角度范围套到其它机构上。

交付完整装配目录，SLDASM、全部 SLDPRT 与 STEP 同时保留。STEP 只传递几何。视频拟合的是铰点位置与杆长，板厚、宽度、减重孔、销轴直径和层叠方式是演示设计。制作前应另行验证间隙、强度、限位和实际工艺。

本例生成的 `assembly01/SixBar_Finger.SLDASM` 及 `cad_check.json` 可供[实拍节奏回放](grip.md#原生回放与逐帧比对)使用。该流程会把另一段实拍的节奏映射到这个仿真参考机构，区别于此处 `--motion` 用原仿真轨迹验证配合。
