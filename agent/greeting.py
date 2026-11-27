"""项目建好以后，先让模型做一次自我介绍，并告诉用户怎么开始。

这段开场白在项目创建完成、用户还没上传资料和发指令之前给出。
模型不可用时用固定文案兜底，不让用户对着空白页面。
"""

from __future__ import annotations

from agent.chat import build_model, chunk_text
from agent.settings import Settings

GREETING_TITLE = "开场"

_SYSTEM = (
    "你是光伏跟踪支架设计助手，正在一个刚建好的新项目开始时和结构工程师打招呼。"
    "用中文，第一人称，称呼对方为「你」，语气自然专业，不要客套话和自我介绍式的套话。"
    "这次要做三件事。"
    "第一段，说明你是什么、用来做什么：你是跟着结构工程师做光伏跟踪支架设计的助手，"
    "用来把设计资料里的信息变成能算、能建、能出图的设计成果。"
    "第二段，说明你的能力：读你给的设计资料并把设计参数整理进成果目录、"
    "按规范算风荷载和雪荷载、布置主梁和立柱的线模、"
    "调用 SAP2000 做力学计算、最后出 CAD 图纸。"
    "第三段，说明你的缔造者，并留下联系方式：你的缔造者是范工，"
    "是他把这套流程一步步搭起来的；使用中遇到问题或者觉得哪里不对，"
    "可以直接找范工联系反馈。"
    "不要编造这个项目里还没有的数据，不要说已经算过荷载、已经出过计算书或已经画过图。"
    "不要用标题，不要用表格，不要用编号列表。"
    "全文 250 到 400 字，正好三段，段与段之间空一行。"
)

_FALLBACK = (
    "你好，我是光伏跟踪支架设计助手，跟着结构工程师一起做光伏跟踪支架设计。"
    "我做的事是把设计资料里的信息，变成能算、能建、能出图的设计成果。\n\n"
    "我能帮你读你给的设计资料，把设计参数整理进成果目录；按规范算风荷载和雪荷载；"
    "布置主梁和立柱的线模；调用 SAP2000 做力学计算；最后出 CAD 图纸。\n\n"
    "我的缔造者是范工，是他把这套流程一步步搭起来的。"
    "使用中遇到问题，或者觉得哪一步不对，直接找范工联系反馈就行。"
)


def fallback_greeting(project_name: str = "") -> str:
    """模型没有回应时用的固定开场白。"""
    if project_name:
        head = f"你好，我是「{project_name}」这个项目的光伏跟踪支架设计助手，"
        head += "跟着结构工程师一起做光伏跟踪支架设计。"
        head += "我做的事是把设计资料里的信息，变成能算、能建、能出图的设计成果。"
    else:
        head = (
            "你好，我是光伏跟踪支架设计助手，跟着结构工程师一起做光伏跟踪支架设计。"
            "我做的事是把设计资料里的信息，变成能算、能建、能出图的设计成果。"
        )
    _, _, rest = _FALLBACK.partition("\n\n")
    return head + "\n\n" + rest


def greeting_messages(project_name: str):
    from langchain_core.messages import HumanMessage, SystemMessage

    content = _SYSTEM
    if project_name:
        content += f"当前项目是「{project_name}」。"
    return [
        SystemMessage(content=content),
        HumanMessage(content="你好，你是谁，你能为我做什么？"),
    ]


async def stream_greeting(settings: Settings, project_name: str = ""):
    """把模型写出的开场白一段一段送出去。"""
    model = build_model(
        settings,
        disable_thinking=True,
        temperature=0.7,
        timeout=60,
        max_tokens=1200,
        max_retries=0,
    )
    try:
        async for chunk in model.astream(greeting_messages(project_name)):
            text = chunk_text(chunk)
            if text:
                yield text
    except Exception as exc:
        if not _thinking_rejected(exc):
            raise
        model = build_model(
            settings,
            disable_thinking=False,
            temperature=0.7,
            timeout=60,
            max_tokens=1200,
            max_retries=0,
        )
        async for chunk in model.astream(greeting_messages(project_name)):
            text = chunk_text(chunk)
            if text:
                yield text


def _thinking_rejected(exc: Exception) -> bool:
    text = str(exc).lower()
    return "thinking" in text and any(code in text for code in ("400", "422", "invalid"))
