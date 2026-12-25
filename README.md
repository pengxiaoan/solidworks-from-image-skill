# SOLIDWORKS 单图与多角度照片建模

给 Codex 一张图或同一零件的多张照片，用 `$solidworks-from-image` 重建零件。技能会记录尺寸来源、估算项和待确认的结构，并输出视图供核对。支持手绘草图、工程图和三视图截图。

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

安装后重启 Codex。压缩包只包含本技能，运行环境按用途配置。

| 用途 | 环境 |
| --- | --- |
| 离线识别、参数检查和自测 | Python 3.11+、Pillow、NumPy、Shapely 2 和 OpenCV 4 或 5 |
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
$root = Join-Path $env:USERPROFILE '.codex\skills\solidworks-from-image'
$swImage = Join-Path $root 'scripts\sw-image.ps1'
& $swImage selftest
& $swImage check "$root\references\flange.json" --out ".\flange-check"
& $swImage doctor
```

检查示例的预期包围盒为 100 × 100 × 20 mm。重新运行时请选用新的输出目录。

## 参考

[技能入口](solidworks-from-image/SKILL.md) · [识图方法](solidworks-from-image/references/interpret.md) · [参数与特征](solidworks-from-image/references/plan.md) · [扩展建模](solidworks-from-image/references/advanced.md) · [示例参数](solidworks-from-image/references/flange.json)

