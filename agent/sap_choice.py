"""调用 SAP2000 之前，用户要先定下来的三件事。

主梁材质、主梁截面高、立柱材质。这三项没定下来就不调用 SAP2000，所以每一项
都做成选择题，让用户用鼠标点，不用打字。

这三项每次调用之前都要重新确认一遍。用户之前已经定过，也照样再问一次，
只是默认选中上一次定的那一项——用户对上次的结果不满意，想换截面或换材质，
就在这一轮里改。

主梁材质和立柱材质写回 design_case.json 的 materials。主梁截面高写进
section_selection.json——它是选型决策，不是输入参数，所以不进 design_case.json。

壁厚和立柱截面不在这里选。这两样是在 SAP2000 里算一次之后，按内力挑应力比
不超过 0.95、单米重最轻的截面；材质只决定 fy，所以同一组内力下，材质越强，
要的截面越轻。这就是"在可选择的截面里结合材质做最经济的选择"。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent import beam_section, case_edit
from agent.settings import ROOT

# 三项选择各自在 design_case.json 里的位置。主梁截面高不在 design_case 里。
BEAM_MATERIAL = "materials.steel_grade"
COLUMN_MATERIAL = "materials.column_steel_grade"
ACROSS_FLATS = "across_flats"

# 主梁截面表和立柱截面表。表里的 materials 列出可用牌号和各自的 fy。
BEAM_TABLE = ROOT / "products" / "qizhuo30" / "sections" / "secton-octagon-165.json"
COLUMN_TABLE = ROOT / "products" / "qizhuo30" / "sections" / "section-column-w.json"

# 材质取不到表里的值时，用这份额外名单兜底。
_FALLBACK_BEAM = (("Q355B", 355.0), ("Q235B", 235.0), ("S350", 350.0), ("S420", 420.0), ("S450", 450.0), ("S550", 550.0))
_FALLBACK_COLUMN = (
    ("Q235B", 235.0),
    ("Q355B", 355.0),
    ("Q420", 420.0),
    ("Q460", 460.0),
    ("A572G R50", 345.0),
    ("A572G R65", 450.0),
)

# 三个问题的顺序和说法。
ITEMS: tuple[dict[str, str], ...] = (
    {
        "key": COLUMN_MATERIAL,
        "label": "立柱钢构件材质",
        "hint": "只影响立柱的屈服强度 fy，和主梁材质互不影响。",
    },
    {
        "key": ACROSS_FLATS,
        "label": "主梁截面高",
        "hint": "主梁截面高由产品型号定，不按力学分析定。同一支架只有一种，要么全 141，要么全 165。",
    },
    {
        "key": BEAM_MATERIAL,
        "label": "主梁钢构件材质",
        "hint": "只影响主梁的屈服强度 fy，截面几何与材质无关。",
    },
)

# 主梁截面高的两个候选，附上说明。
_ACROSS_FLAT_CHOICES = (
    {"value": "141", "label": "141 mm（截面小、重量轻）"},
    {"value": "165", "label": "165 mm（截面大、承载能力强）"},
)


def item_label(key: str) -> str:
    """这一项在话里怎么说。"""
    for item in ITEMS:
        if item["key"] == key:
            return item["label"]
    return key


def current_values(case: Any, project_dir: Path | None) -> dict[str, str]:
    """这三项现在各是什么值。没定的就不在里面。"""
    values: dict[str, str] = {}
    materials = case.get("materials") if isinstance(case, dict) else None
    materials = materials if isinstance(materials, dict) else {}
    for key in (BEAM_MATERIAL, COLUMN_MATERIAL):
        value = materials.get(key.split(".")[-1])
        if isinstance(value, str) and value.strip():
            values[key] = value.strip()
    across = beam_section.chosen_across_flats(project_dir)
    if across:
        values[ACROSS_FLATS] = across
    return values


def missing(case: Any, project_dir: Path | None) -> list[str]:
    """还没定下来的项，按 ITEMS 的顺序。"""
    values = current_values(case, project_dir)
    return [item["key"] for item in ITEMS if item["key"] not in values]


def ready(case: Any, project_dir: Path | None) -> bool:
    """这三项是不是都定下来了。都定了才允许问要不要调用 SAP2000。"""
    return not missing(case, project_dir)


def choices_for(key: str) -> list[dict[str, str]]:
    """这一项可以选什么。"""
    if key == ACROSS_FLATS:
        return [dict(item) for item in _ACROSS_FLAT_CHOICES]
    if key == BEAM_MATERIAL:
        return _material_choices(BEAM_TABLE, _FALLBACK_BEAM)
    if key == COLUMN_MATERIAL:
        return _material_choices(COLUMN_TABLE, _FALLBACK_COLUMN)
    return []


def build(case: Any, project_dir: Path | None) -> dict[str, Any]:
    """把这三项做成一张选择题表单。

    三项一次全问，不只问没定下来的。已经定过的项默认选中上次的值，
    用户想换就在这一轮里改。
    """
    values = current_values(case, project_dir)
    fields: list[dict[str, Any]] = []
    for item in ITEMS:
        key = item["key"]
        fields.append(
            {
                "key": key,
                "label": item["label"],
                "type": "radio",
                "hint": item["hint"],
                "value": values.get(key, ""),
                "choices": choices_for(key),
            }
        )
    return {
        "mode": "sap_choice",
        "title": "调用 SAP2000 之前先确认这三项",
        "fields": fields,
    }


def apply(case_path: Path, choices: dict[str, Any]) -> tuple[bool, str]:
    """把用户选的三项存下来。

    材质写进 design_case.json（存成新的一版），主梁截面高写进 section_selection.json。
    """
    project_dir = Path(case_path).parent
    updates: dict[str, str] = {}
    across: str | None = None
    for key, raw in (choices or {}).items():
        value = str(raw or "").strip()
        if not value:
            continue
        if key == ACROSS_FLATS:
            if value not in beam_section.ACROSS_FLATS_OPTIONS:
                return False, f"主梁截面高只能是 {'、'.join(beam_section.ACROSS_FLATS_OPTIONS)}。"
            across = value
            continue
        if key not in (BEAM_MATERIAL, COLUMN_MATERIAL):
            return False, f"不认识这一项：{key}"
        allowed = {item["value"] for item in choices_for(key)}
        if allowed and value not in allowed:
            return False, f"{item_label(key)}没有 {value} 这个牌号。"
        updates[key] = value
    if not updates and across is None:
        return False, "没有选择要保存的内容。"

    if updates:
        saved, message = case_edit.save_form(Path(case_path), updates)
        if not saved and "没有改动" not in message:
            return False, message
    if across is not None:
        beam_section.write_selection(project_dir, across)
    return True, _summary(updates, across)


def _summary(updates: dict[str, str], across: str | None) -> str:
    parts = []
    if COLUMN_MATERIAL in updates:
        parts.append(f"立柱钢构件材质 {updates[COLUMN_MATERIAL]}")
    if across is not None:
        parts.append(f"主梁截面高 {across} mm")
    if BEAM_MATERIAL in updates:
        parts.append(f"主梁钢构件材质 {updates[BEAM_MATERIAL]}")
    return "已保存：" + "，".join(parts) + "。"


def _material_choices(table_path: Path, fallback: tuple[tuple[str, float], ...]) -> list[dict[str, str]]:
    """截面表里的可用牌号，标上屈服强度。"""
    rows = _table_materials(table_path)
    if not rows:
        rows = list(fallback)
    return [
        {"value": name, "label": f"{name}（fy = {fy:g} MPa）"}
        for name, fy in rows
    ]


def _table_materials(table_path: Path) -> list[tuple[str, float]]:
    try:
        data = json.loads(Path(table_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("materials") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[tuple[str, float]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        try:
            fy = float(item.get("fy_mpa"))
        except (TypeError, ValueError):
            continue
        out.append((name, fy))
    return out
