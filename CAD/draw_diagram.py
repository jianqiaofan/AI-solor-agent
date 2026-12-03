"""生成完整的图纸。

图纸目前分四部分，每部分一个接口：

- `draw_perspective`：透视图（源图里的 perspective 图块）
- `draw_frame`：图框
- `draw_note`：说明
- `draw_posts`：立柱

四个接口共用一份输入 `CAD/data/draw_input.json`，
图上要写什么、立柱摆在哪都在里面。

源图是可选的。没有源图就用图块库里现成的图块；
给了源图，源图变了会自动重抽对应的图块。

后面开发深入还会加别的部分，接着往这里加接口就行。

跑法：

    python -m CAD.draw_diagram
    python CAD/draw_diagram.py 源.dwg
    python CAD/draw_diagram.py 源.dwg acad
    python CAD/draw_diagram.py 源.dwg svg 输入.json
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from CAD import draw_input  # noqa: E402
from CAD.blocks import ensure_block  # noqa: E402
from CAD.drawing import (  # noqa: E402
    OUTPUT,
    add_block,
    copy_block,
    new_document,
    next_name,
    source_dxf,
)
from CAD.preview import open_readonly, preview_svg  # noqa: E402

PERSPECTIVE = "perspective"
FRAME = "draw_frame"
NOTE = "note"
POSTS = "posts"

# 源图里的图块名，和我们图纸里的名字对应上。
SOURCE_BLOCKS = {
    PERSPECTIVE: "adads",
}


def draw_perspective(
    doc: Any,
    data: dict[str, Any],
    source: Path | None,
    origin: tuple[float, float] = (0.0, 0.0),
) -> Any:
    """透视图。源图里的 adads 图块搬过来，改名成 perspective。"""
    block_dxf = ensure_block(source, SOURCE_BLOCKS[PERSPECTIVE])
    copy_block(block_dxf, SOURCE_BLOCKS[PERSPECTIVE], doc, new_name=PERSPECTIVE)
    return add_block(doc, PERSPECTIVE, origin)


def draw_frame(
    doc: Any,
    data: dict[str, Any],
    source: Path | None,
    origin: tuple[float, float] = (0.0, 0.0),
) -> Any:
    """图框。"""
    raise NotImplementedError("图框还没画。")


def draw_note(
    doc: Any,
    data: dict[str, Any],
    source: Path | None,
    origin: tuple[float, float] = (0.0, 0.0),
) -> Any:
    """说明。"""
    raise NotImplementedError("说明还没画。")


def draw_posts(
    doc: Any,
    data: dict[str, Any],
    source: Path | None,
    origin: tuple[float, float] = (0.0, 0.0),
) -> Any:
    """立柱。"""
    raise NotImplementedError("立柱还没画。")


def main(
    source_dwg: Path | None = None,
    mode: str = "svg",
    input_path: Path | None = None,
) -> Path:
    """mode 取 svg（浏览器预览，快）或 acad（AutoCAD 只读打开，慢）。

    source_dwg 不给就用图块库里现成的图块。
    """
    dxf = source_dxf(source_dwg)
    data = draw_input.load(input_path)
    doc = new_document()
    draw_perspective(doc, data, dxf)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    name = next_name(OUTPUT)
    destination = OUTPUT / f"{name}.dxf"
    doc.saveas(destination)
    print(destination)
    if mode == "acad":
        open_readonly(destination)
    else:
        print(preview_svg(doc, OUTPUT / f"{name}.svg"))
    return destination


if __name__ == "__main__":
    argv = sys.argv[1:]
    main(
        Path(argv[0]) if argv else None,
        argv[1] if len(argv) > 1 else "svg",
        Path(argv[2]) if len(argv) > 2 else None,
    )
