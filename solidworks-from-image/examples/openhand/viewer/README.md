# OpenHand 交互回放与 GLB 导出

需要 Node.js 18+ 和 npm 或 pnpm。以下命令从技能根目录运行。第一条安装依赖，使用 pnpm 时改为 `pnpm --dir examples/openhand/viewer install`。第二条用 [OpenHand 示例](../README.md) 已生成的 `case01` 构建 HTML。也可以在安装依赖后执行 `python -B -X utf8 scripts/sw_image.py openhand --html --out case02`，在新目录完成拟合与页面构建。

```powershell
npm install --prefix ./examples/openhand/viewer
node ./examples/openhand/viewer/build.cjs ./case01
```

默认写入 `case01/OpenHand.html`。可在命令末尾指定新 HTML 文件路径，已有文件不会被覆盖。构建读取同一次运行的 `assembly.json`、`record.json`、`poses.json` 和 `points.json`，核对随包源片 SHA-256，内嵌视频、模型、Three.js 和相关许可。双击 HTML 即可离线查看，浏览器需支持 WebGL 2 和 H.264。

- 默认固定掌托，可旋转、缩放、分解和逐帧回放。页面第 1 帧对应数据索引 0。
- 点击“跟随手腕”，用下方“实拍—模型”滑条核对两颗螺钉。A、C 圈出原片跟踪点。若缺少 `points.json`，页面改为标出模型投影点并提示。两点参与拟合，重合程度不代表独立测量精度。远侧手指按同步估计，黑球轨迹仅用于画面对照。
- “导出 GLB”保存当前帧的静态整机，单位米。自动恢复装配位置，保留 139 个实例，不包含黑球、简化电线、相机运动或配合。尺寸采用复现时指定的轴距，默认 70 mm 为暂定值。
