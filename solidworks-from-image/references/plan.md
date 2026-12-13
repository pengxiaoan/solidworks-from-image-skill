# 参数定义与复建

`plan.json` 用 UTF-8。长度统一为 mm，角度为度。示例 [flange.json](flange.json) 展示六孔法兰的基体、轴台、中心通孔和圆周孔组。以下板件数据仅演示写法。

```json
{
  "version": 1, "name": "Mount", "units": "mm", "mode": "reference",
  "source": {"image": "附件正面照", "view": "front"},
  "params": {
    "W": {"value": 120, "source": "given"},
    "H": {"value": 72, "source": "estimated", "note": "与已知宽度同平面"},
    "T": {"value": 8, "source": "assumed"},
    "D": {"value": 10, "source": "estimated"}
  },
  "assumptions": ["按等厚平板，长圆槽、四孔按贯穿处理", "板厚暂取 8 mm，其余未标尺寸按图估算"],
  "unknowns": ["背面沉孔情况"],
  "features": [
    {"name":"底板","op":"base","depth":"=T","profiles":[
      {"type":"rect","w":"=W","h":"=H","r":8}]},
    {"name":"四角孔","op":"cut","depth":"through","profiles":[
      {"type":"circle","d":"=D","pattern":{"kind":"grid","nx":2,"ny":2,"dx":"=W-30","dy":"=H-28"}}]},
    {"name":"调节槽","op":"cut","depth":"through","profiles":[
      {"type":"slot","length":48,"width":12}]}
  ],
  "checks": {"size":["=W","=H","=T"]}
}
```

## 来源与公式

- `name` 同时作为文件名。文件和特征名仅用汉字、字母、数字、下划线或连字符，特征名不重复。`source.image` 写实际文件名或对话附件描述，可补充视图、读数区域和证据。自动识别还保留源文件 SHA-256、校正信息与 `pixel_fit`。
- 参数按声明顺序求值，`source` 选 `given` 用户给出、`drawing` 图上明确标出、`derived` 已知值推导、`estimated` 视觉或像素估算、`assumed` 暂定。影响接口的尺寸独立命名，`note` 解释依据。`assumptions`、`unknowns` 用字符串数组。
- 数值可以是 JSON 数字或以 `=` 开头的四则运算，只允许先前参数名、数字、正负号和括号。不要填单位、函数或可执行代码。`trace` 中改 `Ref` 等比例调整平面尺寸，改 `T` 只改厚度。回转轴孔 `Bore` 独立于侧影比例。用户补充尺寸后，更新来源、依赖和相应说明。
- `mode` 选 `reference` 或 `dimensioned`。后者限图上或用户已完整确定、无需推测的几何，至少记录关键参数，不接受像素拟合、假设或未知项。脚本不能核实文字依据。任何模式都不自动代表加工批准。
- 可选 `checks.size` 为最终模型 XYZ 总尺寸，`checks.volume` 为 mm³。优先从独立已知量提供，避免和推测值互相印证。

## 拉伸类零件

草图在前视基准面，X 向右、Y 向上，正面观察者在 +Z。`profiles` 每组为互不接触的封闭轮廓。孔包孔、沉台等嵌套轮廓应拆成先后特征。

| op | 深度和起点 |
|---|---|
| `base` | 第一项，单一外轮廓。`depth` 为正数，默认 Z 从 −depth 到 0 |
| `boss` | 与前一步合并。默认 Z 从 0 到 depth。`base`、`boss` 均可用 `z` 指定下表面的绝对 Z，向 +Z 增加 depth |
| `cut` | `depth:"through"` 表示双向贯穿。数值深度从 Z=0 开始，默认向 −Z，用 `side:"+"` 改为向 +Z。盲切从其他表面开始时需另选草图面 |

所有轮廓支持 `x`、`y` 和 `angle`，默认均为零。先逆时针旋转局部图形再平移。圆、矩形、槽按中心定位。多边形点相对局部原点。

| type | 字段 |
|---|---|
| `circle` | `d` 为直径 |
| `rect` | `w`、`h`，可选统一圆角半径 `r`，小于短边一半 |
| `slot` | `length` 为含两端圆弧的总长，`width` 为槽宽。默认长轴水平，竖槽用 `angle:90` |
| `poly` | `points` 为顺序顶点数组，例如 `[[0,0],[22,0],[16,12],[0,12]]`，不重复首点 |

阵列填写在单个轮廓的 `pattern` 中。`grid` 以该轮廓的 (x,y) 为阵列中心，`nx,ny` 是各方向数量，`dx,dy` 是中心间距。`polar` 用 `count,radius` 和可选 `start` 起始角，零度从 +X 开始，逆时针均布，`rotate:true` 使各实例一起旋转。阵列在同一草图中展开，若需要 SW 原生可改数量的阵列特征，走扩展建模。一个特征最多 128 个轮廓。切除可以开放到边缘，超出基体的圆不会按独立完整孔验收。

## 回转件

`features` 只放一个 `revolve`，围绕水平 X 轴旋转 360°。`section` 依次填写单一闭合半截面的 [轴向坐标, 非负半径] 顶点，不重复起点。径向坐标用半径，非直径。轮廓下边贴轴得到实心，离轴代表内孔。以下截面包含台阶、锥面与 Ø10 通孔。

```json
[{"op":"revolve","name":"轴套","section":[[-50,5],[-50,15],[-30,15],[-30,24],[-20,24],[-20,18],[20,18],[32,12],[50,12],[50,5]]}]
```

回转模式的 `projection.png` 是轴向剖面示意。圆弧母线、后续侧孔、非轴对称切削应改用原生草图弧线及后续特征，避免用折线替代精确轮廓。
