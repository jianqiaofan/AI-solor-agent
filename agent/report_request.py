"""生成结构计算书。

计算书只读成果目录里已有的合同文件，缺哪一步就指出缺哪一步，不自己算。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from agent.activity import REPORT_RUNNING, report_activity
from agent.intent import REPORT, SAP, SHOW_PARAMS
from agent.settings import ROOT

# 计算书的文件名。已有同名文件时覆盖。
REPORT_NAME = "计算书.docx"

# 报告子系统的位置。
_REPORT_PACKAGE = ROOT / "subsystems" / "report"

# 「出计算书」这类说法。
_WANTS_REPORT = re.compile(
    r"计算书|结构计算书|计算报告|结构报告|设计计算书|计算说明书",
    re.IGNORECASE,
)
# 明确说要重新出。
_REDO = re.compile(r"重新|再出|更新|重做", re.IGNORECASE)
# 问的是概念，不是要文件。
_ASKS_MEANING = re.compile(
    r"(什么是|啥是|何谓|含义|意思).{0,12}(计算书|结构计算书)"
    r"|(计算书|结构计算书).{0,12}(是什么|什么意思|含义)",
    re.IGNORECASE,
)
# 顺带把力学计算也要了的说法。只有明确点名 SAP2000、内力、应力比，
# 或者明说要先算再出，才走 SAP2000 流程。
# 「结构计算书」里的「结构计算」不算，那是计算书自己。
_WANTS_SAP = re.compile(r"SAP\s*2000|算内力|计算内力|力学计算|结构计算[^书报]", re.IGNORECASE)
# 明说要先算再出。
_SAP_FIRST = re.compile(
    r"先.{0,6}(算|计算|力学|SAP).{0,10}再.{0,8}(出|生成|做).{0,6}计算书"
    r"|(调用|运行|用).{0,8}SAP\s*2000.{0,10}(然后|再|之后).{0,8}(出|生成|做).{0,6}计算书",
    re.IGNORECASE,
)
# 只要计算书，不要顺带算内力。
_REPORT_ONLY = re.compile(r"计算书|计算报告", re.IGNORECASE)


def wants_report(text: str) -> bool:
    """这句话是要一份计算书。"""
    if _ASKS_MEANING.search(text):
        return False
    return _WANTS_REPORT.search(text) is not None


def resolve_report_intent(intent: str, text: str, messages: list[dict]) -> str:
    """点名计算书时进入计算书这一步。

    明确说了要先算再出计算书的，仍走 SAP2000 流程，计算书在力学结果出来后再说。
    """
    if intent == SHOW_PARAMS:
        return intent
    if wants_report(text):
        if _SAP_FIRST.search(text) or (
            _WANTS_SAP.search(text) and not _REPORT_ONLY.search(text)
        ):
            # 「调用 SAP2000 然后出计算书」这种，先做力学计算。
            return SAP
        return REPORT
    return intent


def answer_report_request(
    project_name: str,
    path: Path | None = None,
) -> tuple[str, bool]:
    """生成计算书。返回 (说明, 是否写出了文件)。"""
    relative = _relative(project_name)
    if path is None:
        return f"还没有 {relative}。没有生成计算书。", False
    results_dir = path.parent
    report_activity(REPORT_RUNNING)
    try:
        inputs = load_inputs(results_dir)
    except ReportError as exc:
        return f"还没有生成计算书。{exc}", False
    blocks = build_document(inputs)
    target = results_dir / REPORT_NAME
    try:
        write_docx(blocks, target)
    except OSError as exc:
        return f"计算书没有写成。{exc}", False
    except Exception as exc:  # noqa: BLE001  排版层的异常都要报给人看
        return f"计算书没有写成。{exc}", False
    return _summary(inputs, target, relative), True


def _summary(inputs: Any, target: Path, relative: str) -> str:
    worst = _worst_ratio(inputs)
    lines = [f"已生成结构计算书：{relative}。"]
    lines.append(
        "计算书按光伏支架结构计算书的常用格式编排，"
        "包含设计依据、项目概况、结构布置、材料与截面、荷载计算、荷载组合、"
        "计算模型、内力计算、强度验算和结论十一部分。"
    )
    lines.append("内容全部取自本项目成果目录里的设计案例、荷载、分析结果和截面选型，没有另算。")
    if worst is not None:
        verdict = "设计合格" if inputs.check_status == "passed" else "设计不合格"
        lines.append(f"计算书里的结论是最大应力比 {worst:.3f}，{verdict}。")
    total = inputs.section.get("total_mass_kg")
    if total is not None:
        lines.append(f"钢构件总重（不含连接件）{float(total):.1f} kg。")
    lines.append("目录在 Word 里打开后按 Ctrl+A 再按 F9 更新。")
    return "\n".join(lines)


def _worst_ratio(inputs: Any) -> float | None:
    best: float | None = None
    for source in (inputs.design_members, inputs.members):
        for member in source:
            try:
                value = float(member.get("ratio"))
            except (TypeError, ValueError):
                continue
            if value < 0:
                continue
            if best is None or value > best:
                best = value
    return best


def _relative(project_name: str) -> str:
    if project_name:
        return f"projects/{project_name}/成果/{REPORT_NAME}"
    return REPORT_NAME


# ------------------------------------------------------- 子系统的导入与转发


def _ensure_report_path() -> None:
    package_root = str(_REPORT_PACKAGE)
    if package_root not in sys.path:
        sys.path.insert(0, package_root)


def load_inputs(results_dir: Path):
    _ensure_report_path()
    from report.inputs import ReportError, load_inputs as loader

    return loader(results_dir)


def build_document(inputs: Any):
    _ensure_report_path()
    from report.chapters import build_document as builder

    return builder(inputs)


def write_docx(blocks: list[dict[str, Any]], target: Path) -> Path:
    _ensure_report_path()
    from report.docx import write_docx as writer

    return writer(blocks, target)


try:
    _ensure_report_path()
    from report.inputs import ReportError
except Exception:  # noqa: BLE001  子系统不在时也要能导入本模块
    class ReportError(Exception):  # type: ignore[no-redef]
        """子系统不可用时的占位。"""
