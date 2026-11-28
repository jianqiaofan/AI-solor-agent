"""主梁截面高的选型：141 还是 165。

主梁截面的对边距离（截面高）按产品型号定，不按力学分析定。同一支架的主梁
截面高只有一种，要么全 141，要么全 165；每段主梁的壁厚各自独立挑选。

所以流程分成两段：
1. 探测段：全部杆件先用各自表里最轻的截面算一次。内力只取决于几何和荷载，
   与截面无关（模型没做二阶分析），所以这段内力可以用来比较 141 和 165。
2. 选型段：用户选定截面高之后，按内力为每根杆件挑截面。

选型结果存在 section_design.json 里，不进 design_case.json——它是选型决策，
不是输入参数。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# 候选的截面高。同一支架的主梁截面高只有一种，要么全 141，要么全 165。
ACROSS_FLATS_OPTIONS: tuple[str, ...] = ("141", "165")
DEFAULT_ACROSS_FLATS = "165"

# 选型文件的名字。放在成果目录里，和分析结果、截面设计说明放在一起。
SELECTION_FILE = "section_selection.json"


def selection_path(project_dir: Path) -> Path:
    return Path(project_dir) / SELECTION_FILE


def read_selection(project_dir: Path | None) -> dict[str, Any]:
    """读上次选定的截面高。没有就返回空字典。"""
    if project_dir is None:
        return {}
    path = selection_path(project_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_selection(project_dir: Path | None, across_flats: str) -> bool:
    """记下选定的截面高。"""
    if project_dir is None:
        return False
    path = selection_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"across_flats": across_flats}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return True


def chosen_across_flats(project_dir: Path | None) -> str | None:
    """已经选定的截面高。没选过就返回 None。"""
    value = read_selection(project_dir).get("across_flats")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def parse_across_flats(text: str) -> str | None:
    """从一句话里认出主梁截面高。

    「主梁用 141」「主梁截面改成 165」「换成 141 的」都认。
    只认 141 和 165 这两个数，不会把别的尺寸认成截面高。
    """
    if not text:
        return None
    patterns = [
        # 主梁明确跟着数字。
        r"(?:主梁|大梁|主檩).{0,10}?(?<![0-9.])(141|165)(?![0-9.])",
        # 或者数字前面有「截面高、截面、规格、改成、换成、用」。
        r"(?:截面高|截面尺寸|截面|规格).{0,10}?(?<![0-9.])(141|165)(?![0-9.])",
        r"(?:改成|换成|改用|选用|用|选).{0,6}?(?<![0-9.])(141|165)(?![0-9.])",
    ]
    for pattern in patterns:
        found = re.search(pattern, text)
        if found:
            return found.group(1)
    return None
