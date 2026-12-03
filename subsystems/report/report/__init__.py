"""结构计算书子系统。

只读成果目录里的四份合同文件，按光伏支架结构计算书的通用格式编排成 Word 文档：

- design_case.json     设计输入
- loads.json           荷载工况、组合和计算过程
- analysis_result.json SAP2000 读回的控制内力
- section_design.json  截面选型和验算说明

产出一份《结构计算书》.docx。这个子系统不自己算，也不改任何输入文件。
"""

from __future__ import annotations

from report.inputs import ReportError, ReportInputs, load_inputs
from report.chapters import build_document
from report.docx import write_docx

__all__ = [
    "ReportError",
    "ReportInputs",
    "load_inputs",
    "build_document",
    "write_docx",
]
