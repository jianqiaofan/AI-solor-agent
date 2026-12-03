"""本机配置。

AutoCAD 装在哪写在仓库根目录的 machine.local.json，不提交。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "machine.local.json"


def autocad_executable() -> Path | None:
    """machine.local.json 里记的 acad.exe。没配或配错了就返回 None。"""
    if not CONFIG.is_file():
        return None
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    block = data.get("autocad") if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return None
    raw = str(block.get("executable") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_file() else None
