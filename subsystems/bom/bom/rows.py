"""把立柱和主梁整理成 BOM 清单的行。

只处理立柱和主梁这两类杆件：立柱按驱动/非驱动和截面分组，主梁按截面和长度分组。
清单里的重量和价格按模板里的算法算，别的材料原样保留。

模板上的算法：
- 单重 kg = 米重 × 长度 m
- 单价 = 单重 × 单价系数（立柱 6.8 元/kg，主梁 5.55 元/kg）
- 总重 kg = 单重 × 单数 × 1.005
- 总价 = 单价 × 单数 × 1.005
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bom.inputs import ROLE_BEAM, ROLE_COLUMN, BomInputs

# 线模里立柱的两种。
KIND_DRIVE = "drive"
KIND_PLAIN = "plain"

# 清单里的名称。模板上驱动立柱和非驱动立柱分开列。
NAME_DRIVE = "驱动立柱 Drive Post"
NAME_PLAIN = "非驱动立柱Non-Drive Post {index}"
NAME_BEAM = "Torque Tube{index}"

# 单位。
UNIT = "件\nPCS"

# 表面处理。模板上立柱是热镀锌，主梁是锌铝镁。
SURFACE_HDG = "热镀锌平均≥85μm"
SURFACE_ZAM = "锌铝镁镀层≥275g/m2"

# 大气腐蚀等级和表面处理的对应关系。C1 到 C3 用热镀锌，C4、C5 用锌铝镁。
_HDG_CATEGORIES = ("C1", "C2", "C3")
_ZAM_CATEGORIES = ("C4", "C5")


@dataclass(frozen=True)
class Prices:
    """算单价和总价用的几个系数。都是从模板上读出来的。"""

    # 每公斤的单价（元/kg）。
    post_rate: float = 6.8
    beam_rate: float = 5.55
    # 总重和总价里那个 1.005 的系数。
    markup: float = 1.005


@dataclass(frozen=True)
class BomRow:
    """清单里的一行。"""

    name: str
    spec: str
    length_mm: float
    qty: int
    mass_per_m: float
    unit_weight: float
    total_weight: float
    unit_price: float
    total_price: float
    material: str
    surface: str
    unit: str = UNIT
    remark: str = ""


@dataclass
class BomRows:
    """立柱行和主梁行。"""

    posts: list[BomRow] = field(default_factory=list)
    beams: list[BomRow] = field(default_factory=list)

    @property
    def all(self) -> list[BomRow]:
        return [*self.posts, *self.beams]


def build_rows(inputs: BomInputs, prices: Prices | None = None) -> BomRows:
    """按成果目录里的数据整理出立柱和主梁的清单行。"""
    prices = prices or Prices()
    members = inputs.design_members
    kinds = _column_kinds(inputs)

    post_groups = _group(
        [item for item in members if str(item.get("role")) == ROLE_COLUMN],
        lambda item: (
            kinds.get(_member_index(item), KIND_PLAIN),
            str(item.get("section") or ""),
            _length_mm(item),
        ),
    )
    beam_groups = _group(
        [item for item in members if str(item.get("role")) == ROLE_BEAM],
        lambda item: (str(item.get("section") or ""), _length_mm(item)),
    )

    return BomRows(
        posts=_post_rows(post_groups, inputs, prices),
        beams=_beam_rows(beam_groups, inputs, prices),
    )


def _post_rows(
    groups: list[tuple[Any, list[dict[str, Any]]]],
    inputs: BomInputs,
    prices: Prices,
) -> list[BomRow]:
    """立柱行。驱动立柱在前，非驱动立柱在后，各自带编号。"""
    drive = [item for item in groups if item[0][0] == KIND_DRIVE]
    plain = [item for item in groups if item[0][0] != KIND_DRIVE]
    surface = _surface(inputs, SURFACE_HDG)
    material = inputs.column_material
    rows: list[BomRow] = []
    for index, (key, items) in enumerate(drive, start=1):
        name = NAME_DRIVE if index == 1 else f"{NAME_DRIVE}{index}"
        rows.append(
            _row(
                name,
                key[1],
                key[2],
                items,
                material,
                surface,
                prices.post_rate,
                prices.markup,
            )
        )
    for index, (key, items) in enumerate(plain, start=1):
        rows.append(
            _row(
                NAME_PLAIN.format(index=index),
                key[1],
                key[2],
                items,
                material,
                surface,
                prices.post_rate,
                prices.markup,
            )
        )
    return rows


def _beam_rows(
    groups: list[tuple[Any, list[dict[str, Any]]]],
    inputs: BomInputs,
    prices: Prices,
) -> list[BomRow]:
    """主梁行。模板上叫 Torque Tube。"""
    surface = _surface(inputs, SURFACE_ZAM)
    material = inputs.beam_material
    rows: list[BomRow] = []
    for index, (key, items) in enumerate(groups, start=1):
        rows.append(
            _row(
                NAME_BEAM.format(index=index),
                key[0],
                key[1],
                items,
                material,
                surface,
                prices.beam_rate,
                prices.markup,
            )
        )
    return rows


def _row(
    name: str,
    spec: str,
    length_mm: float,
    items: list[dict[str, Any]],
    material: str,
    surface: str,
    rate: float,
    markup: float,
) -> BomRow:
    """算一行。重量和单价的算法和模板上的一致。"""
    qty = len(items)
    mass_per_m = _mass_per_m(items)
    length_m = length_mm / 1000.0
    unit_weight = mass_per_m * length_m
    unit_price = unit_weight * rate
    return BomRow(
        name=name,
        spec=spec,
        length_mm=length_mm,
        qty=qty,
        mass_per_m=mass_per_m,
        unit_weight=unit_weight,
        total_weight=qty * unit_weight * markup,
        unit_price=unit_price,
        total_price=qty * unit_price * markup,
        material=material,
        surface=surface,
    )


def _group(items: list[dict[str, Any]], key_of) -> list[tuple[Any, list[dict[str, Any]]]]:
    """按 key 分组，组按第一次出现的顺序排。"""
    order: list[Any] = []
    buckets: dict[Any, list[dict[str, Any]]] = {}
    for item in items:
        key = key_of(item)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(item)
    return [(key, buckets[key]) for key in order]


def _column_kinds(inputs: BomInputs) -> dict[int, str]:
    """立柱编号和驱动/非驱动的对应关系。

    线模里的立柱按位置从起点排到终点，SAP2000 里的 C1、C2 也是这个顺序，
    所以第几根就是第几个编号。
    """
    kinds: dict[int, str] = {}
    for index, column in enumerate(inputs.columns, start=1):
        kind = str(column.get("kind") or "").strip().lower()
        kinds[index] = KIND_DRIVE if kind == KIND_DRIVE else KIND_PLAIN
    return kinds


def _member_index(item: dict[str, Any]) -> int:
    """从 C3 这样的编号里取出 3。取不出就按 0 算，不是驱动立柱。"""
    name = str(item.get("id") or "")
    digits = "".join(char for char in name if char.isdigit())
    return int(digits) if digits else 0


def _length_mm(item: dict[str, Any]) -> float:
    """杆件长度，换成 mm。"""
    try:
        return round(float(item.get("length_m")) * 1000.0)
    except (TypeError, ValueError):
        return 0.0


def _mass_per_m(items: list[dict[str, Any]]) -> float:
    """单米重。同一组里取一样的，取不到就用 0。"""
    for item in items:
        try:
            return float(item.get("mass_kg_per_m"))
        except (TypeError, ValueError):
            continue
    return 0.0


def _surface(inputs: BomInputs, fallback: str) -> str:
    """表面处理。按大气腐蚀等级定，定不下来就用模板上的。"""
    category = inputs.corrosion_category.upper()
    if category in _HDG_CATEGORIES:
        return SURFACE_HDG
    if category in _ZAM_CATEGORIES:
        return SURFACE_ZAM
    return fallback
