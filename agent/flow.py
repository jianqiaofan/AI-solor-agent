"""设计流程的九个节点，以及每个节点现在是什么状态。

状态不另外记账，全从成果目录里已有的产物推出来：
产物在、内容对得上，就算完成；内容对不上、或者上游变了，就退回未完成。

这样用户只是点错一下、什么也没改，后面的状态就不会变。

界面上分成两块：前 6 步是一条居中的步骤条，后 3 步是三个并行的按钮。
按钮只有第 6 步做完才能点。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 节点的状态。进行中由页面上报，不在这里判断。
DONE = "done"
TODO = "todo"

# 节点的形状。1 到 6 是步骤条上的圆形节点，7 到 9 是并行的直角长方形按钮。
CIRCLE = "circle"
RECT = "rect"

# 节点的定义：编号、名字、形状、点了以后填进输入框的那句话。
# 顺序就是流程顺序，前 6 个串行，后 3 个并行。
NODES: list[dict[str, str]] = [
    {"id": "upload", "label": "上传提资", "shape": CIRCLE, "prompt": ""},
    {"id": "extract", "label": "提取设计参数", "shape": CIRCLE, "prompt": "从资料提取设计参数"},
    {"id": "loads", "label": "计算荷载", "shape": CIRCLE, "prompt": "计算荷载"},
    {"id": "layout", "label": "立柱布局设计", "shape": CIRCLE, "prompt": "设计支架"},
    {"id": "analysis", "label": "力学分析", "shape": CIRCLE, "prompt": "调用 SAP2000"},
    {"id": "section", "label": "截面材质分析", "shape": CIRCLE, "prompt": "重新选择截面"},
    {"id": "bom", "label": "BOM清单", "shape": RECT, "prompt": "生成 BOM 清单"},
    {"id": "drawing", "label": "生成图纸", "shape": RECT, "prompt": "生成 CAD 图纸"},
    {"id": "report", "label": "生成计算书", "shape": RECT, "prompt": "生成计算书"},
]

# 步骤条上的那六个，顺序串行。
CHAIN: tuple[str, ...] = ("upload", "extract", "loads", "layout", "analysis", "section")

# 并行的那三个，从截面材质分析分出去，做成按钮。
PARALLEL = ("bom", "drawing", "report")

# 按钮要用到第 6 步做完才放开。
UNLOCK_BY = "section"

# 计算书可能用别的名字。
_REPORT_NAMES = ("计算书.docx", "计算书.doc", "计算报告.docx")


def flow_state(results_dir: Path, materials_dir: Path | None = None) -> dict[str, Any]:
    """这个项目的设计流程现在到哪一步了。

    results_dir 是成果目录，materials_dir 是资料目录。
    """
    done = _done_map(results_dir, materials_dir)
    nodes = []
    for spec in NODES:
        nodes.append(
            {
                "id": spec["id"],
                "label": spec["label"],
                "shape": spec["shape"],
                "prompt": spec["prompt"],
                "state": DONE if done.get(spec["id"]) else TODO,
            }
        )
    current = _current(done)
    return {
        "nodes": nodes,
        "edges": _edges(),
        "chain": list(CHAIN),
        "parallel": list(PARALLEL),
        # 第 6 步做完，那三个并行的按钮才放开。
        "unlocked": bool(done.get(UNLOCK_BY)),
        "current": current,
        "hint": _hint(current),
    }


def _done_map(results_dir: Path, materials_dir: Path | None) -> dict[str, bool]:
    """每个节点是不是已经做完。"""
    case = _read_json(results_dir / "design_case.json")
    line_path = results_dir / "line_model.json"
    analysis_path = results_dir / "analysis_result.json"

    layout_ready = _layout_ready(results_dir)
    # 线模和当前几何对不上，说明设计案例改过，线模已经过期。
    layout_stale = layout_ready and not _line_current(case, line_path)

    analysis_ready = _analysis_ready(results_dir)
    analysis_stale = False
    if analysis_ready:
        # 线模变了，或者荷载比结果新，内力就不作数了。
        if layout_stale:
            analysis_stale = True
        elif _loads_newer(results_dir, analysis_path):
            analysis_stale = True

    section_ready = _section_ready(results_dir)
    section_stale = False
    if section_ready:
        design = _read_json(results_dir / "section_design.json")
        # 材质改了，或者主梁截面高改了，选型就不作数了。
        if analysis_stale:
            section_stale = True
        elif _materials_changed(case, design):
            section_stale = True
        elif _across_flats_changed(results_dir, design):
            section_stale = True

    return {
        # 提过资，或者已经提取出设计案例，都算第一步做完了。
        # 用户把资料删了，但参数已经提出来，这一步还是做过的。
        "upload": _has_materials(materials_dir) or isinstance(case, dict),
        "extract": isinstance(case, dict),
        "loads": _loads_ready(results_dir),
        "layout": layout_ready and not layout_stale,
        "analysis": analysis_ready and not analysis_stale,
        "section": section_ready and not section_stale,
        "bom": _bom_ready(results_dir) and not section_stale,
        "drawing": _drawing_ready(results_dir) and not section_stale and not _drawing_stale(results_dir),
        "report": _report_ready(results_dir) and not section_stale,
    }


def _current(done: dict[str, bool]) -> str | None:
    """现在该做哪一步。前 6 步串行，后 3 步并行，都做完了就没有下一步。"""
    for spec in NODES:
        if spec["id"] in PARALLEL:
            continue
        if not done.get(spec["id"]):
            return spec["id"]
    for node_id in PARALLEL:
        if not done.get(node_id):
            return node_id
    return None


def _hint(current: str | None) -> str:
    if not current:
        return "全部完成。"
    for spec in NODES:
        if spec["id"] == current:
            return "下一步：" + spec["label"]
    return ""


def _edges() -> list[list[str]]:
    """节点之间的连线。串行的按顺序连，并行的三个从截面材质分析分出去。"""
    chain = [spec["id"] for spec in NODES if spec["id"] not in PARALLEL]
    edges = [[left, right] for left, right in zip(chain, chain[1:])]
    for node_id in PARALLEL:
        edges.append(["section", node_id])
    return edges


# ---------------------------------------------------------------- 产物判定


def _has_materials(materials_dir: Path | None) -> bool:
    """资料目录里有没有文件。"""
    if materials_dir is None or not materials_dir.is_dir():
        return False
    try:
        for item in materials_dir.rglob("*"):
            if item.is_file() and not item.name.startswith("~$"):
                return True
    except OSError:
        return False
    return False


def _loads_ready(results_dir: Path) -> bool:
    """荷载算完才算数。写了一半的 loads.json 不算。"""
    data = _read_json(results_dir / "loads.json")
    return isinstance(data, dict) and bool(data.get("cases"))


def _layout_ready(results_dir: Path) -> bool:
    """线模完整、没有未解决的问题才算数。"""
    data = _read_json(results_dir / "line_model.json")
    if not isinstance(data, dict) or data.get("kind") != "line_model":
        return False
    if data.get("issues"):
        return False
    beam = data.get("beam") if isinstance(data.get("beam"), dict) else {}
    columns = data.get("columns")
    return bool(beam.get("start") and beam.get("end") and isinstance(columns, list) and columns)


def _analysis_ready(results_dir: Path) -> bool:
    data = _read_json(results_dir / "analysis_result.json")
    if not isinstance(data, dict):
        return False
    members = data.get("members")
    return isinstance(members, list) and bool(members)


def _section_ready(results_dir: Path) -> bool:
    data = _read_json(results_dir / "section_design.json")
    if not isinstance(data, dict):
        return False
    members = data.get("members")
    return isinstance(members, list) and bool(members)


def _bom_ready(results_dir: Path) -> bool:
    return (results_dir / "bom.json").is_file()


def _drawing_ready(results_dir: Path) -> bool:
    return (results_dir / "CAD" / "line_model.dwg").is_file()


def _report_ready(results_dir: Path) -> bool:
    return any((results_dir / name).is_file() for name in _REPORT_NAMES)


def _drawing_stale(results_dir: Path) -> bool:
    """线模比图纸新，说明这张图是按老线模画的。"""
    model = results_dir / "line_model.json"
    drawing = results_dir / "CAD" / "line_model.dwg"
    if not model.is_file() or not drawing.is_file():
        return False
    try:
        return model.stat().st_mtime > drawing.stat().st_mtime + 1
    except OSError:
        return False


# ------------------------------------------------------------ 与既有判定对齐


def _line_current(case: Any, line_path: Path) -> bool:
    """线模还和当前设计案例的几何一致，才算数。

    拿设计案例里的几何重新排一遍主梁和立柱，和线模文件里的对照。
    只要布置列数、主梁长度、高度或者立柱位置有一个对不上，就算过期。
    """
    if not isinstance(case, dict):
        return False
    geometry = case.get("geometry")
    if not isinstance(geometry, dict):
        return False
    saved = _read_json(line_path)
    if not isinstance(saved, dict):
        return False

    arrangement = str(geometry.get("arrangement_columns") or "").strip()
    if str(saved.get("arrangement_columns") or "").strip() != arrangement:
        return False

    from agent.beam_layout import layout_view

    view = layout_view(geometry)
    if not view.get("ready") or view.get("issues"):
        return False
    if abs(float(saved.get("length_mm") or -1) - float(view["length_mm"])) > 0.05:
        return False
    if abs(float(saved.get("h_mm") or -1) - float(view["h_mm"])) > 0.05:
        return False

    old = [float(item["y_mm"]) for item in saved.get("columns") or [] if isinstance(item, dict)]
    fresh = [float(item["y_mm"]) for item in view.get("columns") or []]
    if len(old) != len(fresh):
        return False
    return all(abs(left - right) <= 0.05 for left, right in zip(old, fresh))


def _loads_newer(results_dir: Path, result_path: Path) -> bool:
    """荷载文件比计算结果新，结果就过期了。"""
    loads = results_dir / "loads.json"
    try:
        return loads.stat().st_mtime > result_path.stat().st_mtime + 1
    except OSError:
        return False


def _materials_changed(case: Any, design: Any) -> bool:
    """设计案例里的钢构件材质，和这次选型用的对不上。

    用户可以在对话里改立柱材质，改完这次选型就过期了。
    """
    if not isinstance(case, dict) or not isinstance(design, dict):
        return False
    materials = case.get("materials")
    if not isinstance(materials, dict):
        return False
    beam = materials.get("steel_grade")
    column = materials.get("column_steel_grade")
    if isinstance(beam, str) and beam.strip() and design.get("material") != beam.strip():
        return True
    if isinstance(column, str) and column.strip() and design.get("column_material") != column.strip():
        return True
    return False


def _across_flats_changed(results_dir: Path, design: Any) -> bool:
    """选完型之后又改了主梁截面高，选型就不作数了。"""
    from agent import beam_section

    chosen = beam_section.chosen_across_flats(results_dir)
    if not chosen or not isinstance(design, dict):
        return False
    used = str(design.get("across_flats") or "")
    return bool(used) and used != chosen


# ------------------------------------------------------------------ 小工具


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

