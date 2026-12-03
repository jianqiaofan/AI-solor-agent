"""把 BOM 清单另外存一份 JSON。

Excel 是给人看的，JSON 是给流程判定和后续程序看的：
流程图看有没有 BOM 清单，看的是成果目录里的 bom.json。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from bom.inputs import BomInputs
from bom.rows import BomRow, BomRows

DEFAULT_NAME = "bom.json"


def build_document(rows: BomRows, inputs: BomInputs | None = None) -> dict[str, Any]:
    """把清单行整理成一份 JSON 文档。"""
    posts = [_row_dict(item) for item in rows.posts]
    beams = [_row_dict(item) for item in rows.beams]
    document: dict[str, Any] = {
        "kind": "bom",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "posts": posts,
        "beams": beams,
        "totals": _totals(rows),
    }
    if inputs is not None:
        project = inputs.project_name
        if project:
            document["project_name"] = project
        material = inputs.column_material
        if material:
            document["column_material"] = material
        material = inputs.beam_material
        if material:
            document["beam_material"] = material
    return document


def write_json(document: dict[str, Any], target: Path) -> Path:
    """写出 JSON 文件。"""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


def _row_dict(row: BomRow) -> dict[str, Any]:
    return {
        "name": row.name,
        "spec": row.spec,
        "length_mm": row.length_mm,
        "qty": row.qty,
        "mass_kg_per_m": row.mass_per_m,
        "unit_weight_kg": row.unit_weight,
        "total_weight_kg": row.total_weight,
        "unit_price": row.unit_price,
        "total_price": row.total_price,
        "material": row.material,
        "surface": row.surface,
        "unit": row.unit,
    }


def _totals(rows: BomRows) -> dict[str, Any]:
    """整张清单的合计。"""
    all_rows = rows.all
    return {
        "post_count": sum(row.qty for row in rows.posts),
        "beam_count": sum(row.qty for row in rows.beams),
        "post_weight_kg": sum(row.total_weight for row in rows.posts),
        "beam_weight_kg": sum(row.total_weight for row in rows.beams),
        "total_weight_kg": sum(row.total_weight for row in all_rows),
        "total_price": sum(row.total_price for row in all_rows),
    }
