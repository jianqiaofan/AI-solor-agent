"""设计助手的本地页面和对话接口。"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent.activity import (
    EXTRACT_RUNNING,
    THINKING,
    UPDATE_RUNNING,
    activity_for_tool,
    tool_names_from_chunk,
)
from agent.beam_layout import layout_view
from agent.extract import ExtractionError, extract_project_materials
from agent.greeting import fallback_greeting, stream_greeting
from agent import case_edit
from agent import case_revisions
from agent import case_status
from agent import flow
from agent import flow_choice
from agent import next_step
from agent import load_check
from agent import param_form
from agent import sap_choice
from agent.intent import (
    BOM,
    CHAT,
    DESIGN,
    EXTRACT,
    INQUIRE,
    LOAD_INTENTS,
    REPORT,
    SAP,
    SHOW_PARAMS,
    UPDATE,
    classify_intent,
    resolve_project_inquiry,
)
from agent.bom_request import answer_bom_request, resolve_bom_intent, wants_bom
from agent.line_model import answer_line_model, resolve_design_intent
from agent.report_request import answer_report_request, resolve_report_intent, wants_report
from agent.sap_request import answer_sap_request, resolve_sap_intent
from agent.load_check import (
    answer_load_request,
    answer_parameter_update,
    resolve_load_follow_up,
    resolve_parameter_edit,
)
from agent.praise import take_praise, wants_creator_praise
from agent.chat import (
    build_model,
    chunk_text,
    explain,
    is_connection_error,
    model_choices,
    resolve_model,
    rewrite_extraction_reply,
    to_messages,
    with_model,
)
from agent.settings import (
    DATA_DIR,
    ROOT,
    STATIC_DIR,
    ConfigError,
    reload_env,
    require_settings,
)
from agent.store import (
    MAX_MATERIAL_BYTES,
    ConversationNotFound,
    MATERIALS_DIR,
    MaterialError,
    ProjectExists,
    ProjectNameError,
    ProjectNotFound,
    RESULTS_DIR,
    Store,
)

logger = logging.getLogger("agent")
store = Store(DATA_DIR / "assistant.db", projects_root=ROOT / "projects")
_busy: set[str] = set()
_busy_lock = threading.Lock()
MAX_CHARS = 20000


class ChatRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    text: str = ""
    model: str | None = None
    confirm_sap: bool = False
    # 调用 SAP2000 之前那三项的选择：立柱材质、主梁截面高、主梁材质。
    # 键和 sap_choice.ITEMS 里的 key 一样。
    sap_choices: dict[str, str] = Field(default_factory=dict)


class ProjectRequest(BaseModel):
    name: str = ""


class OpenFileRequest(BaseModel):
    path: str = ""


class ParameterUpdateRequest(BaseModel):
    """参数表里改过的值。键是参数在 design_case.json 里的位置。"""

    values: dict[str, Any] = Field(default_factory=dict)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    reload_env()
    yield


app = FastAPI(title="ESET Solor 设计助手", lifespan=_lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index() -> HTMLResponse:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    try:
        payload = store.list_projects()
    except Exception:
        logging.exception("list projects for index")
        payload = []
    blob = (
        json.dumps(payload, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    marker = '<script id="boot-projects" type="application/json">[]</script>'
    html = html.replace(
        marker,
        f'<script id="boot-projects" type="application/json">{blob}</script>',
        1,
    )
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/api/meta")
def meta() -> dict:
    reload_env()
    try:
        settings = require_settings()
        current = settings.model
        ready = True
    except ConfigError:
        current = "deepseek-flash"
        ready = False
    return {"ready": ready, "model": current, "models": model_choices(current)}


@app.get("/api/projects")
def list_projects(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"projects": store.list_projects()}


@app.post("/api/projects")
def create_project(body: ProjectRequest):
    try:
        return store.create_project(body.name)
    except ProjectNameError as exc:
        return _fail(400, str(exc))
    except ProjectExists:
        return _fail(409, "已经有同名项目。")
    except OSError:
        return _fail(400, "项目目录没有建成，请换一个名称再试。")


@app.post("/api/projects/{project_id}/greeting")
async def project_greeting(project_id: str):
    """项目刚建好时，先让模型做一次自我介绍，并告诉用户怎么开始。"""
    project = next((item for item in store.list_projects() if item["id"] == project_id), None)
    if project is None:
        return _fail(404, "没有这个项目。")
    if store.has_greeting(project_id):
        return _fail(409, "这个项目已经打过招呼了。")
    project_name = project["name"]
    try:
        settings = require_settings()
    except ConfigError:
        settings = None

    async def events():
        yield _sse({"type": "status", "text": THINKING})
        text = ""
        if settings is not None:
            try:
                async for piece in stream_greeting(settings, project_name):
                    text += piece
                    yield _sse({"type": "delta", "text": piece})
            except Exception:
                logger.exception("greeting failed")
        if not text.strip():
            text = fallback_greeting(project_name)
            yield _sse({"type": "delta", "text": text})
        try:
            summary = store.add_greeting(project_id, text)
        except ProjectNotFound:
            return
        yield _sse({"type": "meta", "conversation": summary})
        yield _sse({"type": "done"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/projects/{project_id}/layout")
def project_layout(project_id: str):
    try:
        workspace = store.list_workspace(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    case_path = ROOT / workspace["path"] / RESULTS_DIR / "design_case.json"
    if not case_path.is_file():
        return {"ready": False, "message": "还没有设计案例。先从资料里提取参数，才能画主梁和立柱。"}
    try:
        data = json.loads(case_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"ready": False, "message": "设计案例没有读出来。"}
    geometry = data.get("geometry") if isinstance(data, dict) else None
    if not isinstance(geometry, dict):
        return {"ready": False, "message": "设计案例里没有几何参数。"}
    return layout_view(geometry)


@app.get("/api/projects/{project_id}/files")
def list_project_files(project_id: str):
    try:
        return store.list_workspace(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")


@app.get("/api/projects/{project_id}/flow")
def project_flow(project_id: str):
    """设计流程的九个节点现在是什么状态。"""
    try:
        results_dir = store.results_dir(project_id)
        materials_dir = store.materials_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    return flow.flow_state(results_dir, materials_dir)


@app.get("/api/projects/{project_id}/state")
def project_state(project_id: str):
    """页面上要给出哪些下一步按钮，还有哪些参数要补。"""
    try:
        store.list_workspace(project_id)
        results_dir = store.results_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    return {
        "awaiting_extraction": store.awaiting_extraction(project_id),
        "form": _pending_form(results_dir),
        **_next_step_payload(results_dir),
    }


@app.get("/api/projects/{project_id}/revisions")
def project_revisions(project_id: str):
    """设计案例的修订历史。"""
    try:
        results_dir = store.results_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return {"revisions": [], "current": None, "status": None}
    case = case_revisions.read_case(case_path)
    return {
        "revisions": case_revisions.list_revisions(case_path),
        "current": case.get("revision") if case else None,
        # 报推导出来的状态。磁盘上的 status 是上次写的时候定下的，
        # 规范或参数变了就可能过期，推导出来的才准。
        "status": case_status.status_of(case) if case else None,
        "missing": case_status.missing_keys(case) if case else [],
        "note": case_status.describe_code(case_status.code_of(case)) if case else "",
    }


@app.post("/api/projects/{project_id}/revisions/{revision}/restore")
def restore_project_revision(project_id: str, revision: str):
    """把某一版设计案例恢复成当前版本。"""
    try:
        results_dir = store.results_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return _fail(404, "还没有设计案例。")
    restored, message = case_edit.restore_revision(case_path, revision)
    if not restored:
        return _fail(400, message)
    return {"message": message, "revisions": case_revisions.list_revisions(case_path)}


@app.get("/api/projects/{project_id}/parameters")
def project_parameters(project_id: str):
    """整张设计参数表。页面照着这张表画。"""
    try:
        results_dir = store.results_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return _fail(404, "还没有设计案例。")
    case = case_revisions.read_case(case_path) or {}
    return param_form.build(case, title="设计参数")


@app.post("/api/projects/{project_id}/parameters")
def save_project_parameters(project_id: str, body: ParameterUpdateRequest):
    """把参数表里改过的值存成新的一版。"""
    try:
        results_dir = store.results_dir(project_id)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return _fail(404, "还没有设计案例。")
    values = param_form.coerce_all(None, body.values or {})
    if not values:
        return _fail(400, "没有要保存的参数。")
    saved, message = case_edit.save_form(case_path, values)
    if not saved:
        return _fail(400, message)
    case = case_revisions.read_case(case_path) or {}
    return {
        "message": message,
        "revision": case.get("revision"),
        "status": case_status.status_of(case),
        "missing": case_status.missing_keys(case),
    }


@app.post("/api/projects/{project_id}/materials")
async def add_materials(project_id: str, files: list[UploadFile] = File(...)):
    if not files:
        return _fail(400, "请选择文件。")
    saved = 0
    message = ""
    try:
        for upload in files:
            try:
                content = await _read_upload(upload)
                store.save_material(project_id, upload.filename or "", content)
                saved += 1
            except MaterialError as exc:
                message = str(exc)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    if saved == 0:
        return _fail(400, message or "请选择文件。")
    payload = store.list_workspace(project_id)
    if message:
        payload["message"] = message
    return payload


@app.post("/api/projects/{project_id}/open")
def open_project_file(project_id: str, body: OpenFileRequest):
    try:
        target = store.resolve_workspace_file(project_id, body.path, allow_directory=True)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    except FileNotFoundError:
        return _fail(404, "没有这个文件。")
    try:
        os.startfile(target)  # noqa: S606  只打开当前项目目录里的文件
    except OSError:
        return _fail(400, "这个文件没有打开。")
    return {"ok": True}


@app.delete("/api/projects/{project_id}/files")
def delete_project_file(project_id: str, body: OpenFileRequest):
    try:
        store.delete_workspace_file(project_id, body.path)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    except FileNotFoundError:
        return _fail(404, "没有这个文件。")
    except OSError:
        return _fail(400, "这个文件没有删掉。")
    return store.list_workspace(project_id)


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str):
    if not store.delete_project(project_id):
        return _fail(404, "没有这个项目。")
    return {"ok": True}


@app.get("/api/conversations")
def list_conversations(project_id: str = "") -> dict:
    if not project_id:
        return {"conversations": []}
    return {"conversations": store.list_summaries(project_id)}


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    found = store.get(conversation_id)
    if found is None:
        return _fail(404, "没有这则对话。")
    return found


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str):
    if not store.delete(conversation_id):
        return _fail(404, "没有这则对话。")
    return {"ok": True}


@app.post("/api/chat")
async def chat(body: ChatRequest, request: Request):
    reload_env()
    text = body.text.strip()
    if not text:
        return _fail(400, "请先输入内容。")
    if len(text) > MAX_CHARS:
        return _fail(400, "这条消息太长了。请分成几段发送。")
    try:
        settings = require_settings()
    except ConfigError as exc:
        return _fail(400, str(exc))
    settings = with_model(settings, resolve_model(body.model, settings))

    if not (body.project_id or "").strip():
        return _fail(400, "请先新建并选中一个项目。")
    with _busy_lock:
        if body.conversation_id and body.conversation_id in _busy:
            return _fail(409, "上一条还在回复。")
    try:
        summary = store.start_turn(body.project_id or "", body.conversation_id, text)
    except ProjectNotFound:
        return _fail(404, "没有这个项目。")
    except ConversationNotFound:
        return _fail(404, "没有这则对话。")

    conversation_id = summary["id"]
    with _busy_lock:
        _busy.add(conversation_id)

    async def events():
        try:
            async for piece in replies():
                yield piece
        finally:
            with _busy_lock:
                _busy.discard(conversation_id)

    async def replies():
        if body.sap_choices:
            # 用户在选择题里选好了那三项。先存下来，再问要不要调用 SAP2000。
            async for piece in _sap_choice_events(
                conversation_id,
                summary,
                body.sap_choices,
            ):
                yield piece
            return
        if body.confirm_sap:
            async for piece in _sap_events(
                conversation_id,
                summary,
                confirmed=True,
            ):
                yield piece
            return
        try:
            intent = await asyncio.to_thread(classify_intent, settings, text)
        except Exception:
            logger.exception("intent classification failed")
            intent = "chat"
        logger.info("intent %s", intent)
        if intent in LOAD_INTENTS or intent in (
            CHAT,
            UPDATE,
            DESIGN,
            INQUIRE,
            SAP,
            SHOW_PARAMS,
            REPORT,
            BOM,
        ):
            history = store.get(conversation_id)
            prior = history["messages"] if history else []
            intent = resolve_load_follow_up(intent, prior)
            intent = resolve_parameter_edit(intent, text)
            intent = resolve_design_intent(intent, text, prior)
            intent = resolve_project_inquiry(intent, text)
            intent = resolve_sap_intent(intent, text, prior)
            intent = resolve_report_intent(intent, text, prior)
            intent = resolve_bom_intent(intent, text, prior)
            logger.info("intent after follow-up %s", intent)
        if intent == EXTRACT:
            async for piece in _extraction_events(
                body.project_id or "",
                conversation_id,
                summary,
                settings,
                text,
            ):
                yield piece
            return
        if intent == UPDATE:
            async for piece in _parameter_events(
                conversation_id,
                summary,
            ):
                yield piece
            return
        if intent == SHOW_PARAMS:
            async for piece in _show_params_events(conversation_id, summary):
                yield piece
            return
        if intent == SAP:
            async for piece in _sap_events(conversation_id, summary):
                yield piece
            return
        if intent == REPORT:
            async for piece in _report_events(conversation_id, summary):
                yield piece
            return
        if intent == BOM:
            async for piece in _bom_events(
                conversation_id,
                summary,
                also_report=wants_report(text),
            ):
                yield piece
            return
        if intent in LOAD_INTENTS:
            async for piece in _load_events(
                conversation_id,
                summary,
                intent,
            ):
                yield piece
            return
        if intent == DESIGN:
            async for piece in _line_model_events(conversation_id, summary):
                yield piece
            return
        parts: list[str] = []
        try:
            yield _sse({"type": "meta", "conversation": summary})
            history = store.get(conversation_id)
            if history is None:
                raise ConversationNotFound(conversation_id)
            project_name = summary.get("project_name", "")
            facts = intent == INQUIRE
            messages = to_messages(
                history["messages"],
                project_name,
                design_case=_design_case_text(project_name) if facts else None,
                project_facts=facts,
            )
            try:
                async for piece in _model_events(settings, messages, request, parts):
                    yield piece
            except Exception as exc:
                if parts or not _thinking_rejected(exc):
                    raise
                logger.info("thinking 开关未被接受，改为默认模式重试")
                async for piece in _model_events(settings, messages, request, parts, disable_thinking=False):
                    yield piece
            answer = "".join(parts).strip()
            if wants_creator_praise(text):
                praise = take_praise(DATA_DIR / "creator_praise.json")
                extra = f"\n\n{praise}" if answer else praise
                answer = f"{answer}{extra}".strip()
                yield _sse({"type": "delta", "text": extra})
            if answer:
                store.append_assistant(conversation_id, answer)
            if await request.is_disconnected():
                return
            yield _sse({"type": "done"})
        except Exception as exc:
            logger.exception("model call failed")
            answer = "".join(parts).strip()
            if answer:
                store.append_assistant(conversation_id, answer)
            if await request.is_disconnected():
                return
            message = explain(exc, settings)
            # 模型没有回复时，给用户一张单选题，接着往下做。
            choice = _flow_choice(summary) if is_connection_error(message) else {}
            yield _sse({"type": "error", "message": message, "form": choice or None})

    return StreamingResponse(
        events(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _extraction_events(
    project_id: str,
    conversation_id: str,
    summary: dict,
    settings,
    user_text: str,
):
    try:
        yield _sse({"type": "meta", "conversation": summary})
        yield _sse({"type": "status", "text": EXTRACT_RUNNING})
        try:
            answer, wrote = await asyncio.to_thread(extract_project_materials, store, project_id)
        except ExtractionError as exc:
            answer, wrote = str(exc), False
        except Exception:
            logger.exception("extract failed")
            answer, wrote = "资料没有提取出来。", False
        if wrote:
            yield _sse({"type": "status", "text": THINKING})
            answer = await _friendly_answer(settings, user_text, summary, answer)
        store.append_assistant(conversation_id, answer)
        yield _sse({"type": "delta", "text": answer})
        yield _sse({
            "type": "done",
            "refresh_files": wrote,
            "next_step": _next_step(summary),
        })
    finally:
        with _busy_lock:
            _busy.discard(conversation_id)


def _next_step_payload(results_dir: Path) -> dict:
    """下一步按钮：做什么、按钮上写什么、点了发什么话。"""
    action = next_step.next_action(results_dir)
    choices = next_step.options(action)
    return {
        "next_action": action,
        "next_label": next_step.label(action),
        "next_text": next_step.text(action),
        "next_options": choices,
    }


def _next_step(summary: dict) -> dict:
    """这一步做完以后，下一步该是什么。"""
    project_name = str(summary.get("project_name") or "").strip()
    if not project_name:
        return {}
    results_dir = store.projects_root / project_name / RESULTS_DIR
    try:
        return _next_step_payload(results_dir)
    except OSError:
        return {}


def _flow_choice(summary: dict) -> dict:
    """模型没有回复时给的那张单选题。"""
    project_name = str(summary.get("project_name") or "").strip()
    if not project_name:
        return {}
    root = store.projects_root / project_name
    try:
        return flow_choice.build(root / RESULTS_DIR, root / MATERIALS_DIR)
    except OSError:
        return {}


def _pending_form(results_dir: Path) -> dict | None:
    """当前还缺哪些计算参数，做成一张表单。"""
    case_path = results_dir / "design_case.json"
    if not case_path.is_file():
        return None
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return load_check.pending_form(case)
    except Exception:
        logger.exception("pending form failed")
        return None

async def _friendly_answer(settings, user_text: str, summary: dict, fallback: str) -> str:
    project_name = str(summary.get("project_name") or "").strip()
    if not project_name:
        return fallback
    relative = f"projects/{project_name}/成果/design_case.json"
    path = ROOT / relative
    try:
        case_json = path.read_text(encoding="utf-8")
    except OSError:
        logger.exception("design_case.json 没有读出来")
        return fallback
    try:
        return await asyncio.to_thread(
            rewrite_extraction_reply,
            settings,
            user_text,
            relative,
            case_json,
        )
    except Exception:
        logger.exception("friendly extraction reply failed")
        return fallback


async def _parameter_events(conversation_id: str, summary: dict):
    yield _sse({"type": "meta", "conversation": summary})
    yield _sse({"type": "status", "text": UPDATE_RUNNING})
    history = store.get(conversation_id)
    messages = history["messages"] if history else []
    project_name = str(summary.get("project_name") or "")
    try:
        answer, wrote = await asyncio.to_thread(
            answer_parameter_update,
            _design_case_text(project_name),
            project_name,
            messages,
            _design_case_path(project_name),
        )
    except Exception:
        logger.exception("design case update failed")
        answer, wrote = "设计参数没有写入。", False
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({"type": "done", "refresh_files": wrote})


async def _show_params_events(conversation_id: str, summary: dict):
    """展示设计参数。把整张参数表摆出来，让用户核对和改。"""
    yield _sse({"type": "meta", "conversation": summary})
    yield _sse({"type": "status", "text": THINKING})
    project_name = str(summary.get("project_name") or "")
    path = _design_case_path(project_name)
    case = case_revisions.read_case(path) if path else None
    if case is None:
        answer = "还没有设计案例。先从资料里提取设计参数，再逐项核对。"
        store.append_assistant(conversation_id, answer)
        yield _sse({"type": "delta", "text": answer})
        yield _sse({"type": "done"})
        return
    revision = case.get("revision") or "r0"
    status = case_status.status_of(case)
    missing = case_status.missing_keys(case)
    lines = [
        f"下面是当前的设计参数（版本 {revision}）。",
        "核对一下，改完按下确认就存成新的一版，后面都按新的一版算。",
    ]
    if missing:
        lines.append(f"还缺{case_status.describe(missing)}。")
    answer = "\n".join(lines)
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({
        "type": "done",
        "form": param_form.build(case, title="设计参数"),
    })


async def _sap_events(
    conversation_id: str,
    summary: dict,
    confirmed: bool = False,
    choices_ok: set[str] | None = None,
):
    yield _sse({"type": "meta", "conversation": summary})
    history = store.get(conversation_id)
    messages = history["messages"] if history else []
    project_name = str(summary.get("project_name") or "")
    sink: dict = {}
    form: dict = {}
    try:
        async for text in _drive(
            answer_sap_request,
            (
                _design_case_text(project_name),
                project_name,
                messages,
                _design_case_path(project_name),
                confirmed,
                form,
                choices_ok,
            ),
            sink,
        ):
            yield _sse({"type": "status", "text": text})
        answer, wrote, show_layout, needs_dialog = sink["result"]
    except Exception:
        logger.exception("sap request failed")
        answer, wrote, show_layout, needs_dialog = "SAP2000 没有调用。", False, False, False
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({
        "type": "done",
        "refresh_files": wrote,
        "refresh_layout": show_layout,
        "confirm_sap": needs_dialog,
        "form": form or None,
    })


async def _sap_choice_events(
    conversation_id: str,
    summary: dict,
    choices: dict[str, str],
):
    """用户在那三项选择题里选好了。存下来，再问要不要调用 SAP2000。

    三项齐了才弹确认框；还缺就再把选择题摆出来，让用户补齐。
    """
    yield _sse({"type": "meta", "conversation": summary})
    project_name = str(summary.get("project_name") or "")
    path = _design_case_path(project_name)
    if path is None:
        answer = "还没有设计案例。先从资料里提取设计参数，再定这三项。"
        store.append_assistant(conversation_id, answer)
        yield _sse({"type": "delta", "text": answer})
        yield _sse({"type": "done"})
        return
    picked = {
        key: str(value).strip()
        for key, value in (choices or {}).items()
        if str(value or "").strip()
    }
    saved, message = await asyncio.to_thread(sap_choice.apply, path, picked)
    if not saved:
        answer = message
        store.append_assistant(conversation_id, answer)
        yield _sse({"type": "delta", "text": answer})
        yield _sse({"type": "done"})
        return
    # 三项都定了，接着走 SAP2000 的流程：这次轮到问要不要调用。
    async for piece in _sap_events(conversation_id, summary, choices_ok=set(picked)):
        yield piece


async def _report_events(conversation_id: str, summary: dict):
    """生成结构计算书。"""
    yield _sse({"type": "meta", "conversation": summary})
    project_name = str(summary.get("project_name") or "")
    try:
        answer, wrote = await asyncio.to_thread(
            answer_report_request,
            project_name,
            _design_case_path(project_name),
        )
    except Exception:
        logger.exception("report generation failed")
        answer, wrote = "计算书没有生成。", False
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({"type": "done", "refresh_files": wrote})


async def _bom_events(conversation_id: str, summary: dict, also_report: bool = False):
    """生成 BOM 清单。

    also_report 是用户同一句话里还要计算书。清单先出，计算书跟着出。
    """
    yield _sse({"type": "meta", "conversation": summary})
    project_name = str(summary.get("project_name") or "")
    try:
        answer, wrote = await asyncio.to_thread(
            answer_bom_request,
            project_name,
            _design_case_path(project_name),
        )
    except Exception:
        logger.exception("bom generation failed")
        answer, wrote = "BOM 清单没有生成。", False
    if also_report:
        try:
            report_answer, report_wrote = await asyncio.to_thread(
                answer_report_request,
                project_name,
                _design_case_path(project_name),
            )
        except Exception:
            logger.exception("report generation failed")
            report_answer, report_wrote = "计算书没有生成。", False
        answer = f"{answer}\n\n{report_answer}"
        wrote = wrote or report_wrote
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({"type": "done", "refresh_files": wrote})


async def _load_events(conversation_id: str, summary: dict, intent: str):
    yield _sse({"type": "meta", "conversation": summary})
    history = store.get(conversation_id)
    messages = history["messages"] if history else []
    project_name = str(summary.get("project_name") or "")
    sink: dict = {}
    form: dict = {}
    try:
        async for text in _drive(
            answer_load_request,
            (
                intent,
                _design_case_text(project_name),
                project_name,
                messages,
                _design_case_path(project_name),
                form,
            ),
            sink,
        ):
            yield _sse({"type": "status", "text": text})
        answer, wrote = sink["result"]
    except Exception:
        logger.exception("load check failed")
        answer, wrote = "荷载没有算成。", False
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({
        "type": "done",
        "refresh_files": wrote,
        "next_step": _next_step(summary),
        "form": form or None,
    })


async def _line_model_events(conversation_id: str, summary: dict):
    yield _sse({"type": "meta", "conversation": summary})
    history = store.get(conversation_id)
    messages = history["messages"] if history else []
    project_name = str(summary.get("project_name") or "")
    sink: dict = {}
    form: dict = {}
    try:
        async for text in _drive(
            answer_line_model,
            (
                _design_case_text(project_name),
                project_name,
                messages,
                _design_case_path(project_name),
                form,
            ),
            sink,
        ):
            yield _sse({"type": "status", "text": text})
        answer, wrote, show_layout = sink["result"]
    except Exception:
        logger.exception("line model failed")
        answer, wrote, show_layout = "支架线模没有布置出来。", False, False
    store.append_assistant(conversation_id, answer)
    yield _sse({"type": "delta", "text": answer})
    yield _sse({
        "type": "done",
        "refresh_files": wrote,
        "refresh_layout": show_layout,
        "next_step": _next_step(summary),
        "form": form or None,
    })


def _design_case_path(project_name: str):
    name = (project_name or "").strip()
    if not name:
        return None
    return store.projects_root / name / RESULTS_DIR / "design_case.json"


def _design_case_text(project_name: str) -> str | None:
    path = _design_case_path(project_name)
    if path is None:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


async def _model_events(settings, messages, request: Request, parts: list[str], *, disable_thinking: bool = True):
    async for kind, payload in _stream(settings, messages, request, disable_thinking=disable_thinking):
        if kind == "status":
            yield _sse({"type": "status", "text": payload})
            continue
        parts.append(payload)
        yield _sse({"type": "delta", "text": payload})


async def _stream(settings, messages, request: Request, *, disable_thinking: bool = True):
    model = build_model(settings, disable_thinking=disable_thinking)
    announced: set[str] = set()
    async for chunk in model.astream(messages):
        if await request.is_disconnected():
            break
        for name in tool_names_from_chunk(chunk):
            label = activity_for_tool(name)
            if label and label not in announced:
                announced.add(label)
                yield "status", label
        piece = chunk_text(chunk)
        if piece:
            yield "text", piece


async def _drive(fn, args: tuple, sink: dict):
    """在线程里跑计算，并把线程里报告的进度交给调用方。"""
    from agent.activity import bind_activity, reset_activity

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[str] = asyncio.Queue()

    def report(text: str) -> None:
        if text:
            loop.call_soon_threadsafe(queue.put_nowait, text)

    def wrapped():
        token = bind_activity(report)
        try:
            return fn(*args)
        finally:
            reset_activity(token)

    task = asyncio.create_task(asyncio.to_thread(wrapped))
    try:
        while not task.done():
            try:
                yield await asyncio.wait_for(queue.get(), 0.1)
            except TimeoutError:
                continue
        await asyncio.sleep(0)
        while not queue.empty():
            yield queue.get_nowait()
        sink["result"] = task.result()
    finally:
        if not task.done():
            task.cancel()


def _thinking_rejected(exc: Exception) -> bool:
    text = str(exc).lower()
    return "thinking" in text and any(code in text for code in ("400", "422", "invalid"))


def _sse(payload: dict) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


async def _read_upload(upload: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        block = await upload.read(1024 * 1024)
        if not block:
            break
        total += len(block)
        if total > MAX_MATERIAL_BYTES:
            raise MaterialError("单个文件请不要超过 100 MB。")
        chunks.append(block)
    return b"".join(chunks)


def _fail(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"message": message})
