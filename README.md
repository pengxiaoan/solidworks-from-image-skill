# SOLIDWORKS 图片与视频建模 Skill

用 `$solidworks-from-image` 从照片、工程图或三视图重建零件，从七缸正视动图或侧视标记视频拟合连杆，或跟踪手持实拍里的抓握动作。

**[下载技能安装包](https://github.com/pengxiaoan/solidworks-from-image-skill/raw/refs/heads/main/dist/solidworks-from-image.zip)** · [安装](#安装) · [动图反推七缸机构](#用半圈动图反推七缸星形机构) · [多角度照片重建](#多角度照片重建) · [六杆视频反推](solidworks-from-image/references/linkage.md) · [实拍运动迁移](solidworks-from-image/references/grip.md)

## 用半圈动图反推七缸星形机构

安装后可以直接试运行[随包动图](solidworks-from-image/examples/radial/seven.gif)。这是固定正视的一主六副机构示意图，完整一圈，14 个销心可辨认。

```text
用 $solidworks-from-image 分析随包七缸动图，暂定曲柄半径 40 mm。
用前半圈反推主杆和副杆的孔距，后半圈核对七个活塞销。
对比等长直连和一主六副，导出 DXF、逐帧偏差表和交互复核页。
```

`radial` 每次从原图重新识别。示例的主、副杆孔距约为 100 和 84 mm，分销圆半径约为 16 mm。后半圈 60 帧的 420 个活塞销位置，平均偏差约 0.26 个原图像素。数值仅反映二维轨迹，毫米尺度依赖输入的曲柄半径。命令输出的 DXF 是建模参考，原生零件和装配另建。[运行命令与输入范围](solidworks-from-image/references/radial.md) · [原作者与许可](solidworks-from-image/examples/radial/CREDITS.md)

## 复现六秒抓球视频中的机械手

安装包内含 [OpenHand 原画幅实拍](solidworks-from-image/examples/openhand/OpenHand_Grab6s.mp4)和配套标注。安装后把下面的提示词发给 Codex。

```text
用 $solidworks-from-image 复现随包 OpenHand 抓球视频中的双推杆机械手。
近节轴距暂定 70 mm，重算抓握和松开的动作，把模型叠回实拍核对两颗螺钉。
生成交互回放和带颜色的 STEP。原生环境可用时，生成 SOLIDWORKS 零件和两套装配。
```

`openhand` 重算 180 帧姿态，生成 **35 种零件、139 个实例** 的抓握及张开参数。可选彩色 STEP 回读、逐帧干涉筛查、三维交互回放和 GLB 导出。两套原生装配固定定位。若需要可由配合驱动的模型，见下方六杆示例。

本例使用该片的人工标注与描摹轮廓。换视频后需重新定位和建模，远侧与遮挡部分仍需实测确认。[运行命令和输出说明](solidworks-from-image/examples/openhand/README.md) · [原片来源及许可](solidworks-from-image/examples/openhand/OpenHand-LICENSE.txt)

## 从视频反推六连杆仿生手指

固定机位侧拍平面机构。在七个转轴和指尖贴洋红色圆点，用[本地首帧标注页](solidworks-from-image/references/linkage-seeds.html)按顺序点选并导出 `first.json`，再提供两固定轴的中心距。标注页需下载后在本机浏览器打开。

```text
用 $solidworks-from-image 读取随包的六杆仿真侧视视频和 first.json。固定轴距 20 mm。
用前 4 秒拟合六杆，剩余 2 秒只给近节角度，核对指尖轨迹。
输出交互复核页、原生带配合装配和 STEP，再让 SOLIDWORKS 逐帧验算。
```

`linkage` 离线导出轴距、轨迹、误差、建模姿态和可选交互页。`linkage-cad` 生成原生零件、装配与 STEP，可选逐帧驱动。当前支持[指定的平面六杆拓扑](solidworks-from-image/references/linkage.md)，不自动推断任意机构、三维深度或被遮挡的关节。仿真输入须加 `--simulation`。视频里的尺度误差、镜头畸变和标记偏心都可能影响实拍结果。

## 用实拍抓球动作驱动已有模型

手持拍摄时，在[四点标注页](solidworks-from-image/references/grip-anchors.html)打开等帧率视频，标出同一根手指的两个轴心和推杆上的两个基准点。导出关键帧，用 `grip-track` 做双向光流跟踪。把逐帧坐标交给 [grip-drive](solidworks-from-image/references/grip.md)，它会平滑相对投影角，按参考装配的张合范围输出逐帧驱动曲线。这个流程只迁移抓握节奏，无法确定原机械手的杆长或三维关节角。

```text
用 $solidworks-from-image 读取抓球原片及 anchors.json，跟踪四个点，核对 tracking.json。
画面张开时按 0°、闭合时按 60°，
映射到参考装配的 58° 至 117°。导出角度表并标出被限幅的帧。
```

## 多角度照片重建

拍摄时让零件轮廓与背景分明，拍全外缘，尽量正对各个面。随图说明一个实测尺寸，有侧面或顶面时可以估算厚度。

```text
用 $solidworks-from-image 根据这四张正面、右侧、顶面和背面照片建模。
实测总宽 120 mm，请推算厚度，核对背面的孔位，输出可编辑 SLDPRT、STEP 和预览。
```

| 照片类型 | 自动处理 | 产物 |
|---|---|---|
| 正面加 1–5 个其他标准视图 | 跨视图标定、矩形台阶和同轴圆台分层、背面孔槽镜像核对 | `multiview` 生成参数方案，交给 `build` 生成原生零件 |
| 3–24 张已知方位角的水平环拍 | 多方向轮廓求交、各视图重投影复核 | `hull` 生成毫米制参考 STL，不含原生特征 |
| 视向未知、存在遮挡或透视明显 | Codex 联合读图，依据可确认的结构分特征建模 | 记录估算值和缺项，必要时补拍 |

[拍摄方向、可运行示例与精度边界](solidworks-from-image/references/multiview.md)。两条新命令均可离线运行，无需启动 SOLIDWORKS。

## 安装

将 [技能安装包](dist/solidworks-from-image.zip) 解压到 `%USERPROFILE%\.codex\skills\`，使入口位于 `solidworks-from-image\SKILL.md`。若已设置 `CODEX_HOME`，请使用该目录下的 `skills` 文件夹。也可以直接把下面这句话发给 Codex。

```text
请安装 https://github.com/pengxiaoan/solidworks-from-image-skill/tree/main/solidworks-from-image 里的 Skill。
```

安装后重启 Codex。压缩包内含技能、七缸原理动图和两段六秒示例。按用途配置运行环境。

| 用途 | 环境 |
| --- | --- |
| 离线识别、参数检查和自测 | Python 3.11+、Pillow、NumPy、Shapely 2 和 OpenCV 4 或 5 |
| 七缸机构动图 | 离线基础环境。DXF 和交互页另需 ezdxf 1.1+，只导出数据可用 `--data-only` |
| OpenHand 整机示例 | 离线基础环境加 SciPy。彩色 STEP 与离散干涉另需 cadquery-ocp-novtk。生成[交互回放](solidworks-from-image/examples/openhand/viewer/README.md)另需 Node.js |
| 原生建模和导出 | 上述环境、Windows、PowerShell 7、本机 SOLIDWORKS、可用的零件模板、pywin32、comtypes 及 [solidworks-automation](https://github.com/wzyn20051216/solidworks-automation-skill) 后端 |

将后端放在与本技能同级的 `solidworks-automation` 文件夹，或把 `SW_AUTOMATION_HOME` 设为后端根目录。脚本默认使用后端的 Python 环境，可用 `SW_IMAGE_PYTHON` 指定解释器。[环境准备和运行说明](solidworks-from-image/references/run.md) 给出了安装依赖的命令。

## 在 Codex 中使用

随图片发送一条请求。若有实测尺寸，优先提供一个能辨认的长度或直径。

```text
用 $solidworks-from-image 按这张图建模。底板宽 120 mm，厚 8 mm，
保留圆角和孔位，输出 SLDPRT、STEP 和四视图。把估算尺寸单独列出。
```

- 板件支持从轮廓提取外形和内孔，可校正平面透视并尝试识别均布孔。
- 轴套和阶梯轴支持从水平对称侧影生成回转轮廓，可指定轴向通孔。
- 复杂曲面和装配体由 Codex 按图分析并调用原生建模工具。内置 `build` 命令直接处理单实体拉伸和回转方案。
- 缺少标尺时会生成参考模型。背面、遮挡、孔深、牙形和公差需要结合实测数据确认。

## 验证安装

以下示例使用 PowerShell 7。前两步执行离线回归测试和示例法兰检查，最后一步检查本机原生建模环境。三步均无需启动 SOLIDWORKS。

```powershell
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$root = Join-Path $codexHome 'skills\solidworks-from-image'
$swImage = Join-Path $root 'scripts\sw-image.ps1'
& $swImage selftest
& $swImage check "$root\references\flange.json" --out ".\flange-check"
& $swImage doctor
```

检查示例的预期包围盒为 100 × 100 × 20 mm。重新运行时请选用新的输出目录。

## 参考

[技能入口](solidworks-from-image/SKILL.md) · [识图方法](solidworks-from-image/references/interpret.md) · [参数与特征](solidworks-from-image/references/plan.md) · [扩展建模](solidworks-from-image/references/advanced.md) · [示例参数](solidworks-from-image/references/flange.json)

