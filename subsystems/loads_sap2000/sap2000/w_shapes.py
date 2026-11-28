"""W 形截面（宽翼缘工字钢）的截面参数。

数据来源：AISC Shapes Database v15.0（美国钢结构学会）。

v15.0 里真实存在的 W6、W8 型钢只有 10 个：

    W6X8.5  W6X9  W6X12  W6X15
    W8X10  W8X13  W8X15  W8X18  W8X21  W8X24

项目要求的 51 个型号里，其余 41 个（W6X6、W6X7、W6X8、W6X10、W6X11、W6X13、
W6X14，全部 .5 档，以及 W8X11、W8X12、W8X14、W8X16、W8X17、W8X19、W8X20、W8X22、
W8X23、W8X25）都不是 AISC 轧制型钢。AISC 的 W8 系列从 W8X24 直接跳到 W8X28，
中间没有档。这些型号是项目自定型钢，用料前必须用实际型钢表替换。

做法：
- 先在同系列的真实型钢之间按重量线性插值或外推出外形尺寸 d、bf、tw、tf。
- 再由这四个尺寸按平直翼缘的解析公式算出截面特性。
- 解析公式不计轧制圆角，比 AISC 的值略小。用真实型钢处的「AISC 值 / 解析值」
  修正系数把曲线拉回，权重同样线性插值。所以真实型钢处得到的就是 AISC 原值，
  中间的型号在物理上自洽：面积、惯性矩、回转半径都出自同一组外形尺寸。

几何约定（与 AISC 一致）：
- d 为截面总高，bf 为翼缘宽度，tw 为腹板厚度，tf 为翼缘厚度。
- 强轴绕腹板方向弯曲：Ix、Sx、Zx、rx。
- 弱轴绕翼缘方向弯曲：Iy、Sy、Zy、ry。
- 抗扭惯性矩 J 按 (2·bf·tf³ + h·tw³)/3 计算，不计轧制圆角。
- 抗扭截面模量 Wt 取 J/(bf/2)，与 AISC 对 W 形钢的取法一致。
"""

from __future__ import annotations

import math
from typing import Any

STEEL_DENSITY_KG_M3 = 7850.0
INCH_MM = 25.4

# AISC Shapes Database v15.0 里真实存在的 W6、W8 型钢。
# 长度 in，惯性矩 in^4，截面模量 in^3，面积 in^2。
AISC_W_SHAPES: dict[str, dict[str, float]] = {
    "W6X8.5": {
        "A": 2.52, "d": 5.83, "bf": 3.94, "tw": 0.17, "tf": 0.195,
        "Ix": 14.9, "Iy": 1.99, "Sx": 5.10, "Sy": 1.01,
        "Zx": 5.73, "Zy": 1.56, "J": 0.0333,
    },
    "W6X9": {
        "A": 2.68, "d": 5.90, "bf": 3.94, "tw": 0.17, "tf": 0.215,
        "Ix": 16.4, "Iy": 2.20, "Sx": 5.56, "Sy": 1.11,
        "Zx": 6.23, "Zy": 1.72, "J": 0.0405,
    },
    "W6X12": {
        "A": 3.55, "d": 6.03, "bf": 4.00, "tw": 0.23, "tf": 0.280,
        "Ix": 22.1, "Iy": 2.99, "Sx": 7.31, "Sy": 1.50,
        "Zx": 8.30, "Zy": 2.32, "J": 0.0903,
    },
    "W6X15": {
        "A": 4.43, "d": 5.99, "bf": 5.99, "tw": 0.23, "tf": 0.260,
        "Ix": 29.1, "Iy": 9.32, "Sx": 9.72, "Sy": 3.11,
        "Zx": 10.8, "Zy": 4.75, "J": 0.101,
    },
    "W8X10": {
        "A": 2.96, "d": 7.89, "bf": 3.94, "tw": 0.17, "tf": 0.205,
        "Ix": 30.8, "Iy": 2.09, "Sx": 7.81, "Sy": 1.06,
        "Zx": 8.87, "Zy": 1.66, "J": 0.0426,
    },
    "W8X13": {
        "A": 3.84, "d": 7.99, "bf": 4.00, "tw": 0.23, "tf": 0.255,
        "Ix": 39.6, "Iy": 2.73, "Sx": 9.91, "Sy": 1.37,
        "Zx": 11.4, "Zy": 2.15, "J": 0.0871,
    },
    "W8X15": {
        "A": 4.44, "d": 8.11, "bf": 4.02, "tw": 0.245, "tf": 0.315,
        "Ix": 48.0, "Iy": 3.41, "Sx": 11.8, "Sy": 1.70,
        "Zx": 13.6, "Zy": 2.67, "J": 0.137,
    },
    "W8X18": {
        "A": 5.26, "d": 8.14, "bf": 5.25, "tw": 0.23, "tf": 0.330,
        "Ix": 61.9, "Iy": 7.97, "Sx": 15.2, "Sy": 3.04,
        "Zx": 17.0, "Zy": 4.66, "J": 0.172,
    },
    "W8X21": {
        "A": 6.16, "d": 8.28, "bf": 5.27, "tw": 0.25, "tf": 0.400,
        "Ix": 75.3, "Iy": 9.77, "Sx": 18.2, "Sy": 3.71,
        "Zx": 20.4, "Zy": 5.69, "J": 0.282,
    },
    "W8X24": {
        "A": 7.08, "d": 7.93, "bf": 6.50, "tw": 0.245, "tf": 0.400,
        "Ix": 82.7, "Iy": 18.3, "Sx": 20.9, "Sy": 5.63,
        "Zx": 23.1, "Zy": 8.57, "J": 0.346,
    },
}

