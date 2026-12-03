"""模型没有回复时，给用户一张单选题：下一步做哪一步。

选项按设计流程的先后顺序给。前置条件没做完的，后面的选项就不出现；
已经做过的这一步，选项前面加「重新」两个字。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent import flow

# 每一步：节点、给用户看的名字、已经做过时发的那句话。
# 发给助手的话默认取流程图上那一步的原话，和点流程图的效果一样。
_OPTIONS: tuple[dict[str, str], ...] = (
    {"id": "extract", "label": "提取设计参数", "redo": "重新提取设计参数"},
    {"id": "loads", "label": "计算荷载", "redo": "重新计算荷载"},
    {"id": "layout", "label": "立柱布局设计", "redo": "重新设计支架"},
    {"id": "analysis", "label": "力学分析", "redo": "重新力学分析"},
    {"id": "section", "label": "截面材质分析", "redo": "重新选择截面"},
    {"id": "bom", "label": "生成 BOM 清单", "redo": "重新生成 BOM 清单"},
    {"id": "report", "label": "生成计算书", "redo": "重新生成计算书"},
)

# 每一步要先做完哪几步，才轮到它出现。
# 前面没做完，后面的选项就不给。
_PREREQUISITES: dict[str, tuple[str, ...]] = {
    "extract": (),
    "loads": ("extract",),
    "layout": ("loads",),
    "analysis": ("layout",),
    "section": ("analysis",),
    "bom": ("section",),
    "report": ("section",),
}

TITLE = "模型没有回复，请选一个继续做："
FIELD_KEY = "next_step"


def build(results_dir: Path, materials_dir: Path | None = None) -> dict[str, Any]:
    """按当前项目做到哪儿了，做出一张单选题。

    前置条件没满足的选项不出现；已经做过的这一步，名字前面加「重新」。
    """
    state = flow.flow_state(results_dir, materials_dir)
    done = {
        str(node.get("id")): node.get("state") == flow.DONE
        for node in state.get("nodes") or []
    }
    choices: list[dict[str, str]] = []
    for spec in _OPTIONS:
        node_id = spec["id"]
        if not all(done.get(pre) for pre in _PREREQUISITES[node_id]):
            continue
        finished = bool(done.get(node_id))
        choices.append(
            {
                "value": spec["redo"] if finished else _prompt(node_id),
                "label": ("重新" if finished else "") + spec["label"],
            }
        )
    if not choices:
        return {}
    return {
        # choice 表示选完之后把选中的那句话发给助手。
        "mode": "choice",
        "title": TITLE,
        "fields": [
            {
                "key": FIELD_KEY,
                "label": "下一步",
                "type": "radio",
                "value": "",
                "choices": choices,
            }
        ],
    }


def _prompt(node_id: str) -> str:
    """这一步第一次做的时候，发给助手的那句话。和流程图上的一致。"""
    for spec in flow.NODES:
        if spec["id"] == node_id:
            return str(spec.get("prompt") or spec.get("label") or "")
    return ""
