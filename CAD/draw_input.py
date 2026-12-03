"""绘图输入。

各个画图接口的公共输入。图上要写什么、立柱摆在哪，全在这个文件里。

文件在 `CAD/data/draw_input.json`，格式是：

```json
{
  "drawing_frame": { "project_number": "…", "…": "…" },
  "drawing_note": { "parameter": {…}, "contral_system": {…} },
  "post": [["dn", 656, 1500], …]
}
```

`post` 每一项是 `[类型, y 坐标, 高度]`，类型 `dn` 是驱动立柱、
`n` 是普通立柱、`t` 是特殊立柱。后面字段按需要加。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
DEFAULT_INPUT = DATA_DIR / "draw_input.json"

FRAME = "drawing_frame"
NOTE = "drawing_note"
POSTS = "post"


class DrawInputError(RuntimeError):
    """绘图输入读不出来或格式不对。"""


def default_path() -> Path:
    """默认的输入文件路径。"""
    return DEFAULT_INPUT


def load(path: Path | None = None) -> dict[str, Any]:
    """读绘图输入。"""
    target = Path(path or DEFAULT_INPUT)
    if not target.is_file():
        raise DrawInputError(f"绘图输入不存在：{target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DrawInputError(f"绘图输入不是合法的 JSON：{target}（{exc}）") from exc
    if not isinstance(data, dict):
        raise DrawInputError(f"绘图输入最外层应该是对象：{target}")
    return data


def frame(data: dict[str, Any]) -> dict[str, Any]:
    """图框上要写的内容。"""
    block = data.get(FRAME)
    if not isinstance(block, dict):
        raise DrawInputError(f"绘图输入里没有 {FRAME} 这一段。")
    return block


def note(data: dict[str, Any]) -> dict[str, Any]:
    """说明栏的内容。"""
    block = data.get(NOTE)
    if not isinstance(block, dict):
        raise DrawInputError(f"绘图输入里没有 {NOTE} 这一段。")
    return block


def posts(data: dict[str, Any]) -> list[list[Any]]:
    """立柱表。每项是 [类型, y 坐标, 高度]。"""
    rows = data.get(POSTS)
    if not isinstance(rows, list) or not rows:
        raise DrawInputError(f"绘图输入里没有 {POSTS} 这一段。")
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            raise DrawInputError(f"{POSTS} 第 {index} 行格式不对，应该是 [类型, y, 高度]。")
    return [list(row) for row in rows]


if __name__ == "__main__":
    import sys

    source = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    print(json.dumps(load(source), ensure_ascii=False, indent=2))
