"""正八角管截面：截面参数和截面表文件。

截面表文件只在第一次时建立。以后只追加表里还没有的厚度，已有的行不重算、不改动。

几何参数（A、I、W 等）与材质无关，由壁厚唯一确定。表里的 materials 列出这张表可用的
各种钢材，几何参数由各材质共用；计算时选定一种材质，只用它自己的 fy。

几何约定：
- 外轮廓是正八边形，对边距离（两条平行边之间）为 across_flats_mm。
- 壁厚 t 垂直于边量取，内轮廓是对边距离 across_flats_mm - 2t 的正八边形。
- 角部按尖角计算，不计折弯圆角。
- 形心在八边形中心。惯性矩对任一形心轴都相同。
- 截面模量分边轴（中和轴平行于一对边）和角轴（中和轴穿过一对角）两种，角轴较小。
- 抗扭惯性矩按薄壁闭口截面 Bredt 公式，以壁厚中线计算。
- 剪切面积取 A/2，与薄壁圆管相同。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

STEEL_DENSITY_KG_M3 = 7850.0
_TAN = math.tan(math.pi / 8)

Q355B = {
    "name": "Q355B",
    "fy_mpa": 355.0,
    "fy_note": "厚度不超过 16 mm 时的屈服强度",
    "E_mpa": 206000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# GB/T 700。厚度超过 16 mm 时屈服强度降到 225 MPa，本表的壁厚都远小于 16 mm。
Q235B = {
    "name": "Q235B",
    "fy_mpa": 235.0,
    "fy_note": "GB/T 700，t ≤ 16 mm 时 fy = 235 MPa，t > 16 mm 时 fy = 225 MPa",
    "E_mpa": 206000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# EN 10025-2。牌号里的数字是 t ≤ 16 mm 的最小屈服强度，壁厚增加时逐档下降。
S450 = {
    "name": "S450",
    "fy_mpa": 450.0,
    "fy_note": (
        "EN 10025-2，t ≤ 16 mm 时 fy = 450 MPa；"
        "16–40 mm 为 430 MPa，40–63 mm 为 410 MPa，63–80 mm 为 390 MPa，80–100 mm 为 380 MPa"
    ),
    "E_mpa": 210000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# EN 10025-3 正火细晶粒钢。
S420 = {
    "name": "S420",
    "fy_mpa": 420.0,
    "fy_note": (
        "EN 10025-3（S420N/NL），t ≤ 16 mm 时 fy = 420 MPa；"
        "16–40 mm 为 400 MPa，40–63 mm 为 390 MPa，63–80 mm 为 370 MPa，80–100 mm 为 360 MPa"
    ),
    "E_mpa": 210000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# EN 10025-6 淬火回火高强钢。t ≤ 50 mm 的屈服强度都是 550 MPa。
S550 = {
    "name": "S550",
    "fy_mpa": 550.0,
    "fy_note": (
        "EN 10025-6（S550Q/QL，淬火回火），t ≤ 50 mm 时 fy = 550 MPa；"
        "50–100 mm 为 530 MPa，100–150 mm 为 490 MPa"
    ),
    "E_mpa": 210000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# EN 10025 里没有 S350 这个牌号（EN 10025-2 是 S235/S275/S355/S460/S500，
# EN 10025-3 和 -4 是 S275/S355/S420/S460）。S350GD 是 EN 10346 的冷轧镀锌薄板。
# 这里按项目指定的名义牌号记录，用料前要核对质量证明书。
S350 = {
    "name": "S350",
    "fy_mpa": 350.0,
    "fy_note": (
        "项目指定的名义牌号，t ≤ 16 mm 时 fy = 350 MPa。"
        "EN 10025 没有 S350 这一牌号，用料前要核对质量证明书"
    ),
    "E_mpa": 210000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# 表里默认可用的材质，按这个顺序列出。
MATERIALS = (Q355B, Q235B, S350, S420, S450, S550)

# 立柱截面表（products/qizhuo30/sections/section-column-w.json）用的材质。
# 立柱和主梁分开设材质，各查各的表。
Q420 = {
    "name": "Q420",
    "fy_mpa": 420.0,
    "fy_note": (
        "GB/T 1591，t ≤ 16 mm 时 fy = 420 MPa；"
        "16–40 mm 为 410 MPa，40–63 mm 为 390 MPa，63–80 mm 为 370 MPa，80–100 mm 为 360 MPa"
    ),
    "E_mpa": 206000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

Q460 = {
    "name": "Q460",
    "fy_mpa": 460.0,
    "fy_note": (
        "GB/T 1591，t ≤ 16 mm 时 fy = 460 MPa；"
        "16–40 mm 为 450 MPa，40–63 mm 为 430 MPa，63–80 mm 为 410 MPa，80–100 mm 为 390 MPa"
    ),
    "E_mpa": 206000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# ASTM A572 Gr.50，牌号里的 50 是 ksi。上屈服强度 50 ksi = 345 MPa。
A572G_R50 = {
    "name": "A572G R50",
    "fy_mpa": 345.0,
    "fy_note": "ASTM A572 Gr.50，上屈服强度 50 ksi = 345 MPa",
    "E_mpa": 200000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# ASTM A572 Gr.65，牌号里的 65 是 ksi。上屈服强度 65 ksi = 450 MPa。
A572G_R65 = {
    "name": "A572G R65",
    "fy_mpa": 450.0,
    "fy_note": "ASTM A572 Gr.65，上屈服强度 65 ksi = 450 MPa",
    "E_mpa": 200000.0,
    "poisson": 0.3,
    "thermal_expansion": 1.2e-5,
    "density_kg_m3": STEEL_DENSITY_KG_M3,
}

# 立柱截面表里默认可用的材质。
COLUMN_MATERIALS = (Q235B, Q355B, Q420, Q460, A572G_R50, A572G_R65)

# 兼容旧的单材质写法。
DEFAULT_MATERIAL = Q355B

UNITS = {
    "length": "mm",
    "area": "mm2",
    "static_moment": "mm3",
    "inertia": "mm4",
    "modulus": "mm3",
    "mass": "kg/m",
}

NOTES = [
    "外轮廓为正八边形，across_flats_mm 是两条平行边之间的距离。",
    "壁厚 t 垂直于边量取，内轮廓是对边距离 across_flats_mm - 2t 的正八边形。",
    "角部按尖角计算，不计折弯圆角。",
    "形心在八边形中心，centroid_from_flat_mm 是形心到外侧边的距离。",
    "static_moment_mm3 是中和轴一侧半个截面对形心轴的面积矩（静矩）。",
    "惯性矩对任一形心轴相同，极惯性矩为其两倍。",
    "截面模量分边轴（中和轴平行于一对边）和角轴（中和轴穿过一对角），角轴较小。",
    "抗扭惯性矩和抗扭截面模量按薄壁闭口截面 Bredt 公式，以壁厚中线计算。",
    "剪切面积取 A/2。",
    "几何参数与材质无关。materials 里的各种材质共用同一组截面参数，只在 fy 上不同。",
]


def octagon_tube(across_flats_mm: float, thickness_mm: float) -> dict[str, Any]:
    outer = across_flats_mm / 2.0
    inner = outer - thickness_mm
    if thickness_mm <= 0 or inner <= 0:
        raise ValueError(f"壁厚 {thickness_mm} mm 不适用于对边 {across_flats_mm} mm 的八角管。")
    flat_out, flat_in = _octagon(outer, 0.0), _octagon(inner, 0.0)
    corner_out, corner_in = _octagon(outer, math.pi / 8), _octagon(inner, math.pi / 8)

    area = _area(flat_out) - _area(flat_in)
    inertia = _inertia_x(flat_out) - _inertia_x(flat_in)
    static_flat = _half_moment(flat_out) - _half_moment(flat_in)
    static_corner = _half_moment(corner_out) - _half_moment(corner_in)
    corner_radius = outer / math.cos(math.pi / 8)

    middle = outer - thickness_mm / 2.0
    enclosed = 8.0 * middle**2 * _TAN
    perimeter = 16.0 * middle * _TAN
    torsion = 4.0 * enclosed**2 * thickness_mm / perimeter

    return {
        "name": section_name(across_flats_mm, thickness_mm),
        "t_mm": round(thickness_mm, 2),
        "across_corners_mm": _round(2.0 * corner_radius),
        "side_mm": _round(2.0 * outer * _TAN),
        "area_mm2": _round(area),
        "mass_kg_per_m": round(area * 1e-6 * STEEL_DENSITY_KG_M3, 4),
        "centroid_from_flat_mm": _round(outer),
        "static_moment_mm3": _round(static_flat),
        "static_moment_corner_mm3": _round(static_corner),
        "I_mm4": _round(inertia),
        "polar_moment_mm4": _round(2.0 * inertia),
        "W_el_flat_mm3": _round(inertia / outer),
        "W_el_corner_mm3": _round(inertia / corner_radius),
        "W_pl_flat_mm3": _round(2.0 * static_flat),
        "W_pl_corner_mm3": _round(2.0 * static_corner),
        "radius_of_gyration_mm": _round(math.sqrt(inertia / area)),
        "torsion_constant_mm4": _round(torsion),
        "torsion_modulus_mm3": _round(2.0 * enclosed * thickness_mm),
        "shear_area_mm2": _round(area / 2.0),
    }


def section_name(across_flats_mm: float, thickness_mm: float) -> str:
    return f"OCT{across_flats_mm:g}x{thickness_mm:.1f}"


COLUMN_NOTES = [
    "立柱用 W 形宽翼缘工字钢，型号沿用 AISC 的 W 系列命名。",
    "几何参数与材质无关，只由截面型号确定。materials 里的各种材质共用同一组截面参数，只有 fy 不同。",
    "AISC Shapes Database v15.0 里真实存在的 W6、W8 型钢只有 10 个，其余型号是项目自定型钢。",
    "非轧制型钢按同系列真实型钢的外形尺寸推算，用料前必须用实际型钢表替换。",
    "强轴绕腹板方向弯曲（I_mm4、W_el_mm3），弱轴绕翼缘方向弯曲（I_weak_mm4、W_el_weak_mm3）。",
    "立柱在支架平面内受弯，用弱轴控制，所以验算取 W_el_weak_mm3。",
    "抗扭截面模量取 J/(bf/2)，与 AISC 对 W 形钢的取法一致。",
]

COLUMN_UNITS = {
    "length": "mm",
    "area": "mm2",
    "static_moment": "mm3",
    "inertia": "mm4",
    "modulus": "mm3",
    "mass": "kg/m",
}


def column_table(
    materials: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """立柱截面表的内容。"""
    from sap2000.w_shapes import COLUMN_SECTION_NAMES, w_shape

    chosen = list(materials) if materials else list(COLUMN_MATERIALS)
    return {
        "kind": "section_table",
        "family": "W 形宽翼缘工字钢",
        "shape": "wide_flange",
        "source": "AISC Shapes Database v15.0",
        "materials": chosen,
        "units": COLUMN_UNITS,
        "notes": COLUMN_NOTES,
        "sections": [w_shape(name) for name in COLUMN_SECTION_NAMES],
    }


def write_column_table(
    path: Path,
    materials: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """建立或更新立柱截面表文件，返回表的内容。"""
    table = column_table(materials)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return table


def thickness_steps(first_mm: float, last_mm: float, step_mm: float) -> list[float]:
    count = int(round((last_mm - first_mm) / step_mm))
    return [round(first_mm + index * step_mm, 2) for index in range(count + 1)]


def add_octagon_sections(
    path: Path,
    across_flats_mm: float,
    thicknesses_mm: list[float],
    materials: list[dict[str, Any]] | None = None,
) -> list[str]:
    """把表里没有的厚度追加进截面表文件，返回新加的截面名称。

    几何参数与材质无关，所以追加厚度时不用管材质；materials 只决定表里列出哪些材质。
    """
    path = Path(path)
    chosen = list(materials) if materials else list(MATERIALS)
    if path.exists():
        table = json.loads(path.read_text(encoding="utf-8"))
        if abs(float(table["across_flats_mm"]) - across_flats_mm) > 1e-9:
            raise ValueError(f"{path.name} 的对边距离是 {table['across_flats_mm']} mm，不是 {across_flats_mm} mm。")
    else:
        table = {
            "kind": "section_table",
            "family": "正八角管",
            "shape": "regular_octagon_tube",
            "across_flats_mm": across_flats_mm,
            "materials": [],
            "units": UNITS,
            "notes": NOTES,
            "sections": [],
        }
    existed = path.exists()
    merged = _merge_materials(table.get("materials"), chosen)
    materials_changed = merged != table.get("materials")
    table["materials"] = merged
    present = {round(float(item["t_mm"]), 2) for item in table["sections"]}
    added: list[str] = []
    for thickness in thicknesses_mm:
        key = round(float(thickness), 2)
        if key in present:
            continue
        row = octagon_tube(across_flats_mm, key)
        table["sections"].append(row)
        present.add(key)
        added.append(row["name"])
    # 材质有变化时也要写回，否则新增的牌号丢掉。
    if added or materials_changed or not existed:
        table["sections"].sort(key=lambda item: float(item["t_mm"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return added


def _merge_materials(
    existing: Any,
    wanted: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """把材质并进表里。已有的按名字更新，没有的追加，顺序保持。"""
    rows: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for item in existing if isinstance(existing, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        if not name or name in index:
            continue
        index[name] = item
        rows.append(item)
    for material in wanted:
        name = str(material.get("name") or "")
        if not name:
            continue
        if name in index:
            index[name].update(material)
        else:
            index[name] = dict(material)
            rows.append(dict(material))
    return rows


def load_sections(path: Path) -> dict[str, Any]:
    table = json.loads(Path(path).read_text(encoding="utf-8"))
    if table.get("kind") != "section_table" or not table.get("sections"):
        raise ValueError(f"{Path(path).name} 不是可用的截面表。")
    return table


def table_materials(table: dict[str, Any]) -> list[dict[str, Any]]:
    """表里可用的材质。旧的单材质写法也认。"""
    rows = table.get("materials")
    if isinstance(rows, list) and rows:
        return [item for item in rows if isinstance(item, dict)]
    single = table.get("material")
    return [single] if isinstance(single, dict) else []


def material_names(table: dict[str, Any]) -> list[str]:
    return [str(item["name"]) for item in table_materials(table)]


def select_material(table: dict[str, Any], name: str | None = None) -> dict[str, Any]:
    """取一种材质。名字为空时取表里的第一种。"""
    rows = table_materials(table)
    if not rows:
        raise ValueError("截面表里没有材质。")
    if name is None or not str(name).strip():
        return rows[0]
    wanted = str(name).strip()
    for item in rows:
        if str(item.get("name")) == wanted:
            return item
    raise ValueError(f"截面表里没有材质 {wanted}，只有 {'、'.join(str(i['name']) for i in rows)}。")


def _octagon(inradius: float, turn: float) -> list[tuple[float, float]]:
    """逆时针的正八边形顶点。turn 为 0 时有一对边与 x 轴平行。"""
    circumradius = inradius / math.cos(math.pi / 8)
    return [
        (
            circumradius * math.cos(math.pi / 8 + index * math.pi / 4 + turn),
            circumradius * math.sin(math.pi / 8 + index * math.pi / 4 + turn),
        )
        for index in range(8)
    ]


def _area(points: list[tuple[float, float]]) -> float:
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in _edges(points))


def _inertia_x(points: list[tuple[float, float]]) -> float:
    """对 x 轴的惯性矩 ∫y² dA。"""
    return sum(
        (x0 * y1 - x1 * y0) * (y0 * y0 + y0 * y1 + y1 * y1) for (x0, y0), (x1, y1) in _edges(points)
    ) / 12.0


def _half_moment(points: list[tuple[float, float]]) -> float:
    """y ≥ 0 那一半对 x 轴的面积矩 ∫y dA。"""
    upper = _clip_upper(points)
    return sum((x0 * y1 - x1 * y0) * (y0 + y1) for (x0, y0), (x1, y1) in _edges(upper)) / 6.0


def _clip_upper(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    kept: list[tuple[float, float]] = []
    for (x0, y0), (x1, y1) in _edges(points):
        if y0 >= 0:
            kept.append((x0, y0))
        if (y0 >= 0) != (y1 >= 0):
            ratio = y0 / (y0 - y1)
            kept.append((x0 + ratio * (x1 - x0), 0.0))
    return kept


def _edges(points: list[tuple[float, float]]):
    return zip(points, points[1:] + points[:1])


def _round(value: float) -> float:
    return round(value, 3)
