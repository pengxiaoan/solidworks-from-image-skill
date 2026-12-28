# 从抓球实拍复现 OpenHand 机械手

这个例子重现黑色掌托、两套电动推杆、两根夹指和紧固件。随包提供[原画幅六秒实拍](OpenHand_Grab6s.mp4)、[四点关键帧](anchors.json)、末端标注、人工描摹的外形与装配关系。可离线重跑轨迹拟合、生成两种姿态，并将模型叠回实拍检查。

## 在 Codex 中使用

```text
用 $solidworks-from-image 复现随包 OpenHand 抓球实拍的整机外形和抓握动作。
近节轴距先按 70 mm。生成抓握和张开姿态，检查指根和关节两颗螺钉的重投影。
生成三维交互页和带颜色的 STEP。若本机原生环境可用，再输出 SOLIDWORKS 零件和装配。
把实测、标称和按外形估算的部分分开列出。
```

## 离线重算

从技能根目录运行，或将脚本路径换成安装目录中的绝对路径。可用 `python -B -X utf8 scripts/sw_image.py` 替代 PowerShell 入口。基础依赖见[环境说明](../../references/run.md)。在同一 Python 环境中安装 SciPy。需要 `--step` 或 `--check-poses` 时再安装 `cadquery-ocp-novtk==7.9.3.1.1`，示例测试环境为 Python 3.12。建模脚本不自动安装依赖。

```powershell
$sw = (Resolve-Path '.\scripts\sw-image.ps1').Path
& $sw openhand --out '.\case01'
if ($LASTEXITCODE -ne 0) { throw '核对实拍、依赖和输出路径' }
```

未传入视频时使用随包源文件。也可以把同一文件的路径放在 `openhand` 后面。脚本核对 SHA-256，剪辑、转码或横屏 4K 版本都不能沿用原片的像素标注。其他视频见下文。

| 查看文件 | 核对内容 |
|---|---|
| `track/tracking.json`、`points.json` | 48 个关键帧的 A、C、P、Q 四点和 72 个关键帧的末端螺钉标注经跟踪或插值补至 180 帧。球心由轮廓与辅助标注估计 |
| `poses.json`、`errors.csv` | 逐帧相机姿态、指节角度和原画幅重投影偏差。A 为指根，C 为近节末端，T 为指端外侧螺钉。坐标单位见 `record.json` |
| `assembly.json`、`open.json` | 35 种零件、139 个实例的两套放置参数。抓握姿态取典型角度，张开姿态取从零开始的第 176 帧 |
| `record.json` | 原片摘要、帧数、标尺和坐标约定 |

按[交互回放说明](viewer/README.md)安装可选依赖后，加 `--html` 生成本地 `OpenHand.html`，也可从已有结果单独构建。切到“跟随手腕”并拖动实拍与模型滑条，观察抓住与松开时 A、C 的位置。可导出当前帧 GLB。轨迹点参与了拟合，叠加偏差只能说明对这些观测的符合程度。

## 标定、导出与原生建模

A 到 C 的轴距暂定 70 mm。若实测为 84 mm，按下例在新目录重算，整个模型放大 1.2 倍。照片上的投影像素保持不变，`scale` 的单位为像素/毫米，`ballLocal` 以毫米记录。替换轴距不能消除遮挡或透视引起的局部误差。

```powershell
& $sw openhand --link-mm 84 --step --check-poses --out '.\case02'
if ($LASTEXITCODE -ne 0) { throw '检查 STEP 或干涉报告' }
```

- `--step` 导出抓握姿态的彩色 `OpenHand.STEP`。检查 `readback.json`，确认实体有效性、名称、颜色、体积及每个实例的位置。
- `--check-poses` 生成 `interference.json`，逐帧记录超过 0.002 mm³ 的刚性实体交叠。检查 `interfering_frames` 和对应的零件名。离散姿态检查不覆盖帧间连续运动、球、电线、内部传动或受力状态。
- `--native` 需要 Windows、SOLIDWORKS 2025 及 [原生后端](../../references/run.md)。确认没有其他 SOLIDWORKS 实例时再运行。保留用户已打开的文档，勿强制结束进程。两次原生操作串行运行。

```powershell
& $sw doctor
if ($LASTEXITCODE -ne 0) { throw '请先配置原生建模环境' }
& $sw openhand --native --out '.\case03'
```

交付完整的 `SW` 目录。核对 `OpenHand_Reconstruction.SLDASM`、`OpenHand_Open.SLDASM`、全部 35 个 SLDPRT、`BOM.csv`、`native_check.json`、`open_check.json` 及视图。两个原生装配均固定定位，不含可拖动的运动配合。示例原生模型的部分轮廓草图仍需补约束。原生几何不含道具球、电线和电机内部。

## 换成自己的实拍

1. 先识别掌托、驱动件、近节、末节、销轴和固定件。按同一手指、同一朝向挑出张开、接触、闭合、释放和明显转腕的关键帧。区分随相机或手腕一起转动的部分。
2. 按[四点跟踪指南](../../references/grip.md)重新标注，沿推杆建立参考方向。要拟合整机，还需跟踪末端、机身与远侧可见点，并单独标出遮挡帧。只有运动迁移需求时可在生成驱动曲线后结束。
3. 有实际轴距时据此标定。只有外形要求时记录暂定尺寸。基于各视角可见轮廓重新画零件并确认装配层次。参考 `rig.py` 的截面、孔和放置方式，为新机构另建参数。勿移除示例的文件校验后直接套用标注。
4. 根据实际拓扑和镜头投影重新拟合。在不同姿态对照轮廓与关键轴心，保留偏差、假设和未确认几何。推杆行程、板厚、远侧动作、被遮住的尾部和内部结构需补拍或实测。若目标是从标定侧视视频确定杆长，改用[平面六杆流程](../../references/linkage.md)。

## 实拍来源

[AleksaHeler / OpenHand](https://github.com/AleksaHeler/OpenHand) 的[原视频](https://github.com/AleksaHeler/OpenHand/blob/main/images/poc2/OpenHand_POC_EMG_Response.mp4) 第 6.8 至 12.8 秒，464 × 848，30 帧/秒，静音剪辑。Copyright (c) 2022 AleksaHeler。转发时保留[随附 MIT 许可](OpenHand-LICENSE.txt)。
