"""按截面强度算应力比，并从截面表里挑选截面。

每个输出点、每个工况或组合各算一次，取最大值：
- 正应力 σ = |N| / A + √(M2² + M3²) / W，W 取控制轴的弹性截面模量
- 剪应力 τ = √(V2² + V3²) / As + |T| / Wt
- 应力比 = √(σ² + 3τ²) / (φ · fy)，φ = 0.9

控制轴：正八角管各向同性，取角轴；W 形钢立柱在支架平面内受弯，取弱轴。

只验算截面强度。立柱的整体稳定和板件局部屈曲没有验算。
"""

from __future__ import annotations

import math
from typing import Any

PHI = 0.9
SELECT_LIMIT = 0.95
ACCEPT_LIMIT = 1.0


def controlling_modulus(section: dict[str, Any], weak_axis: bool) -> float:
    """控制轴的弹性截面模量。

    正八角管两个方向的截面模量相同，取角轴（较小的一个）。
    W 形钢取弱轴，因为立柱在支架平面内受弯。
    """
    if "W_el_weak_mm3" in section:
        return float(section["W_el_weak_mm3"] if weak_axis else section["W_el_mm3"])
    return float(section["W_el_corner_mm3"])


def controlling_radius(section: dict[str, Any], weak_axis: bool) -> float:
    """控制轴的回转半径。"""
    if "radius_of_gyration_weak_mm" in section:
        return float(
            section["radius_of_gyration_weak_mm"]
            if weak_axis
            else section["radius_of_gyration_mm"]
        )
    return float(section["radius_of_gyration_mm"])


def station_ratio(
    row: dict[str, Any],
    section: dict[str, Any],
    fy_mpa: float,
    weak_axis: bool = False,
) -> float:
    axial = abs(float(row["P"])) * 1e3 / float(section["area_mm2"])
    moment = math.hypot(float(row["M2"]), float(row["M3"])) * 1e6
    bending = moment / controlling_modulus(section, weak_axis)
    shear = math.hypot(float(row["V2"]), float(row["V3"])) * 1e3 / float(section["shear_area_mm2"])
    twist = abs(float(row["T"])) * 1e6 / float(section["torsion_modulus_mm3"])
    normal = axial + bending
    tangential = shear + twist
    return math.sqrt(normal**2 + 3.0 * tangential**2) / (PHI * fy_mpa)


def member_ratio(
    rows: list[dict[str, Any]],
    section: dict[str, Any],
    fy_mpa: float,
    weak_axis: bool = False,
) -> tuple[float, str]:
    """返回最大应力比和控制它的工况或组合。"""
    if not rows:
        raise ValueError("没有内力，不能验算。")
    worst = max(rows, key=lambda row: station_ratio(row, section, fy_mpa, weak_axis))
    return station_ratio(worst, section, fy_mpa, weak_axis), str(worst.get("case") or "")


def lightest_section(
    rows: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    fy_mpa: float,
    limit: float = SELECT_LIMIT,
    weak_axis: bool = False,
) -> dict[str, Any] | None:
    """应力比不超过 limit 的截面里，单米重最轻的一个。都不行时返回 None。"""
    for section in sorted(sections, key=lambda item: float(item["mass_kg_per_m"])):
        ratio, _case = member_ratio(rows, section, fy_mpa, weak_axis)
        if ratio <= limit:
            return section
    return None
