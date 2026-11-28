"""把对话里确认过的计算参数写回 design_case.json。

写之前先给上一版存一份快照，改错了能退回去。
写的时候顺手按参数齐不齐，把 status 在 draft 和 confirmed 之间升降。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from agent import case_revisions, case_status
from agent.settings import ROOT

_SCHEMA = ROOT / "contracts" / "schemas" / "design_case.schema.json"
_SOURCE = "用户在对话中填写"

_LABELS = {
    "site.design_code": "设计规范",
    "site.altitude_m": "海拔高度",
    "site.wind_speed_averaging": "风速时距",
    "site.terrain_category": "地形类别",
    "site.snow_exposure": "雪荷载暴露条件",
    "site.wind_speed": "风速",
    "site.wind_speed_unit": "风速单位",
    "site.snow_load": "雪荷载",
    "site.snow_load_unit": "雪荷载单位",
    "site.risk_category": "风险类别",
    "geometry.module_length_mm": "组件长度",
    "geometry.module_width_mm": "组件宽度",
    "geometry.ground_clearance_mm": "组件下沿离地高度",
    "geometry.arrangement_rows": "组件排数",
    "geometry.arrangement_columns": "布置列数",
    "geometry.pile_embedment_depth_mm": "桩入土深度",
    "site.temperature_high_c": "极端最高温度",
    "site.temperature_low_c": "极端最低温度",
    "geometry.module_orientation": "组件朝向",
    "materials.steel_grade": "主梁钢构件材质",
    "materials.column_steel_grade": "立柱钢构件材质",
}
_FIXED_UNITS = {
    "geometry.module_length_mm": "mm",
    "geometry.module_width_mm": "mm",
    "geometry.ground_clearance_mm": "mm",
    "geometry.pile_embedment_depth_mm": "mm",
    "site.temperature_high_c": "°C",
    "site.temperature_low_c": "°C",
}


def persist_updates(
    case: dict[str, Any],
    updates: dict[str, Any],
    path: Path | None,
    relative: str,
) -> tuple[bool, bool, str]:
    """返回 (是否有改动, 是否已写入, 给用户看的说明)。校验失败时原文件不动。"""
    if not updates:
        return False, False, ""
    trial = json.loads(json.dumps(case))
    changes = apply_updates(trial, updates)
    if not changes:
        return False, False, ""
    if path is None:
        _replace(case, trial)
        return True, False, ""
    try:
        write_case(path, trial, note=_note(changes), changes=changes)
    except ValueError as exc:
        return True, False, f"没有写入 {relative}：{exc}"
    _replace(case, trial)
    detail = "；".join(
        f"{_LABELS.get(key, key)} {_show(old)} → {_show(new)}" for key, old, new in changes
    )
    return True, True, f"已写入 {relative}：{detail}。"


def apply_updates(case: dict[str, Any], updates: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    changes: list[tuple[str, Any, Any]] = []
    for key, value in updates.items():
        old = lookup(case, key)
        if old == value:
            continue
        assign(case, key, value)
        changes.append((key, old, value))
    for key, _old, value in changes:
        _upsert_parameter(case, key, value, _unit_for(case, key))
    _refresh_load_units(case, changes)
    _refresh_design_code(case, changes)
    return changes


# 各规范的基本风速时距。改了规范，时距要跟着换成这一版能接受的那个。
_BASE_AVERAGING = {
    "USA(ASCE7-05)": "3 s gust",
    "USA(ASCE7-10)": "3 s gust",
    "USA(ASCE7-16)": "3 s gust",
    "Saudi(SBC301)": "3 s gust",
    "India(IS875)": "3 s gust",
    "Brazil(NBR 6123)": "3 s gust",
    "Philippines(NSCP 2010)": "3 s gust",
    "Mexico(CFE Code)": "3 s gust",
    "Australia(AS 1170)": "3 s gust",
    "Europe(Eurocode 1991-4)": "10 min mean",
}


def _refresh_design_code(case: dict[str, Any], changes: list[tuple[str, Any, Any]]) -> None:
    """改了设计规范，code_pack 和风速时距都要跟着改。"""
    if not any(key == "site.design_code" for key, _old, _value in changes):
        return
    code = lookup(case, "site.design_code")
    if not isinstance(code, str) or not code:
        return
    # code_pack 与 design_code 保持一致。
    case["code_pack"] = code
    if code not in _BASE_AVERAGING:
        return
    # 原来的时距是跟着旧规范来的，换规范后要换成这一版的基本风速时距。
    assign(case, "site.wind_speed_averaging", _BASE_AVERAGING[code])
    _upsert_parameter(
        case,
        "site.wind_speed_averaging",
        _BASE_AVERAGING[code],
        "",
    )


def write_case(
    path: Path,
    case: dict[str, Any],
    note: str = "",
    changes: list[tuple[str, Any, Any]] | None = None,
) -> None:
    """校验通过后写入设计案例。

    写之前把磁盘上那一版存进快照目录，再把修订号往后挪一格。
    """
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    try:
        Draft202012Validator(schema).validate(case)
    except ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path) or "design_case"
        raise ValueError(f"{location}：{exc.message}") from exc
    _apply_status(case)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 先把旧版存下来。存不上也不挡着写主文件。
    old = case_revisions.read_case(path)
    case_revisions.commit(path, old, case, note, changes)
    path.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save_form(
    path: Path,
    values: dict[str, Any],
) -> tuple[bool, str]:
    """把一张参数表存成新的一版。

    values 是 {参数位置: 新值}。只有真的变了的才算改动。
    返回 (有没有存成, 给用户看的说明)。
    """
    case = case_revisions.read_case(path)
    if case is None:
        return False, "还没有设计案例。先从资料提取设计参数。"
    trial = json.loads(json.dumps(case))
    changes = apply_updates(trial, values)
    if not changes:
        return False, "这些参数和现在的一样，没有改动。"
    try:
        write_case(path, trial, note=_note(changes), changes=changes)
    except ValueError as exc:
        return False, f"没有保存：{exc}"
    detail = "；".join(
        f"{_LABELS.get(key, key)} {_show(old)} → {_show(new)}" for key, old, new in changes
    )
    revision = trial.get("revision") or ""
    return True, f"已保存为 {revision}：{detail}。"


def _apply_status(case: dict[str, Any]) -> None:
    """按参数齐不齐，把 status 在 draft 和 confirmed 之间升降。

    只有在设计规范定下来、且算荷载要的参数都齐了，才算 confirmed。
    改空了参数就降回 draft。
    """
    status, _missing = case_status.evaluate(case)
    case["status"] = status


def _note(changes: list[tuple[str, Any, Any]]) -> str:
    """给快照记一句这次改了什么。"""
    if not changes:
        return ""
    names = "、".join(_LABELS.get(key, key) for key, _old, _new in changes)
    return f"改了{names}"


def restore_revision(path: Path, revision: str) -> tuple[bool, str]:
    """把某一版快照恢复成当前版本。

    恢复之前先给现在这一版也存一份快照，所以恢复本身也能再退回去。
    返回 (有没有恢复, 给用户看的说明)。
    """
    snapshot = case_revisions.read_snapshot(path, revision)
    if snapshot is None:
        return False, f"没有找到 {revision} 这一版。"
    current = case_revisions.read_case(path)
    if current is not None:
        # 现在这一版先存一份，恢复错了还能退回来。
        case_revisions.store_snapshot(
            path, case_revisions.current_revision(current), current
        )
    restored = json.loads(json.dumps(snapshot))
    _apply_status(restored)
    try:
        path.write_text(json.dumps(restored, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        return False, f"没有恢复 {revision}：{exc}"
    note = f"已恢复到 {revision}。"
    case_revisions.record(path, restored.get("revision", revision), f"恢复到 {revision}", None)
    return True, note


def assign(target: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    cursor = target
    for part in parts[:-1]:
        child = cursor.get(part)
        if not isinstance(child, dict):
            child = {}
            cursor[part] = child
        cursor = child
    cursor[parts[-1]] = value


def lookup(target: dict[str, Any], dotted: str) -> Any:
    cursor: Any = target
    for part in dotted.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor


def _replace(case: dict[str, Any], trial: dict[str, Any]) -> None:
    case.clear()
    case.update(trial)


def _show(value: Any) -> str:
    if value is None or value == "":
        return "空"
    return str(value)


def _unit_for(case: dict[str, Any], key: str) -> str:
    if key == "site.wind_speed":
        unit = lookup(case, "site.wind_speed_unit")
        return unit if isinstance(unit, str) else ""
    if key == "site.snow_load":
        unit = lookup(case, "site.snow_load_unit")
        return unit if isinstance(unit, str) else ""
    return _FIXED_UNITS.get(key, "")


def _refresh_load_units(case: dict[str, Any], changes: list[tuple[str, Any, Any]]) -> None:
    changed = {key for key, _old, _new in changes}
    if "site.wind_speed_unit" in changed:
        speed = lookup(case, "site.wind_speed")
        if speed is not None:
            _upsert_parameter(case, "site.wind_speed", speed, _unit_for(case, "site.wind_speed"))
    if "site.snow_load_unit" in changed:
        snow = lookup(case, "site.snow_load")
        if snow is not None:
            _upsert_parameter(case, "site.snow_load", snow, _unit_for(case, "site.snow_load"))


def _upsert_parameter(case: dict[str, Any], name: str, value: Any, unit: str) -> None:
    parameters = case.get("parameters")
    if not isinstance(parameters, list):
        parameters = []
        case["parameters"] = parameters
    for item in parameters:
        if isinstance(item, dict) and item.get("name") == name:
            item["value"] = value
            item["unit"] = unit
            item["status"] = "confirmed"
            item["source"] = _SOURCE
            return
    parameters.append(
        {
            "name": name,
            "value": value,
            "unit": unit,
            "status": "confirmed",
            "source": _SOURCE,
        }
    )
