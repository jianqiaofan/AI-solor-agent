"""CAD 绘图工具。

方案：Python + ezdxf，不依赖 AutoCAD 运行时，出 DXF。

- `dwg.py`：把源 DWG 转成 DXF（只在准备图块资源时用一次，走 AutoCAD 的
  核心控制台 accoreconsole，不开图形界面）。
- `blocks.py`：图块库。从源图抽图块存进 `CAD/assets/blocks/`，
  源图变了自动重抽。
- `draw_input.py`：绘图输入。读 `CAD/data/draw_input.json`，
  这是各个画图接口的公共输入。
- `drawing.py`：新建 DXF 图纸、复制图块、插到模型空间。
- `local.py`：读 `machine.local.json` 里的本机 AutoCAD 路径。
- `preview.py`：渲 SVG 预览（浏览器打开，快），或用 AutoCAD 只读打开（慢）。
- `draw_diagram.py`：生成完整图纸。四个接口各画一部分：
  透视图（perspective）、图框（draw_frame）、说明（note）、立柱（posts）。
"""
