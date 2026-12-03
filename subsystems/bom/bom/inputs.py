"""读 BOM 要用的输入。

BOM 只读成果目录里已有的文件，不自己算，也不改任何输入。
缺哪一份就报哪一份，缺了就指出缺哪一步，不编造没有的数据。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 成果目录里 BOM 要读的文件。
DESIGN_CASE = "design_case.json"
LINE_MODEL = "line_model.json"
SECTION = "section_design.json"

# 立柱和主梁在成果目录里的角色名。
ROLE_BEAM = "beam"
ROLE_COLUMN = "column"


class BomError(Exception):
    """输入不足以出 BOM 清单。"""


@dataclass(frozen=True)
class BomInputs:
    """一次 BOM 的全部输入。"""

    case: dict[str, Any]
    section: dict[str, Any]
    line_model: dict[str, Any] | None

    # ------------------------------------------------------------ 设计案例

    @property
    def site(self) -> dict[str, Any]:
        value = self.case.get("site")
        return value if isinstance(value, dict) else {}

    @property
    def geometry(self) -> dict[str, Any]:
        value = self.case.get("geometry")
        return value if isinstance(value, dict) else {}

    @property
    def materials(self) -> dict[str, Any]:
        value = self.case.get("materials")
        return value if isinstance(value, dict) else {}

    @property
    def project_name(self) -> str:
        value = self.site.get("project_name")
        return str(value).strip() if isinstance(value, str) else ""

    @property
    def corrosion_category(self) -> str:
        value = self.materials.get("corrosion_category")
        return str(value).strip() if isinstance(value, str) else ""

    # -------------------------------------------------------------- 选型

    @property
    def design_members(self) -> list[dict[str, Any]]:
        rows = self.section.get("members")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    @property
    def beam_material(self) -> str:
        value = self.section.get("material")
        return str(value).strip() if isinstance(value, str) else ""

    @property
    def column_material(self) -> str:
        value = self.section.get("column_material")
        return str(value).strip() if isinstance(value, str) else ""

    @property
    def across_flats(self) -> str:
        value = self.section.get("across_flats")
        return str(value).strip() if isinstance(value, str) else ""

    # -------------------------------------------------------------- 线模

    @property
    def columns(self) -> list[dict[str, Any]]:
        """线模里的立柱，按位置从起点排到终点。"""
        if self.line_model is None:
            return []
        rows = self.line_model.get("columns")
        if not isinstance(rows, list):
            return []
        usable = [item for item in rows if isinstance(item, dict) and _number(item.get("y_mm")) is not None]
        return sorted(usable, key=lambda item: float(item["y_mm"]))

    @property
    def beam_length_mm(self) -> float:
        """主梁总长。线模有就用线模的，没有就按立柱位置算。"""
        if self.line_model is not None:
            value = _number(self.line_model.get("length_mm"))
            if value is not None:
                return value
        columns = self.columns
        if not columns:
            return 0.0
        return float(columns[-1]["y_mm"])


def load_inputs(results_dir: Path) -> BomInputs:
    """读成果目录里的 BOM 输入。

    缺设计案例或缺选型就不能出 BOM；缺线模只影响立柱种类的区分。
    """
    results_dir = Path(results_dir)
    case = _read(results_dir / DESIGN_CASE)
    if case is None:
        raise BomError(
            f"还没有 {DESIGN_CASE}。先从资料里提取设计参数，再出 BOM 清单。"
        )
    section = _read(results_dir / SECTION)
    if section is None:
        raise BomError(
            f"还没有 {SECTION}。先完成截面材质分析，再出 BOM 清单。"
        )
    if not isinstance(case, dict):
        raise BomError("设计案例读不出来。")
    if not isinstance(section, dict):
        raise BomError("截面选型结果读不出来。")
    members = section.get("members")
    if not isinstance(members, list) or not members:
        raise BomError("截面选型结果里没有杆件，不能出 BOM 清单。")
    line_model = _read(results_dir / LINE_MODEL)
    if not isinstance(line_model, dict):
        line_model = None
    return BomInputs(case=case, section=section, line_model=line_model)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