# 项目要求的立柱截面型号。排序规则：先 W6 后 W8，同一系列按重量从小到大。
COLUMN_SECTION_NAMES: tuple[str, ...] = (
    "W6X6", "W6X6.5", "W6X7", "W6X7.5", "W6X8", "W6X8.5", "W6X9", "W6X9.5",
    "W6X10", "W6X10.5", "W6X11", "W6X11.5", "W6X12", "W6X12.5", "W6X13",
    "W6X13.5", "W6X14", "W6X14.5", "W6X15", "W6X15.5",
    "W8X10", "W8X10.5", "W8X11", "W8X11.5", "W8X12", "W8X12.5", "W8X13",
    "W8X13.5", "W8X14", "W8X14.5", "W8X15", "W8X15.5", "W8X16", "W8X16.5",
    "W8X17", "W8X17.5", "W8X18", "W8X18.5", "W8X19", "W8X19.5", "W8X20",
    "W8X20.5", "W8X21", "W8X21.5", "W8X22", "W8X22.5", "W8X23", "W8X23.5",
    "W8X24", "W8X24.5", "W8X25",
)

_PROPERTIES = ("A", "d", "bf", "tw", "tf", "Ix", "Iy", "Sx", "Sy", "Zx", "Zy", "J")
_DIMENSIONS = ("d", "bf", "tw", "tf")


def parse_name(name: str) -> tuple[str, float]:
    """W8X21.5 -> ("W8", 21.5)"""
    series, _, weight = name.partition("X")
    return series, float(weight)


def _analytic(d: float, bf: float, tw: float, tf: float) -> dict[str, float]:
    """由外形尺寸算平直翼缘（不计圆角）的截面特性，单位与 AISC 原表一致。"""
    h = d - 2.0 * tf
    area = 2.0 * bf * tf + h * tw
    ix = 2.0 * (bf * tf**3 / 12.0 + bf * tf * ((d - tf) / 2.0) ** 2) + tw * h**3 / 12.0
    iy = 2.0 * (tf * bf**3 / 12.0) + h * tw**3 / 12.0
    zx = bf * tf * (d - tf) + tw * h**2 / 4.0
    zy = tf * bf**2 / 2.0 + h * tw**2 / 4.0
    return {
        "A": area,
        "d": d, "bf": bf, "tw": tw, "tf": tf,
        "Ix": ix, "Iy": iy,
        "Sx": ix / (d / 2.0), "Sy": iy / (bf / 2.0),
        "Zx": zx, "Zy": zy,
        "J": (2.0 * bf * tf**3 + h * tw**3) / 3.0,
    }


def _corrections(name: str) -> dict[str, float]:
    """真实型钢处的「AISC 值 / 解析值」修正系数。"""
    raw = AISC_W_SHAPES[name]
    plain = _analytic(raw["d"], raw["bf"], raw["tw"], raw["tf"])
    return {key: raw[key] / plain[key] for key in _PROPERTIES if plain[key]}


