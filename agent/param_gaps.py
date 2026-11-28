"""步骤缺参数时，缺哪些、怎么补。

缺参数的地方都用一份结构化的清单说明，
页面照着这份清单画表单，用户填完按下确认。
"""

from __future__ import annotations

from typing import Any

# 表单里每种控件的样子。
RADIO = "radio"
INPUT = "input"
SELECT = "select"

# 各个参数在表单上怎么填。
_FIELDS: dict[str, dict[str, Any]] = {
    "site.terrain_category": {
        "label": "地形类别",
        "type": SELECT,
        "choices": [
            {"value": "0", "label": "0"},
            {"value": "I", "label": "I"},
            {"value": "II", "label": "II"},
            {"value": "III", "label": "III"},
            {"value": "IV", "label": "IV"},
        ],
        "hint": "EN 1991-1-4 表 4.1。0 是海面，I 是开阔地，II 是乡村，III 是郊区，IV 是市区。",
    },
    "site.snow_exposure": {
        "label": "雪荷载暴露条件",
        "type": RADIO,
        "choices": [
            {"value": "windswept", "label": "windswept（四周无遮挡）"},
            {"value": "normal", "label": "normal（一般）"},
            {"value": "sheltered", "label": "sheltered（有遮挡）"},
        ],
        "hint": "EN 1991-1-3。决定屋顶积雪的形状系数。",
    },
    "site.wind_speed_averaging": {
        "label": "风速时距",
        "type": RADIO,
        "choices": [
            {"value": "3 s gust", "label": "3 s gust（3 秒阵风）"},
            {"value": "10 min mean", "label": "10 min mean（10 分钟平均）"},
            {"value": "1 h mean", "label": "1 h mean（1 小时平均）"},
        ],
        "hint": "要按设计规范的基本风速时距来选。",
    },
    "site.snow_load": {
        "label": "雪荷载",
        "type": INPUT,
        "hint": "地面水平雪荷载。",
    },
    "site.wind_speed": {
        "label": "风速",
        "type": INPUT,
        "hint": "基本风速。",
    },
    "site.wind_speed_unit": {
        "label": "风速单位",
        "type": SELECT,
        "choices": [
            {"value": "m/s", "label": "m/s"},
            {"value": "km/h", "label": "km/h"},
            {"value": "mph", "label": "mph"},
        ],
    },
    "site.snow_load_unit": {
        "label": "雪荷载单位",
        "type": SELECT,
        "choices": [
            {"value": "KN/m2", "label": "KN/m2"},
            {"value": "psf", "label": "psf"},
        ],
    },
    "site.risk_category": {
        "label": "风险类别",
        "type": SELECT,
        "choices": [
            {"value": "I", "label": "I"},
            {"value": "II", "label": "II"},
            {"value": "III", "label": "III"},
            {"value": "IV", "label": "IV"},
        ],
        "hint": "ASCE 7-16 风险类别。",
    },
    "site.altitude_m": {
        "label": "海拔高度",
        "type": INPUT,
        "unit": "m",
        "hint": "用于 ASCE 7-16 的高度修正系数 Ke。",
    },
    "geometry.module_length_mm": {
        "label": "组件长度",
        "type": INPUT,
        "unit": "mm",
        "hint": "组件沿主梁方向的长度。",
    },
    "geometry.module_width_mm": {
        "label": "组件宽度",
        "type": INPUT,
        "unit": "mm",
        "hint": "组件沿立柱方向的长度。",
    },
    "geometry.ground_clearance_mm": {
        "label": "组件下沿离地高度",
        "type": INPUT,
        "unit": "mm",
        "hint": "影响风荷载的高度系数。",
    },
    "geometry.arrangement_columns": {
        "label": "布置列数",
        "type": INPUT,
        "hint": "每排的组件数量。多排写成 11/22 这样的形式。",
    },
    "geometry.arrangement_rows": {
        "label": "组件排数",
        "type": INPUT,
        "hint": "组件有几排。",
    },
    "geometry.pile_embedment_depth_mm": {
        "label": "桩入土深度",
        "type": INPUT,
        "unit": "mm",
    },
    "geometry.module_weight_kg": {
        "label": "组件重量",
        "type": INPUT,
        "unit": "kg",
        "hint": "单块组件的重量。",
    },
    "geometry.module_orientation": {
        "label": "组件朝向",
        "type": RADIO,
        "choices": [
            {"value": "Portrait", "label": "Portrait（竖排）"},
            {"value": "Landscape", "label": "Landscape（横排）"},
        ],
    },
    "site.temperature_high_c": {
        "label": "极端最高温度",
        "type": INPUT,
        "unit": "°C",
    },
    "site.temperature_low_c": {
        "label": "极端最低温度",
        "type": INPUT,
        "unit": "°C",
    },
}


def field(key: str) -> dict[str, Any] | None:
    """这个参数在表单上怎么填。"""
    spec = _FIELDS.get(key)
    return dict(spec) if spec else None


def fields(keys: list[str]) -> list[dict[str, Any]]:
    """按顺序取出这些参数的表单定义。"""
    rows: list[dict[str, Any]] = []
    for key in keys:
        spec = field(key)
        if spec is None:
            continue
        row = dict(spec)
        row["key"] = key
        rows.append(row)
    return rows


def form_for(keys: list[str], title: str = "") -> dict[str, Any] | None:
    """这些参数做出来的一张表单。没有能填的就返回 None。"""
    rows = fields(keys)
    if not rows:
        return None
    return {"title": title, "fields": rows}
