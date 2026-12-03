"""读计算书要用的输入。

计算书只读成果目录里已有的文件，不自己算，也不改任何输入。
缺哪一份就报哪一份，报告里不编造没有的数据。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 成果目录里计算书要读的文件。
DESIGN_CASE = "design_case.json"
LOADS = "loads.json"
ANALYSIS = "analysis_result.json"
SECTION = "section_design.json"
LINE_MODEL = "line_model.json"


class ReportError(Exception):
    """输入不足以出计算书。"""


@dataclass(frozen=True)
class ReportInputs:
    """一次计算书的全部输入。"""

    case: dict[str, Any]
    loads: dict[str, Any]
    analysis: dict[str, Any]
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
    def revision(self) -> str:
        return str(self.case.get("revision") or "").strip()

    @property
    def design_code(self) -> str:
        code = self.site.get("design_code") or self.case.get("code_pack")
        return str(code).strip() if isinstance(code, str) else ""

    # -------------------------------------------------------------- 荷载

    @property
    def load_cases(self) -> list[dict[str, Any]]:
        rows = self.loads.get("cases")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    @property
    def area_loads(self) -> list[dict[str, Any]]:
        """组件面上的荷载，面荷载。"""
        return [item for item in self.load_cases if _is_area(item)]

    @property
    def line_loads(self) -> list[dict[str, Any]]:
        """主梁线荷载。"""
        return [item for item in self.load_cases if item.get("target") == "beam"]

    @property
    def combinations(self) -> list[dict[str, Any]]:
        rows = self.loads.get("combinations")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    @property
    def trace(self) -> list[dict[str, Any]]:
        rows = self.loads.get("trace")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    def trace_of(self, formula_id: str) -> list[dict[str, Any]]:
        return [item for item in self.trace if str(item.get("formula_id")) == formula_id]

    # -------------------------------------------------------------- 内力

    @property
    def members(self) -> list[dict[str, Any]]:
        rows = self.analysis.get("members")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    @property
    def check_status(self) -> str:
        return str(self.analysis.get("check_status") or "not_checked")

    # -------------------------------------------------------------- 选型

    @property
    def design_members(self) -> list[dict[str, Any]]:
        rows = self.section.get("members")
        return [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []

    def design_member(self, member_id: str) -> dict[str, Any]:
        for item in self.design_members:
            if str(item.get("id")) == member_id:
                return item
        return {}


def load_inputs(results_dir: Path) -> ReportInputs:
    """读成果目录里的计算书输入。

    缺荷载、内力或选型就不能出计算书；缺线模只影响布置那一节，用几何参数顶上。
    """
    results_dir = Path(results_dir)
    case = _read(results_dir / DESIGN_CASE)
    if case is None:
        raise ReportError(
            f"还没有 {DESIGN_CASE}。先提取设计参数，再出计算书。"
        )
    loads = _read(results_dir / LOADS)
    if loads is None:
        raise ReportError(f"还没有 {LOADS}。先计算荷载，再出计算书。")
    analysis = _read(results_dir / ANALYSIS)
    if analysis is None:
        raise ReportError(f"还没有 {ANALYSIS}。先做力学分析，再出计算书。")
    section = _read(results_dir / SECTION)
    if section is None:
        raise ReportError(f"还没有 {SECTION}。先完成截面材质分析，再出计算书。")
    if not isinstance(case, dict) or not isinstance(loads, dict):
        raise ReportError("计算书输入读不出来。")
    if not isinstance(analysis, dict) or not isinstance(section, dict):
        raise ReportError("计算书输入读不出来。")
    line_model = _read(results_dir / LINE_MODEL)
    if not isinstance(line_model, dict):
        line_model = None
    return ReportInputs(
        case=case,
        loads=loads,
        analysis=analysis,
        section=section,
        line_model=line_model,
    )


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _is_area(item: dict[str, Any]) -> bool:
    """面荷载是作用在组件面上的，单位 kN/m²。"""
    return str(item.get("unit") or "") in {"kN/m2", "kN/m²"}