def _bracket(series: str, weight: float) -> tuple[str, str, float]:
    """找包围目标重量的两个真实型钢，以及目标在两者之间的位置。

    返回 (low, high, ratio)。ratio = 0 时用 low，1 时用 high。
    目标在两个型钢之间时 ratio 在 0 到 1 之间；超出范围时是外推。
    """
    known = sorted(
        (name for name in AISC_W_SHAPES if name.startswith(series + "X")),
        key=lambda item: parse_name(item)[1],
    )
    if len(known) < 2:
        raise ValueError(f"{series} 系列的真实型钢不足两个，没法插值。")
    weights = [parse_name(name)[1] for name in known]
    for index, name in enumerate(known):
        if weight == weights[index]:
            return name, name, 0.0
    if weight < weights[0]:
        low, high = known[0], known[1]
    elif weight > weights[-1]:
        low, high = known[-2], known[-1]
    else:
        for index in range(len(known) - 1):
            if weights[index] < weight < weights[index + 1]:
                low, high = known[index], known[index + 1]
                break
    span = parse_name(high)[1] - parse_name(low)[1]
    ratio = (weight - parse_name(low)[1]) / span
    return low, high, ratio


def _blend(low: dict[str, float], high: dict[str, float], ratio: float) -> dict[str, float]:
    return {key: low[key] + (high[key] - low[key]) * ratio for key in low}


def w_shape(name: str) -> dict[str, Any]:
    """一个 W 形截面的截面参数，单位统一为 mm、mm²、mm³、mm⁴、kg/m。

    真实存在的型钢得到 AISC 原值。其余型号按同系列插值或外推，并在
    aisc_source 里写明依据，在 rolled 里标明是不是轧制型钢。
    """
    series, weight = parse_name(name)
    low, high, ratio = _bracket(series, weight)
    if low == high:
        raw = dict(AISC_W_SHAPES[low])
        source = "AISC Shapes Database v15.0"
        rolled = True
    else:
        dims = _blend(
            {key: AISC_W_SHAPES[low][key] for key in _DIMENSIONS},
            {key: AISC_W_SHAPES[high][key] for key in _DIMENSIONS},
            ratio,
        )
        plain = _analytic(dims["d"], dims["bf"], dims["tw"], dims["tf"])
        fixes = _blend(_corrections(low), _corrections(high), ratio)
        raw = {key: plain[key] * fixes.get(key, 1.0) for key in _PROPERTIES}
        raw.update(dims)
        # 截面模量由修正后的惯性矩直接算，保证 I、S、r 互相自洽。
        raw["Sx"] = raw["Ix"] / (raw["d"] / 2.0)
        raw["Sy"] = raw["Iy"] / (raw["bf"] / 2.0)
        source = f"非轧制型钢，按 {low} 与 {high} 的外形尺寸推算（AISC Shapes Database v15.0）"
        rolled = False

    area = raw["A"] * INCH_MM**2
    depth = raw["d"] * INCH_MM
    flange_width = raw["bf"] * INCH_MM
    web = raw["tw"] * INCH_MM
    flange = raw["tf"] * INCH_MM
    ix = raw["Ix"] * INCH_MM**4
    iy = raw["Iy"] * INCH_MM**4
    sx = raw["Sx"] * INCH_MM**3
    sy = raw["Sy"] * INCH_MM**3
    zx = raw["Zx"] * INCH_MM**3
    zy = raw["Zy"] * INCH_MM**3
    torsion = raw["J"] * INCH_MM**4
    mass = area * 1e-6 * STEEL_DENSITY_KG_M3

    return {
        "name": name,
        "series": series,
        "weight_lb_per_ft": weight,
        "depth_mm": round(depth, 2),
        "flange_width_mm": round(flange_width, 2),
        "web_thickness_mm": round(web, 3),
        "flange_thickness_mm": round(flange, 3),
        "area_mm2": round(area, 2),
        "mass_kg_per_m": round(mass, 4),
        # 强轴绕腹板弯曲，弱轴绕翼缘弯曲。
        "I_mm4": round(ix, 1),
        "I_weak_mm4": round(iy, 1),
        "W_el_mm3": round(sx, 1),
        "W_el_weak_mm3": round(sy, 1),
        "W_pl_mm3": round(zx, 1),
        "W_pl_weak_mm3": round(zy, 1),
        "radius_of_gyration_mm": round(math.sqrt(ix / area), 3),
        "radius_of_gyration_weak_mm": round(math.sqrt(iy / area), 3),
        "torsion_constant_mm4": round(torsion, 1),
        # 抗扭截面模量取 J/(bf/2)，与 AISC 对 W 形钢的取法一致。
        "torsion_modulus_mm3": round(torsion / (flange_width / 2.0), 1),
        # 剪切面积。腹板抗剪面积 d·tw，翼缘抗剪面积按 5/3·bf·tf 取。
        "shear_area_mm2": round(depth * web, 2),
        "shear_area_weak_mm2": round(5.0 / 3.0 * flange_width * flange, 2),
        "rolled": rolled,
        "aisc_source": source,
    }
