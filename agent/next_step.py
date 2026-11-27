"""按项目当前已有的成果，给出下一步该做什么。

每做完一步就把下一步做成一个按钮，挂在刚那条助手回复下面。
设计规范定不下来时，给出两个规范让用户选。
用户不点按钮、直接说话也一样能往下走。
"""

from __future__ import annotations

import json
from pathlib import Path

EXTRACT = "extract"
LOADS = "loads"
LOADS_ASCE = "loads_asce"
LOADS_EURO = "loads_euro"
CHOOSE_CODE = "choose_code"
LINE = "line"
SAP = "sap"

ASCE = "USA(ASCE7-16)"
EURO = "Europe(Eurocode 1991-4)"

# 每一步可以给一个按钮，也可以给几个按钮让用户挑。
_OPTIONS: dict[str, dict[str, str]] = {
    EXTRACT: {
        "action": EXTRACT,
        "label": "我已上传设计资料，请开始提取设计参数",
        "text": "从资料提取设计参数",
    },
    LOADS: {
        "action": LOADS,
        "label": "请开始计算风荷载和雪荷载",
        "text": "计算荷载",
    },
    LOADS_ASCE: {
        "action": LOADS_ASCE,
        "label": f"按{ASCE} 计算",
        "text": f"按 {ASCE} 计算荷载",
    },
    LOADS_EURO: {
        "action": LOADS_EURO,
        "label": f"按{EURO}计算",
        "text": f"按 {EURO} 计算荷载",
    },
    LINE: {
        "action": LINE,
        "label": "请开始设计支架，布置主梁和立柱",
        "text": "设计支架",
    },
    SAP: {
        "action": SAP,
        "label": "请调用 SAP2000 进行力学计算",
        "text": "调用 SAP2000",
    },
}


def options(action: str) -> list[dict[str, str]]:
    """这一步给用户看哪些按钮。"""
    if action == CHOOSE_CODE:
        return [_choice(_OPTIONS[LOADS_ASCE]), _choice(_OPTIONS[LOADS_EURO])]
    spec = _OPTIONS.get(action)
    return [_choice(spec)] if spec else []


def _choice(spec: dict[str, str]) -> dict[str, str]:
    """统一成 next_action / next_label / next_text 三个字段。"""
    return {
        "next_action": spec["action"],
        "next_label": spec["label"],
        "next_text": spec["text"],
    }


def label(action: str) -> str:
    """按钮上显示的话。"""
    spec = _OPTIONS.get(action)
    if spec:
        return spec["label"]
    choices = options(action)
    return choices[0]["next_label"] if choices else ""


def text(action: str) -> str:
    """点了按钮以后发给助手的话。"""
    spec = _OPTIONS.get(action)
    if spec:
        return spec["text"]
    choices = options(action)
    return choices[0]["next_text"] if choices else ""


def next_action(results_dir: Path) -> str:
    """看成果目录里已经有什么，给出下一步。"""
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return EXTRACT
    if not _has_loads(results_dir):
        # 规范定不下来时，先让用户挑一个。
        if _design_code(results_dir) not in (ASCE, EURO):
            return CHOOSE_CODE
        return LOADS
    if not (results_dir / "line_model.json").is_file():
        return LINE
    return SAP


def _design_code(results_dir: Path) -> str | None:
    """设计案例里的设计规范。"""
    path = results_dir / "design_case.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    site = data.get("site") if isinstance(data.get("site"), dict) else {}
    code = site.get("design_code") or data.get("code_pack")
    if isinstance(code, str) and code.strip():
        return code.strip()
    return None


def _has_loads(results_dir: Path) -> bool:
    """荷载算完才算数。写了一半的 loads.json 不算。"""
    path = results_dir / "loads.json"
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    return bool(data.get("cases"))
