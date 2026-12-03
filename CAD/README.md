# CAD 绘图工具

这里放跟 CAD 出图有关的代码。

## 方案（已定）

- **Python + ezdxf** 写绘图逻辑。
- **不依赖本机安装的 AutoCAD**，不启动 AutoCAD，不走 COM 自动化。
- 产出 **DXF** 文件，AutoCAD 打开后可以另存为 DWG。

依赖 `ezdxf`，已写进根目录 `environment.yml`。

## 图纸分几部分

`CAD/draw_diagram.py` 里每个接口画一部分：

| 接口 | 画什么 |
|---|---|
| `draw_perspective` | 透视图 |
| `draw_frame` | 图框 |
| `draw_note` | 说明 |
| `draw_posts` | 立柱 |

接口签名一样：

```python
def draw_xxx(doc, data, source, origin=(0.0, 0.0)):
    ...
```

- `doc` 要画的图纸
- `data` 绘图输入，整个字典传进来
- `source` 源图 DXF 路径
- `origin` 这一部分摆在图纸的哪个位置

后面加新的部分，照这个签名再写一个接口就行。

## 绘图输入

`CAD/data/draw_input.json` 是各个接口的公共输入。
图上要写什么、立柱摆在哪，全在里面。

```json
{
  "drawing_frame": { "project_number": "…", "…": "…" },
  "drawing_note": { "parameter": {…}, "contral_system": {…} },
  "post": [["dn", 656, 1500], …]
}
```

`post` 每一项是 `[类型, y 坐标, 高度]`，类型 `dn` 是驱动立柱、
`n` 是普通立柱、`t` 是特殊立柱。

读它用 `CAD/draw_input.py`：

```python
from CAD import draw_input

data = draw_input.load()            # 默认读 CAD/data/draw_input.json
data = draw_input.load(路径)         # 读别的
draw_input.frame(data)               # 取图框那段
draw_input.note(data)                # 取说明那段
draw_input.posts(data)               # 取立柱表
```

## 预览怎么看

出完图渲一张 SVG，包一层 HTML，用浏览器打开。矢量，能放大，秒开，比开 AutoCAD 快得多。

图幅按 A3 出，内容缩放填满，浏览器里铺满窗口。预览页有两个按钮：
「适应窗口」和「100%」（按真实尺寸看）。

```text
python -m CAD.draw_diagram                 # 存 DXF + 渲 SVG/HTML，浏览器打开
python -m CAD.draw_diagram 源.dwg acad      # 改成 AutoCAD 只读打开
python -m CAD.draw_diagram 源.dwg svg 输入.json  # 换一份输入
```

不给源图时用图块库里现成的图块。SVG 直接用内存里的图纸渲染，
不走「存 DXF 再读回来」。

## 图块从哪来

`ezdxf` 读不了 DWG，所以源图要先转成 DXF：

1. 源 DWG 用 AutoCAD 的核心控制台 `accoreconsole`（不开图形界面）转成 DXF，
   存在 `CAD/assets/`。只转一次。
2. 要用的图块从这张 DXF 里抽出来，存在 `CAD/assets/blocks/`，
   一个图块一个 DXF。

**源图是可选的。** 没给源图就用图块库里现成的图块；给了源图，源图变了
会自动重抽对应的图块，不用手动清缓存。

抽块只用 `Importer` 搬图层、线型、文字样式和图块定义本身。源图里的代理图形
（`ACDB_BLOCKREPRESENTATION_DATA` 那些）搬不过去，抽出来的块跟源图里的块
不完全一样——**第一次抽完要在 AutoCAD 里打开看一眼**，确认显示正常。

## 文件

- `dwg.py`：DWG → DXF 的转换和缓存。
- `blocks.py`：图块库。抽图块、判断缓存是否过期。
- `draw_input.py`：读绘图输入。
- `drawing.py`：新建 DXF 图纸、复制图块、插到模型空间。
- `local.py`：读 `machine.local.json` 里的本机 AutoCAD 路径。
- `preview.py`：渲 SVG 预览，或用 AutoCAD 只读打开。
- `draw_diagram.py`：生成完整图纸。

## 图纸命名

输出在 `CAD/output/`，名字按 `test01`、`test02` 往后排，不重名。
一个编号三个文件：`test01.dxf`、`test01.svg`、`test01.html`（预览页）。

## 往下做

1. 实现 `draw_frame`、`draw_note`、`draw_posts` 三个接口。
2. 接上设计助手的流程，让线模能直接出图。

旧的 `subsystems/cad/` 走 COM 控制 AutoCAD 直接出 DWG，已废弃。
