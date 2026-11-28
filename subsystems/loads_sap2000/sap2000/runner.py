"""按线模和荷载文件驱动 SAP2000，挑选截面，并读回 analysis_result.json。

主梁用正八角管截面表，立柱用 W 形钢截面表，两张表各配各的材质。

主梁的截面高度（对边距离 141 或 165 mm）按产品型号定，不按力学分析定。
所以调用之前先问用户选哪一种，选定之后按这个值取表。

同一支架的主梁截面高度只有一种，要么全 141，要么全 165；但每段主梁的
壁厚各自独立挑选：端部段弯矩小，选薄壁；中间段弯矩大，选厚壁。

选截面的过程：
1. 全部杆件先用各自表里最轻的截面计算一次。
2. 按这次的内力，为每根杆件挑选应力比不超过 0.95、单米重最轻的截面，
   然后用挑选的截面再算一次。应力比都不超过 1.0 就合格；否则按新的
   内力重新挑选，再算。

荷载文件没有组合时，按 ASCE 7-16 第 2.3.1 节强度设计组合补上。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sap2000.check import ACCEPT_LIMIT, PHI, SELECT_LIMIT, lightest_section, member_ratio
from sap2000.model import (
    analysis_document,
    beam_line_loads,
    combination_factors,
    members_from_line_model,
)
from sap2000.program import sap2000_executable
from sap2000.sections import load_sections, select_material, table_materials

ROOT = Path(__file__).resolve().parents[3]
SECTION_TABLE = ROOT / "products" / "qizhuo30" / "sections" / "secton-octagon-165.json"
COLUMN_TABLE = ROOT / "products" / "qizhuo30" / "sections" / "section-column-w.json"

# 主梁可选的正八角管截面表，按对边距离的名字选。
SECTION_TABLES = {
    "165": SECTION_TABLE,
    "141": ROOT / "products" / "qizhuo30" / "sections" / "section-octagon-141.json",
}
# 主梁可选的对边距离。同一支架的主梁高度只有一种，要么全 141，要么全 165。
BEAM_ACROSS_FLATS = ("141", "165")
# 没指定时的缺省值。
DEFAULT_ACROSS_FLATS = "165"
MAX_ROUNDS = 6


def run_analysis(
    design_case: dict[str, Any],
    loads: dict[str, Any],
    template_dir: Path,
    work_dir: Path,
    session: Any = None,
) -> dict[str, Any]:
    """返回符合 contracts/schemas/analysis_result.schema.json 的对象。"""
    _ = template_dir
    return run_design(design_case, loads, work_dir, session)[0]


def across_flats_key(across_flats: str | int | float | None) -> str:
    """把对边距离归一成表的名字。认不出来就用缺省的那张。"""
    if across_flats is None:
        return DEFAULT_ACROSS_FLATS
    if isinstance(across_flats, str):
        text = across_flats.strip()
        if text in SECTION_TABLES:
            return text
        try:
            across_flats = float(text)
        except ValueError:
            return DEFAULT_ACROSS_FLATS
    try:
        value = float(across_flats)
    except (TypeError, ValueError):
        return DEFAULT_ACROSS_FLATS
    for key in SECTION_TABLES:
        if abs(float(key) - value) <= 0.05:
            return key
    return DEFAULT_ACROSS_FLATS


def table_for_across_flats(across_flats: str | int | float | None) -> Path:
    """对边距离对应的截面表路径。"""
    return SECTION_TABLES[across_flats_key(across_flats)]


def run_design(
    design_case: dict[str, Any],
    loads: dict[str, Any],
    work_dir: Path,
    session: Any = None,
    table_path: Path | None = None,
    material_name: str | None = None,
    column_table_path: Path = COLUMN_TABLE,
    column_material_name: str | None = None,
    across_flats: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """返回 (analysis_result, 截面选择说明)。

    work_dir 存放本次的模型文件。线模读取 work_dir 的上一级 line_model.json。
    material_name 是主梁材质，column_material_name 是立柱材质，
    都为空时各用自己表里的第一种。

    across_flats 是主梁截面的对边距离（"141" 或 "165"）。同一支架的主梁截面高
    只有一种，所以整条主梁共用一张表；每段主梁的壁厚各自独立挑选。

    每次调用都自己建一次模型，所以换截面表之后要重算一次是必然的。
    """
    revision = str(design_case.get("revision") or "").strip()
    if not revision:
        raise ValueError("设计案例没有修订号。")

    key = across_flats_key(across_flats)
    if table_path is None:
        table_path = SECTION_TABLES[key]

    beam_table = load_sections(table_path)
    column_table_data = load_sections(column_table_path)
    beam_material = select_material(beam_table, material_name)
    column_material = select_material(column_table_data, column_material_name)

    members = members_from_line_model(_read_line_model(Path(work_dir)))
    cases = beam_line_loads(loads)
    combinations = combination_factors(_with_combinations(loads), cases)
    model_path = Path(work_dir) / "model.sdb"

    # 每根杆件按角色查自己的表：主梁查八角管表，立柱查 W 形钢表。
    tables = {"beam": beam_table, "column": column_table_data}
    materials = {"beam": beam_material, "column": column_material}
    sections: dict[str, dict[str, Any]] = {}
    for role, table in tables.items():
        for item in table["sections"]:
            sections[item["name"]] = item

    active = session
    owns_session = session is None
    if active is None:
        from sap2000.api import SapSession

        active = SapSession(sap2000_executable())

    assignment: dict[str, str] = {}
    for member in members:
        role = str(member["role"])
        table = tables.get(role, beam_table)
        lightest = min(table["sections"], key=lambda item: float(item["mass_kg_per_m"]))
        assignment[member["id"]] = lightest["name"]
        member["section"] = lightest["name"]

    active.build(members, cases, combinations, tables, model_path, materials)

    rounds: list[dict[str, Any]] = []
    passed = False
    message = ""
    checked: dict[str, tuple[float, str]] = {}
    ratios: dict[str, float] = {}
    solved = dict(assignment)
    for number in range(1, MAX_ROUNDS + 1):
        forces = active.solve(assignment)
        solved = dict(assignment)
        checked = _check_ratios(members, assignment, forces, sections, materials)
        ratios = {key: value[0] for key, value in checked.items()}
        rounds.append({"round": number, "sections": dict(assignment), "ratios": _rounded(ratios)})
        chosen, missing = _pick_sections(members, forces, tables, materials)
        within = all(value <= ACCEPT_LIMIT for value in ratios.values())
        if within and (number > 1 or chosen == assignment):
            passed = True
            break
        if chosen == assignment:
            message = "截面表里最重的截面也不能让这些杆件的应力比降到 0.95 以下：" + "、".join(missing) + "。"
            break
        assignment = chosen
    else:
        message = f"算了 {MAX_ROUNDS} 次，应力比仍有超过 1.0 的杆件。"

    document = analysis_document(
        revision,
        str(model_path),
        members,
        forces,
        solved,
        ratios,
        passed,
    )
    _validate(document)
    design = _design(
        table_path,
        column_table_path,
        beam_table,
        column_table_data,
        combinations,
        rounds,
        members,
        solved,
        checked,
        sections,
        message,
        beam_material,
        column_material,
    )
    # 每一轮选截面都还要接着算，等最后一次内力读完再问要不要关。
    if owns_session:
        active.offer_close()
    return document, design


def _pick_sections(
    members: list[dict[str, Any]],
    forces: dict[str, list[dict[str, Any]]],
    tables: dict[str, dict[str, Any]],
    materials: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], list[str]]:
    """按内力给每根杆件选一个应力比够用的最轻截面。

    连最重的截面都压不住的杆件，编号记在 missing 里。
    """
    chosen: dict[str, str] = {}
    missing: list[str] = []
    for member in members:
        role = str(member["role"])
        table = tables.get(role)
        if table is None:
            continue
        fy = float(materials[role]["fy_mpa"])
        picked = lightest_section(
            forces[member["id"]], table["sections"], fy, SELECT_LIMIT, _weak_axis(member)
        )
        if picked is None:
            missing.append(member["id"])
            picked = max(table["sections"], key=lambda item: float(item["mass_kg_per_m"]))
        chosen[member["id"]] = picked["name"]
    return chosen, missing


def _check_ratios(
    members: list[dict[str, Any]],
    assignment: dict[str, str],
    forces: dict[str, list[dict[str, Any]]],
    sections: dict[str, dict[str, Any]],
    materials: dict[str, dict[str, Any]],
) -> dict[str, tuple[float, str]]:
    checked: dict[str, tuple[float, str]] = {}
    for member in members:
        name = assignment[member["id"]]
        checked[member["id"]] = member_ratio(
            forces[member["id"]],
            sections[name],
            float(materials[str(member["role"])]["fy_mpa"]),
            _weak_axis(member),
        )
    return checked


def _read_line_model(work_dir: Path) -> dict[str, Any]:
    """读线模。线模在 work_dir 的上一级。"""
    line_path = Path(work_dir).parent / "line_model.json"
    try:
        line_model = json.loads(line_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("线模文件读不出来。") from exc
    if not isinstance(line_model, dict):
        raise ValueError("线模文件读不出来。")
    return line_model


def _weak_axis(member: dict[str, Any]) -> bool:
    """立柱按弱轴验算，主梁按角轴。

    立柱在支架平面内受弯，平面内弯矩绕弱轴，所以取弱轴截面模量。
    """
    return str(member.get("role")) == "column"


def _with_combinations(loads: dict[str, Any]) -> dict[str, Any]:
    if loads.get("combinations"):
        return loads
    from loads.tools.combinations import strength_combinations

    area_cases = [item for item in loads.get("cases") or [] if isinstance(item, dict)]
    return {**loads, "combinations": strength_combinations(area_cases)}


def _design(
    table_path: Path,
    column_table_path: Path,
    beam_table: dict[str, Any],
    column_table_data: dict[str, Any],
    combinations: list[dict[str, Any]],
    rounds: list[dict[str, Any]],
    members: list[dict[str, Any]],
    assignment: dict[str, str],
    checked: dict[str, tuple[float, str]],
    sections: dict[str, dict[str, Any]],
    message: str,
    beam_material: dict[str, Any],
    column_material: dict[str, Any],
) -> dict[str, Any]:
    from loads.tools.combinations import formula

    rows = []
    total = 0.0
    for member in members:
        section = sections[assignment[member["id"]]]
        mass = float(section["mass_kg_per_m"]) * float(member["length"])
        total += mass
        ratio, governing = checked[member["id"]]
        rows.append(
            {
                "id": member["id"],
                "role": member["role"],
                "length_m": round(float(member["length"]), 4),
                "section": section["name"],
                "mass_kg_per_m": section["mass_kg_per_m"],
                "mass_kg": round(mass, 2),
                "ratio": round(ratio, 4),
                "governing": governing,
            }
        )
    return {
        "table": table_path.name,
        "across_flats_mm": float(beam_table.get("across_flats_mm") or 0),
        "across_flats": across_flats_key(beam_table.get("across_flats_mm")),
        "column_table": column_table_path.name,
        "material": beam_material["name"],
        "fy_mpa": float(beam_material["fy_mpa"]),
        "materials_available": [str(item["name"]) for item in table_materials(beam_table)],
        "column_material": column_material["name"],
        "column_fy_mpa": float(column_material["fy_mpa"]),
        "column_materials_available": [
            str(item["name"]) for item in table_materials(column_table_data)
        ],
        "phi": PHI,
        "select_limit": SELECT_LIMIT,
        "accept_limit": ACCEPT_LIMIT,
        "combination_basis": "ASCE 7-16 第 2.3.1 节强度设计（LRFD）",
        "combinations": [
            {"id": item["id"], "formula": formula(item)} for item in combinations
        ],
        "check": (
            "每个输出点：σ = |N|/A + √(M2²+M3²)/W，τ = √(V2²+V3²)/As + |T|/Wt，"
            "应力比 = √(σ²+3τ²)/(φ·fy)。主梁用角轴截面模量，立柱用弱轴截面模量。"
            "只验算截面强度，立柱整体稳定和板件局部屈曲没有验算。"
        ),
        "rounds": rounds,
        "members": rows,
        "total_mass_kg": round(total, 2),
        "message": message,
    }


def _rounded(values: dict[str, float]) -> dict[str, float]:
    return {key: round(value, 4) for key, value in values.items()}


def _validate(document: dict[str, Any]) -> None:
    schema_path = ROOT / "contracts" / "schemas" / "analysis_result.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    from jsonschema import Draft202012Validator

    Draft202012Validator(schema).validate(document)
