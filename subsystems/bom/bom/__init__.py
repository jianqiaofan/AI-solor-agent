"""BOM 清单子系统。

只读成果目录里已有的设计案例、线模和截面选型，按模板生成 BOM 清单。
"""

from __future__ import annotations

from bom.cli import DEFAULT_NAME, generate, main
from bom.excel import TEMPLATE, build_workbook
from bom.inputs import BomError, BomInputs, load_inputs
from bom.json_out import build_document, write_json
from bom.rows import BomRow, BomRows, Prices, build_rows

__all__ = [
    "BomError",
    "BomInputs",
    "BomRow",
    "BomRows",
    "DEFAULT_NAME",
    "Prices",
    "TEMPLATE",
    "build_document",
    "build_rows",
    "build_workbook",
    "generate",
    "load_inputs",
    "main",
    "write_json",
]
