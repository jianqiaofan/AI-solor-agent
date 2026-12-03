"""图纸预览。

出图之后先渲一张 SVG，用浏览器打开看效果，比开 AutoCAD 快得多。
SVG 是矢量的，能放大看细节，也能直接贴进网页。

预览页按 A3 图幅出，浏览器里铺满窗口。再想按真实尺寸看，切「100%」。

要真的用 AutoCAD 打开，另有 open_readonly。
"""

from __future__ import annotations

import subprocess
import webbrowser
from pathlib import Path
from typing import Any

from .local import autocad_executable

MARGIN_MM = 10.0
A3_LANDSCAPE = (420.0, 297.0)
A3_PORTRAIT = (297.0, 420.0)

_HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  html, body {{ margin: 0; height: 100%; background: #f5f6f8; }}
  body {{ display: flex; flex-direction: column; }}
  .bar {{ display: flex; gap: 8px; align-items: center; padding: 6px 10px;
          font: 13px/1.6 system-ui, "Microsoft YaHei", sans-serif;
          background: #fff; border-bottom: 1px solid #dcdfe6; }}
  .bar button {{ font: inherit; padding: 3px 12px; cursor: pointer;
                 border: 1px solid #c9cdd4; border-radius: 4px; background: #fff; }}
  .bar button:hover {{ background: #f0f2f5; }}
  .bar .name {{ margin-left: auto; color: #98a2b3; }}
  .stage {{ flex: 1; overflow: auto; display: flex;
            align-items: center; justify-content: center; padding: 12px; }}
  .stage > svg {{ max-width: 100%; max-height: 100%; height: 100%;
                  background: #fff; box-shadow: 0 2px 10px rgba(0,0,0,.12); }}
  .stage > svg.actual {{ max-width: none; max-height: none; height: auto; }}
</style>
</head>
<body>
<div class="bar">
  <button onclick="fit()">适应窗口</button>
  <button onclick="actual()">100%</button>
  <span class="name">{title}</span>
</div>
<div class="stage" id="stage">{svg}</div>
<script>
  var stage = document.getElementById("stage");
  function fit() {{
    stage.querySelector("svg").classList.remove("actual");
  }}
  function actual() {{
    stage.querySelector("svg").classList.add("actual");
  }}
</script>
</body>
</html>
"""


class PreviewError(RuntimeError):
    """预览没做出来。"""


def _page_size(doc: Any) -> tuple[float, float]:
    """按内容的长宽挑 A3 横版还是竖版。"""
    from ezdxf import bbox

    try:
        extents = bbox.extents(doc.modelspace())
    except Exception:
        return A3_LANDSCAPE
    size = extents.size
    if size.x <= 0 or size.y <= 0:
        return A3_LANDSCAPE
    return A3_LANDSCAPE if size.x >= size.y else A3_PORTRAIT


def to_svg(doc: Any, target: Path, margin_mm: float = MARGIN_MM) -> Path:
    """把一张 DXF 图纸渲成 SVG 文件。

    直接用内存里的图纸渲染，不用先把 DXF 存盘再读回来。
    图幅定成 A3，内容按比例缩放填满，不按真实尺寸出。
    """
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.layout import Margins, Page, Settings, Units
    from ezdxf.addons.drawing.svg import SVGBackend

    width, height = _page_size(doc)
    backend = SVGBackend()
    Frontend(RenderContext(doc), backend).draw_layout(doc.modelspace())
    settings = Settings(fit_page=True)
    page = Page(width, height, Units.mm, margins=Margins.all(margin_mm))
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(backend.get_string(page, settings=settings), encoding="utf-8")
    return target


def to_html(svg: Path, target: Path) -> Path:
    """SVG 包一层 HTML，在浏览器里铺满窗口。"""
    text = svg.read_text(encoding="utf-8")
    # 去掉 XML 声明，HTML 里用不了。
    if text.startswith("<?xml"):
        text = text[text.find("?>") + 2:].lstrip()
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_HTML.format(title=svg.name, svg=text), encoding="utf-8")
    return target


def preview_svg(doc: Any, target: Path, open_browser: bool = True) -> Path:
    """渲 SVG 并用浏览器打开。"""
    svg = to_svg(doc, target)
    page = to_html(svg, svg.with_suffix(".html"))
    if open_browser:
        webbrowser.open(page.resolve().as_uri())
    return page


def open_readonly(drawing: Path) -> None:
    """用本机 AutoCAD 只读打开图纸。慢，但看到的跟 AutoCAD 里一样。"""
    path = Path(drawing)
    if not path.is_file():
        raise PreviewError(f"图纸不存在：{path}")
    program = autocad_executable()
    if program is None:
        raise PreviewError(
            "没有找到本机的 AutoCAD。"
            "请在 machine.local.json 里写好 acad.exe 的安装路径。"
        )
    subprocess.Popen(
        [str(program), str(path.resolve()), "/readonly"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
