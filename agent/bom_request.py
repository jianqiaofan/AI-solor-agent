"""生成 BOM 清单。

清单只读成果目录里已有的设计案例、线模和截面选型，缺哪一步就指出缺哪一步。
清单里的立柱和主梁按本项目的实际数据填进去，其余材料保持模板原样。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from agent.activity import BOM_RUNNING, report_activity
from agent.intent import BOM, SHOW_PARAMS
from agent.settings import ROOT

# 清单的文件名。已有同名文件时覆盖。
XLSX_NAME = "BOM清单.xlsx"
JSON_NAME = "bom.json"

# BOM 子系统的位置。
_BOM_PACKAGE = ROOT / "subsystems" / "bom"

# 「出 BOM 清单」这类说法。
_WANTS_BOM = re.compile(
    r"BOM\s*清单|BOM表|BOM表清单|bom\s*list|物料清单|材料清单|材料表|工程量清单|配料清单",
    re.IGNORECASE,
)
# 问的是概念，不是要文件。
_ASKS_MEANING = re.compile(
    r"(什么是|啥是|何谓|含义|意思).{0,12}(BOM|物料清单|材料清单|材料表|工程量清单)"
    r"|(BOM|物料清单|材料清单|材料表|工程量清单).{0,12}(是什么|什么意思|含义)",
    re.IGNORECASE,
)


def wants_bom(text: str) -> bool:
    """这句话是要一份 BOM 清单。"""
    if _ASKS_MEANING.search(text):
        return False
    return _WANTS_BOM.search(text) is not None


def resolve_bom_intent(intent: str, text: str, messages: list[dict]) -> str:
    """点名 BOM 清单时进入清单这一步。

    清单和计算书是两件事，话里点名了清单就按清单走，
    哪怕分类器把它认成了计算书。
    """
    if wants_bom(text):
        return BOM
    if intent == SHOW_PARAMS:
        return intent
    return intent


def answer_bom_request(
    project_name: str,
    path: Path | None = None,
) -> tuple[str, bool]:
    """生成 BOM 清单。返回 (说明, 是否写出了文件)。"""
    relative = _relative(project_name)
    if path is None:
        return f"还没有 {relative}。没有生成 BOM 清单。", False
    missing = _missing_dependency()
    if missing:
        return (
            f"BOM 清单没有生成。缺少 {missing} 这个依赖，"
            "装上之后重新生成一次就行。"
        ), False
    results_dir = path.parent
    report_activity(BOM_RUNNING)
    try:
        inputs = load_inputs(results_dir)
    except BomError as exc:
        return f"还没有生成 BOM 清单。{exc}", False
    except Exception as exc:  # noqa: BLE001  输入层的异常都要报给人看
        return f"还没有生成 BOM 清单。{exc}", False
    try:
        rows = build_rows(inputs)
    except Exception as exc:  # noqa: BLE001
        return f"BOM 清单没有整理出来。{exc}", False
    try:
        build_workbook(rows.all, results_dir / XLSX_NAME)
        write_json(build_document(rows, inputs), results_dir / JSON_NAME)
    except OSError as exc:
        return f"BOM 清单没有写成。{exc}", False
    except Exception as exc:  # noqa: BLE001  表格层的异常都要报给人看
        return f"BOM 清单没有写成。{exc}", False
    return _summary(rows, relative), True


def _missing_dependency() -> str:
    """清单要用的第三方库是不是没装。缺了就说缺哪个。

    Excel 那一步靠 openpyxl，导入失败在这里就说清楚，
    别把 ModuleNotFoundError 甩给用户看。
    """
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return "openpyxl"
    return ""


def _summary(rows: Any, relative: str) -> str:
    posts = sum(row.qty for row in rows.posts)
    beams = sum(row.qty for row in rows.beams)
    weight = sum(row.total_weight for row in rows.all)
    price = sum(row.total_price for row in rows.all)
    lines = [f"已生成 BOM 清单：{relative}。"]
    lines.append(
        f"清单里的立柱和主梁按本项目实际数据填入，"
        f"立柱 {posts} 件、主梁 {beams} 件，"
        f"合计 {len(rows.posts) + len(rows.beams)} 个品种。"
    )
    lines.append(f"立柱和主梁合计总重 {weight:.1f} kg，总价 {price:.2f} 元。")
    lines.append("檩条、连接件、紧固件和电气机械件保持模板原样，没有改动。")
    lines.append(f"另外在成果目录里写了一份 {JSON_NAME}，流程图看的是它。")
    return "\n".join(lines)


def _relative(project_name: str) -> str:
    if project_name:
        return f"projects/{project_name}/成果/{XLSX_NAME}"
    return XLSX_NAME


# ------------------------------------------------------- 子系统的导入与转发


def _ensure_bom_path() -> None:
    package_root = str(_BOM_PACKAGE)
    if package_root not in sys.path:
        sys.path.insert(0, package_root)


def load_inputs(results_dir: Path):
    _ensure_bom_path()
    from bom.inputs import load_inputs as loader

    return loader(results_dir)


def build_rows(inputs: Any):
    _ensure_bom_path()
    from bom.rows import build_rows as builder

    return builder(inputs)


def build_workbook(rows: list, target: Path):
    _ensure_bom_path()
    from bom.excel import build_workbook as writer

    return writer(rows, target)


def build_document(rows: Any, inputs: Any):
    _ensure_bom_path()
    from bom.json_out import build_document as builder

    return builder(rows, inputs)


def write_json(document: dict[str, Any], target: Path):
    _ensure_bom_path()
    from bom.json_out import write_json as writer

    return writer(document, target)


try:
    _ensure_bom_path()
    from bom.inputs import BomError
except Exception:  # noqa: BLE001  子系统不在时也要能导入本模块
    class BomError(Exception):  # type: ignore[no-redef]
        """子系统不可用时的占位。"""
