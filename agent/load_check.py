"""算风、雪之前，先核对当前项目 design_case.json 里的计算参数。"""

from __future__ import annotations

import json
import re
from typing import Any

from pathlib import Path

from agent.activity import load_activity, report_activity
from agent.case_edit import persist_updates
from agent.intent import (
    CAD,
    CHAT,
    DESIGN,
    EXTRACT,
    LOADS,
    SAP,
    SHOW_PARAMS,
    SNOW,
    UPDATE,
    WIND,
)
from agent.load_tools import run_load_tool
from agent import case_status
from agent import param_gaps

_ASCE = "USA(ASCE7-16)"
_EN = "Europe(Eurocode 1991-4)"
# 支持的两种规范，也是按钮上写的那两个。
ASCE = _ASCE
EURO = _EN
_SUPPORTED = {_ASCE, _EN}
_ASCE_AVERAGING = "3 s gust"
_EN_AVERAGING = "10 min mean"

_AVERAGING = (
    ("10 min mean", ("10 min mean", "10min", "10 min", "10分钟平均", "10分钟", "10 分钟", "十分钟平均", "十分钟")),
    ("3 s gust", ("3 s gust", "3s gust", "3秒阵风", "3秒", "3 秒", "三秒")),
    ("1 h mean", ("1 h mean", "1h mean", "1小时", "1 小时")),
    ("fastest-mile", ("fastest-mile", "fastest mile")),
)
_LEAD = r"(?:改成|改为|调成|调为|设为|是|为)"
_VALUE_INTRO = rf"\s*(?:{_LEAD}\s*)?[:：]?\s*"
_TERRAIN = re.compile(
    rf"(?:地形类别|地形|terrain(?:\s*category)?){_VALUE_INTRO}(0|IV|III|II|I)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_EXPOSURE = (
    ("windswept", ("windswept", "全暴露")),
    ("sheltered", ("sheltered", "遮蔽")),
    ("normal", ("normal", "正常暴露", "暴露正常", "暴露条件正常")),
)
_EXPOSURE_LABELED = re.compile(
    rf"(?:雪荷载暴露条件|暴露条件|雪荷载暴露){_VALUE_INTRO}"
    r"(windswept|sheltered|normal|全暴露|遮蔽|正常)",
    re.IGNORECASE,
)
_SPEED = re.compile(rf"风速(?!时距){_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)\s*(m/s|km/h|mph)?", re.IGNORECASE)
_SPEED_UNIT = re.compile(rf"风速单位{_VALUE_INTRO}(m/s|km/h|mph)", re.IGNORECASE)
_SNOW_LOAD = re.compile(
    rf"雪荷载(?!暴露|单位){_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)\s*(KN/m2|kN/m2|kN/m²|psf)?",
    re.IGNORECASE,
)
_SNOW_UNIT = re.compile(rf"雪荷载单位{_VALUE_INTRO}(KN/m2|kN/m2|kN/m²|psf)", re.IGNORECASE)
_RISK = re.compile(rf"风险类别{_VALUE_INTRO}(IV|III|II|I)(?![A-Za-z0-9])", re.IGNORECASE)
_LENGTH = re.compile(rf"组件长度{_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_WIDTH = re.compile(rf"组件宽度{_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_CLEARANCE = re.compile(rf"(?:组件下沿离地高度|离地高度){_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_WEIGHT = re.compile(rf"(?:组件重量|组件自重|单块重量|单块组件重量){_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_ROWS = re.compile(rf"(?:组件排数|排数){_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_ARRANGEMENT_TOKEN = r"[1-9]\d*(?:\s*/\s*[1-9]\d*)+"
_ARRANGEMENT_LABELED = re.compile(
    rf"(?:布置列数|每排(?:的)?排布|每排){_VALUE_INTRO}({_ARRANGEMENT_TOKEN})"
)
_ARRANGEMENT_CHANGED = re.compile(rf"(?:改为|改成|调成|调为|设为|换成|变成)\s*({_ARRANGEMENT_TOKEN})")
_PILE = re.compile(rf"桩入土深度{_VALUE_INTRO}([0-9]+(?:\.[0-9]+)?)")
_TEMP_HIGH = re.compile(rf"(?:极端)?最高温度{_VALUE_INTRO}(-?[0-9]+(?:\.[0-9]+)?)")
_TEMP_LOW = re.compile(rf"(?:极端)?最低温度{_VALUE_INTRO}(-?[0-9]+(?:\.[0-9]+)?)")
_ALTITUDE = re.compile(rf"(?:海拔(?:高度)?|高程){_VALUE_INTRO}(-?[0-9]+(?:\.[0-9]+)?)")
_ORIENTATION = re.compile(
    rf"(?:组件朝向|朝向){_VALUE_INTRO}(竖排|竖放|横排|横放|portrait|landscape)",
    re.IGNORECASE,
)
_ORIENTATION_VALUE = {
    "竖排": "Portrait",
    "竖放": "Portrait",
    "portrait": "Portrait",
    "横排": "Landscape",
    "横放": "Landscape",
    "landscape": "Landscape",
}
# 钢构件材质。牌号里带字母，前后可能紧挨着中文，所以不靠词边界判断。
# Q235B/Q355B 是国标，后面加 B；S350/S420/S450/S550 是欧洲牌号，后面不加字母。
_STEEL_GRADE = re.compile(
    r"(?<![A-Za-z0-9])Q\s*(235|355)\s*B(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])S\s*(350|420|450|550)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
# 立柱材质。牌号和主梁有一部分重名，要靠「立柱」二字分开。
# A572 的写法有几种：A572G R50、A572 Gr.65、A572 R50、A572G50。
_COLUMN_STEEL_GRADE = re.compile(
    r"立柱.{0,12}?(?<![A-Za-z0-9])Q\s*(235|355|420|460)(?![A-Za-z0-9])"
    r"|立柱.{0,12}?(?<![A-Za-z0-9])A\s*572\s*(?:G\s*)?(?:R\s*|Gr\.?\s*)?(50|65)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_LABELED_EXPOSURE = {
    "windswept": "windswept",
    "sheltered": "sheltered",
    "normal": "normal",
    "全暴露": "windswept",
    "遮蔽": "sheltered",
    "正常": "normal",
}


def resolve_load_follow_up(intent: str, messages: list[dict]) -> str:
    """上一句在问缺的参数，而这句正在补，就继续算，不要掉回普通对话。"""
    if intent in (WIND, SNOW, LOADS, SAP):
        return intent
    previous = _previous_assistant(messages)
    first = previous.splitlines()[0] if previous else ""
    if not first.startswith("还不能计算") or not supplies_load_parameter(_latest_user(messages)):
        return intent
    if first.startswith("还不能计算风荷载和雪荷载"):
        return LOADS
    if first.startswith("还不能计算风荷载"):
        return WIND
    if first.startswith("还不能计算雪荷载"):
        return SNOW
    return intent


def arrangement_columns_update(text: str) -> str | None:
    """从「每排改为 22/22」「由 11/22 改为 22/22」里取出新的布置列数。"""
    found = _ARRANGEMENT_LABELED.search(text) or _ARRANGEMENT_CHANGED.search(text)
    if not found:
        return None
    return re.sub(r"\s+", "", found.group(1))


def supplies_load_parameter(text: str) -> bool:
    return bool(collect_updates(text))


def resolve_parameter_edit(intent: str, text: str) -> str:
    """没在算荷载，但这句话是在改计算参数，就去写 design_case.json。"""
    if intent in (WIND, SNOW, LOADS, EXTRACT, DESIGN, SAP, CAD, SHOW_PARAMS):
        return intent
    if not collect_updates(text):
        # 分类器当成改参数，但这句话对不上已有字段时，交回带历史的对话。
        if intent == UPDATE:
            return CHAT
        return intent
    if _wants_calculation(text):
        return _calculation_intent(text)
    if intent == UPDATE or _wants_edit(text):
        return UPDATE
    return intent


def answer_parameter_update(
    case_text: str | None,
    project_name: str,
    messages: list[dict],
    path: Path | None = None,
) -> tuple[str, bool]:
    relative = _relative(project_name)
    if not case_text:
        return f"还没有 {relative}。没有写入。", False
    try:
        case = json.loads(case_text)
    except json.JSONDecodeError:
        return f"{relative} 读不出来。没有写入。", False
    if not isinstance(case, dict):
        return f"{relative} 读不出来。没有写入。", False
    updates = collect_updates(_latest_user(messages))
    if not updates:
        return (
            "没有识别到要写入的计算参数。"
            "可以说明风速时距、地形类别、雪荷载暴露条件、风速、雪荷载、风险类别、"
            "组件长度、组件宽度、离地高度、桩入土深度、极端温度、组件朝向或钢构件材质。"
        ), False
    changed, wrote, message = persist_updates(case, updates, path, relative)
    if message.startswith("没有写入"):
        return message, False
    if not changed:
        return "这些值和文件里已经一样，没有改。", False
    if not wrote:
        return "没有写入。", False
    return message, True


def answer_load_request(
    intent: str,
    case_text: str | None,
    project_name: str,
    messages: list[dict],
    path: Path | None = None,
    form_out: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """算荷载。缺参数时，把要填的表单放进 form_out。"""
    actions = _actions(intent)
    relative = _relative(project_name)
    if not case_text:
        return f"还没有 {relative}。请先从资料里提取设计参数。没有这份文件，不会计算荷载。", False
    try:
        case = json.loads(case_text)
    except json.JSONDecodeError:
        return f"{relative} 读不出来。没有计算荷载。", False
    if not isinstance(case, dict):
        return f"{relative} 读不出来。没有计算荷载。", False

    # 先把用户这次说出的参数写进去，再看规范定下来了没有。
    supplement = _supplement_text(messages)
    _changed, wrote, saved = persist_updates(case, collect_updates(supplement), path, relative)

    code = _code(case)
    if code not in _SUPPORTED:
        shown = code or "空"
        return (
            f"还不能计算。{relative} 里的设计规范是 {shown}。"
            "现在只能算 USA(ASCE7-16) 和 Europe(Eurocode 1991-4)。"
            "请先确认规范。确认之前不会调用荷载工具。"
        ), False

    gaps, calls, gap_keys = _plan(case, code, actions, supplement)
    blocks: list[str] = []
    if gaps:
        names = "和".join(
            _action_name(item) for item in _ACTION_ORDER if item in actions and item in gaps
        )
        lines = [f"还不能计算{names}。已查看 {relative}，下面这些计算参数还没有："]
        for action in _ACTION_ORDER:
            for item in gaps.get(action, []):
                lines.append(f"- {item}")
        lines.append("请补充这些参数。补全之前不会调用对应的荷载工具。")
        blocks.append("\n".join(lines))
        _fill_form(form_out, gap_keys, f"还不能计算{names}，请补充下面这些参数：")
    results: list[dict[str, Any]] = []
    if calls:
        report_activity(load_activity([name for name, _kwargs in calls]))
    for name, kwargs in calls:
        payload = run_load_tool(name, kwargs, code)
        if "error" in payload:
            blocks.append(f"{name} 没有算成：{payload['error']}")
            continue
        results.append(payload)
    if not gaps and {"wind", "snow", "dead"} <= {item.get("action") for item in results}:
        _save_loads(case, results, path)
    if results:
        result_lines = [_format_results(results)]
        line_text = _line_load_text(case, results)
        if line_text:
            result_lines.append(line_text)
        status = case.get("status")
        if status == "draft":
            # 参数齐了就会自动升成 confirmed，这里只是提醒还没写回文件。
            missing = case_status.missing_keys(case)
            if missing:
                result_lines.append(f"案例状态还是 draft，还缺{case_status.describe(missing)}")
            else:
                # 参数齐了但状态没升上去，只可能是规范还认不了。
                reason = case_status.describe_code(case_status.code_of(case))
                if reason:
                    result_lines.append(f"案例状态还是 draft。{reason}")
        blocks.append("\n".join(result_lines))
    if saved:
        blocks.append(saved)
    return "\n\n".join(blocks).strip(), wrote


def _fill_form(form_out: dict[str, Any] | None, keys: list[str], title: str) -> None:
    """把缺的那些参数做成一张表单，放进 form_out。"""
    if form_out is None:
        return
    form = param_gaps.form_for(keys, title)
    if form:
        form_out.update(form)


def pending_form(case: dict[str, Any], code: str | None = None) -> dict[str, Any] | None:
    """当前还缺哪些计算参数，做成一张表单。刷新页面后也能拿到。"""
    if not isinstance(case, dict):
        return None
    chosen = code or _code(case)
    if chosen not in _SUPPORTED:
        return None
    gaps, _calls, keys = _plan(case, chosen, set(_ACTION_ORDER), "")
    if not gaps or not keys:
        return None
    names = "和".join(
        _action_name(item) for item in _ACTION_ORDER if item in gaps
    )
    return param_gaps.form_for(keys, f"还不能计算{names}，请补充下面这些参数：")


def _save_loads(
    case: dict[str, Any],
    results: list[dict[str, Any]],
    path: Path | None,
) -> bool:
    """风、雪和组件自重都算出时，写成 loads.json。缺修订号就不写。"""
    if path is None:
        return False
    revision = case.get("revision")
    if not isinstance(revision, str) or not revision.strip():
        return False
    cases: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    for result in results:
        for item in result.get("cases") or []:
            if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
                continue
            case_row = {
                "id": str(item["id"]),
                "name": str(item["name"]),
                "value": item.get("value"),
                "unit": item.get("unit"),
            }
            if item.get("target"):
                case_row["target"] = item["target"]
            if item.get("formula_id"):
                case_row["formula_id"] = item["formula_id"]
            cases.append(case_row)
        for step in result.get("trace") or []:
            if not isinstance(step, dict):
                continue
            kept = {
                key: step[key]
                for key in ("formula_id", "clause", "expression", "substitution", "result", "unit")
                if key in step
            }
            if {"formula_id", "expression", "result", "unit"} <= set(kept):
                trace.append(kept)
    length_mm = _module_length_mm(case)
    if length_mm is not None:
        line_cases, line_trace = _beam_line_loads(cases, length_mm)
        cases.extend(line_cases)
        trace.extend(line_trace)
    document = {
        "schema_version": "1.0.0",
        "design_case_revision": revision.strip(),
        "cases": cases,
        "combinations": _combinations(cases),
        "trace": trace,
    }
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import ValidationError

    from agent.settings import ROOT

    schema = json.loads((ROOT / "contracts" / "schemas" / "loads.schema.json").read_text(encoding="utf-8"))
    try:
        Draft202012Validator(schema).validate(document)
    except ValidationError:
        return False
    target = path.parent / "loads.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True


def _line_load_text(case: dict[str, Any], results: list[dict[str, Any]]) -> str:
    flat = [item for result in results for item in (result.get("cases") or [])]
    length_mm = _module_length_mm(case)
    if length_mm is None:
        if any(_is_module_area_load(item) for item in flat):
            return "组件长度是空的，没有把面荷载转成线荷载。"
        return ""
    return "\n".join(_summary_lines(flat, length_mm))


def _module_length_mm(case: dict[str, Any]) -> float | None:
    geometry = case.get("geometry") if isinstance(case.get("geometry"), dict) else {}
    value = geometry.get("module_length_mm")
    try:
        length = float(value)
    except (TypeError, ValueError):
        return None
    if length <= 0:
        return None
    return length


def _beam_line_loads(
    area_cases: list[dict[str, Any]],
    length_mm: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    _ensure_line_load()
    from loads.tools.line_load import beam_line_cases

    return beam_line_cases(area_cases, length_mm)


def _summary_lines(area_cases: list[dict[str, Any]], length_mm: float) -> list[str]:
    _ensure_line_load()
    from loads.tools.line_load import summary_lines

    return summary_lines(area_cases, length_mm)


def _combinations(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _ensure_line_load()
    from loads.tools.combinations import strength_combinations

    return strength_combinations(cases)


def _is_module_area_load(item: dict[str, Any]) -> bool:
    _ensure_line_load()
    from loads.tools.line_load import is_module_area_load

    return is_module_area_load(item)


def _ensure_line_load() -> None:
    from agent.load_tools import _ensure_loads_path

    _ensure_loads_path()


_ACTION_ORDER = ("wind", "snow", "dead")


def _plan(
    case: dict[str, Any],
    code: str,
    actions: set[str],
    supplement: str,
) -> tuple[dict[str, list[str]], list[tuple[str, dict[str, Any]]], list[str]]:
    """返回 (缺的说法, 要算的调用, 缺的参数键)。"""
    gaps: dict[str, list[str]] = {}
    keys: list[str] = []
    calls: list[tuple[str, dict[str, Any]]] = []
    if "wind" in actions:
        missing, kwargs, wind_keys = _wind(case, code, supplement)
        if missing:
            gaps["wind"] = missing
            keys.extend(wind_keys)
        else:
            calls.append((_wind_tool(code), kwargs))
    if "snow" in actions:
        missing, kwargs, snow_keys = _snow(case, code, supplement)
        if missing:
            gaps["snow"] = missing
            keys.extend(snow_keys)
        else:
            calls.append((_snow_tool(code), kwargs))
    if "dead" in actions:
        missing, kwargs, dead_keys = _dead(case)
        if missing:
            gaps["dead"] = missing
            keys.extend(dead_keys)
        else:
            calls.append(("moduleDead", kwargs))
    # 同一个参数只留一次。
    unique: list[str] = []
    for key in keys:
        if key not in unique:
            unique.append(key)
    return gaps, calls, unique


def _wind(
    case: dict[str, Any], code: str, supplement: str
) -> tuple[list[str], dict[str, Any], list[str]]:
    site = case.get("site") if isinstance(case.get("site"), dict) else {}
    geometry = case.get("geometry") if isinstance(case.get("geometry"), dict) else {}
    missing = _Gaps()
    speed = _number(site, "wind_speed", "风速", missing)
    unit = _text(site, "wind_speed_unit", "风速单位", missing)
    averaging = _averaging(site.get("wind_speed_averaging"), supplement, code, missing)
    length = _number(geometry, "module_length_mm", "组件长度", missing)
    width = _number(geometry, "module_width_mm", "组件宽度", missing)
    clearance = _number(geometry, "ground_clearance_mm", "组件下沿离地高度", missing)
    kwargs: dict[str, Any] = {
        "wind_speed": speed,
        "wind_speed_unit": unit,
        "wind_speed_averaging": averaging,
        "module_length_mm": length,
        "module_width_mm": width,
        "ground_clearance_mm": clearance,
    }
    rows = geometry.get("arrangement_rows")
    if rows is not None:
        kwargs["arrangement_rows"] = rows
    if code == _ASCE:
        altitude = site.get("altitude_m")
        if altitude is not None:
            kwargs["altitude_m"] = altitude
    else:
        terrain = _stored_choice(site.get("terrain_category"), ("0", "I", "II", "III", "IV"))
        terrain = terrain or _parse_terrain(supplement)
        if not terrain:
            missing.add(
                "site.terrain_category",
                "地形类别不在资料表里。请按 EN 1991-1-4 表 4.1 指定 0、I、II、III 或 IV。",
            )
        else:
            kwargs["terrain_category"] = terrain
    if missing.messages:
        return missing.messages, {}, missing.keys
    return [], kwargs, []


def _snow(
    case: dict[str, Any], code: str, supplement: str
) -> tuple[list[str], dict[str, Any], list[str]]:
    site = case.get("site") if isinstance(case.get("site"), dict) else {}
    geometry = case.get("geometry") if isinstance(case.get("geometry"), dict) else {}
    missing = _Gaps()
    ground = _number(site, "snow_load", "雪荷载", missing)
    unit = _text(site, "snow_load_unit", "雪荷载单位", missing)
    kwargs: dict[str, Any] = {"snow_load": ground, "snow_load_unit": unit}
    if code == _ASCE:
        category = _text(site, "risk_category", "风险类别", missing)
        kwargs["risk_category"] = category
        width = geometry.get("module_width_mm")
        if width is not None:
            kwargs["module_width_mm"] = width
    else:
        exposure = _stored_choice(site.get("snow_exposure"), ("windswept", "normal", "sheltered"))
        exposure = exposure or _parse_exposure(supplement)
        if not exposure:
            missing.add(
                "site.snow_exposure",
                "雪荷载暴露条件不在资料表里。请指定 windswept（四周无遮挡）、normal 或 sheltered。",
            )
        else:
            kwargs["exposure"] = exposure
    if missing.messages:
        return missing.messages, {}, missing.keys
    return [], kwargs, []


def _dead(case: dict[str, Any]) -> tuple[list[str], dict[str, Any], list[str]]:
    geometry = case.get("geometry") if isinstance(case.get("geometry"), dict) else {}
    missing = _Gaps()
    weight = _number(geometry, "module_weight_kg", "组件重量", missing)
    length = _number(geometry, "module_length_mm", "组件长度", missing)
    width = _number(geometry, "module_width_mm", "组件宽度", missing)
    if missing.messages:
        return missing.messages, {}, missing.keys
    return [], {
        "module_weight_kg": weight,
        "module_length_mm": length,
        "module_width_mm": width,
    }, []


class _Gaps(list):
    """记下缺哪些参数：给人看的说法，和在表单上怎么填。"""

    def __init__(self) -> None:
        super().__init__()
        self.keys: list[str] = []

    def add(self, key: str, message: str) -> None:
        """这个参数缺了。key 是表单上要填的那一项。"""
        self.append(message)
        if key not in self.keys:
            self.keys.append(key)

    @property
    def messages(self) -> list[str]:
        return list(self)


def _averaging(value: Any, supplement: str, code: str, missing: _Gaps) -> str | None:
    required = _ASCE_AVERAGING if code == _ASCE else _EN_AVERAGING
    code_name = "ASCE 7-16" if code == _ASCE else "EN 1991-1-4"
    chosen = value if isinstance(value, str) and value.strip() else _parse_averaging(supplement)
    if chosen == required:
        return chosen
    if not chosen:
        missing.add(
            "site.wind_speed_averaging",
            f"风速时距是空的。{code_name} 要 {required}。请确认资料中的风速是哪一种时距。",
        )
    else:
        missing.add(
            "site.wind_speed_averaging",
            f"风速时距现在是 {chosen}。{code_name} 要 {required}。请确认时距，确认之前不算风荷载。",
        )
    return None


def _number(source: dict[str, Any], key: str, label: str, missing: _Gaps) -> float | None:
    value = source.get(key)
    if value is None or value == "":
        missing.add(f"site.{key}" if _is_site_key(key) else f"geometry.{key}", f"{label}是空的。")
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        missing.add(
            f"site.{key}" if _is_site_key(key) else f"geometry.{key}",
            f"{label}不是数值。",
        )
        return None


def _text(source: dict[str, Any], key: str, label: str, missing: _Gaps) -> str | None:
    value = source.get(key)
    if not isinstance(value, str) or not value.strip():
        missing.add(f"site.{key}" if _is_site_key(key) else f"geometry.{key}", f"{label}是空的。")
        return None
    return value.strip()


# 这些键在 site 里，其余的在 geometry 里。
_SITE_KEYS = frozenset(
    {
        "wind_speed",
        "wind_speed_unit",
        "wind_speed_averaging",
        "snow_load",
        "snow_load_unit",
        "risk_category",
        "terrain_category",
        "snow_exposure",
        "altitude_m",
        "design_code",
        "temperature_high_c",
        "temperature_low_c",
    }
)


def _is_site_key(key: str) -> bool:
    return key in _SITE_KEYS


def _code(case: dict[str, Any]) -> str | None:
    site = case.get("site") if isinstance(case.get("site"), dict) else {}
    code = site.get("design_code") or case.get("code_pack")
    if isinstance(code, str) and code.strip():
        return code.strip()
    return None


def _actions(intent: str) -> set[str]:
    if intent == WIND:
        return {"wind"}
    if intent == SNOW:
        return {"snow"}
    return {"wind", "snow", "dead"}


def _action_name(action: str) -> str:
    return {"wind": "风荷载", "snow": "雪荷载", "dead": "组件自重"}[action]


def _wind_tool(code: str) -> str:
    return "windASCE16" if code == _ASCE else "windEN1991"


def _snow_tool(code: str) -> str:
    return "snowASCE16" if code == _ASCE else "snowEN1991"


def _format_results(results: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for result in results:
        action = result.get("action")
        if action == "dead":
            title = "组件自重"
        else:
            kind = "风荷载" if action == "wind" else "雪荷载"
            title = f"{result.get('code')} {kind}"
        cases = result.get("cases") or []
        rows = _wind_rows(cases) if action == "wind" else [
            (str(item["name"]), f"{item['value']} {item['unit']}") for item in cases
        ]
        lines = [f"### {title}", "", *_result_table(rows)]
        assumptions = result.get("assumptions") or []
        if assumptions:
            lines.extend(["", "计算中采用的规定："])
            lines.extend(f"- {item}" for item in assumptions)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _result_table(rows: list[tuple[str, str]]) -> list[str]:
    return _markdown_table(("项目", "结果"), ("---", "---:"), rows)


def _markdown_table(
    headers: tuple[str, ...],
    align: tuple[str, ...],
    rows: list[tuple[str, ...]],
) -> list[str]:
    def line(cells: tuple[str, ...]) -> str:
        return "| " + " | ".join(_table_cell(item) for item in cells) + " |"

    return [line(headers), line(align), *(line(row) for row in rows)]


def _table_cell(value: Any) -> str:
    return str(value).replace("|", "/").replace("\n", " ").strip()


def _wind_rows(cases: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """速度风压照原样列出。每个倾角的板面风压只留最大正值和最大负值。"""
    rows: list[tuple[str, str]] = []
    by_tilt: dict[int, list[tuple[float, str]]] = {}
    for case in cases:
        case_id = str(case.get("id") or "")
        if case_id.startswith(("W_QP_", "W_QH_")):
            rows.append((str(case["name"]), f"{case['value']} {case['unit']}"))
            continue
        tilt = _tilt_of(case_id)
        if tilt is None:
            rows.append((str(case["name"]), f"{case['value']} {case['unit']}"))
            continue
        by_tilt.setdefault(tilt, []).append((float(case["value"]), str(case.get("unit") or "")))
    for tilt in sorted(by_tilt):
        values = by_tilt[tilt]
        unit = values[0][1]
        positive = [value for value, _unit in values if value > 0]
        negative = [value for value, _unit in values if value < 0]
        if positive:
            rows.append((f"板面风压（{tilt}°，最大正风压）", f"{max(positive)} {unit}"))
        if negative:
            rows.append((f"板面风压（{tilt}°，最大负风压）", f"{min(negative)} {unit}"))
    return rows


def _tilt_of(case_id: str) -> int | None:
    found = re.match(r"W_(\d+)_", case_id)
    if not found:
        return None
    return int(found.group(1))


def _supplement_text(messages: list[dict]) -> str:
    last_question = -1
    for index, item in enumerate(messages):
        if item.get("role") == "assistant" and "还不能计算" in str(item.get("content") or ""):
            last_question = index
    if last_question < 0:
        return _latest_user(messages)
    parts = [
        str(item.get("content") or "")
        for item in messages[last_question + 1 :]
        if item.get("role") == "user"
    ]
    return "\n".join(parts)


def _previous_assistant(messages: list[dict]) -> str:
    seen_user = False
    for item in reversed(messages):
        if item.get("role") == "user" and not seen_user:
            seen_user = True
            continue
        if seen_user and item.get("role") == "assistant":
            return str(item.get("content") or "")
    return ""


def _latest_user(messages: list[dict]) -> str:
    for item in reversed(messages):
        if item.get("role") == "user":
            return str(item.get("content") or "")
    return ""


def _parse_averaging(text: str) -> str | None:
    lowered = text.lower()
    for canonical, aliases in _AVERAGING:
        if any(alias.lower() in lowered for alias in aliases):
            return canonical
    return None


def _parse_terrain(text: str) -> str | None:
    found = _TERRAIN.search(text)
    if not found:
        return None
    token = found.group(1).upper()
    return "0" if token == "0" else token


def _parse_exposure(text: str) -> str | None:
    labeled = _EXPOSURE_LABELED.search(text)
    if labeled:
        return _LABELED_EXPOSURE[labeled.group(1).lower()]
    lowered = text.lower()
    for canonical, aliases in _EXPOSURE:
        if any(alias.lower() in lowered for alias in aliases):
            return canonical
    return None


def collect_updates(text: str) -> dict[str, Any]:
    """只收集这句话里写明的计算参数，不补用户没说的值。"""
    updates: dict[str, Any] = {}
    averaging = _parse_averaging(text)
    if averaging:
        updates["site.wind_speed_averaging"] = averaging
    terrain = _parse_terrain(text)
    if terrain:
        updates["site.terrain_category"] = terrain
    exposure = _parse_exposure(text)
    if exposure:
        updates["site.snow_exposure"] = exposure
    speed = _SPEED.search(text)
    if speed:
        updates["site.wind_speed"] = _number_token(speed.group(1))
        if speed.group(2):
            updates["site.wind_speed_unit"] = speed.group(2)
    speed_unit = _SPEED_UNIT.search(text)
    if speed_unit:
        updates["site.wind_speed_unit"] = speed_unit.group(1)
    snow = _SNOW_LOAD.search(text)
    if snow:
        updates["site.snow_load"] = _number_token(snow.group(1))
        unit = _snow_unit(snow.group(2))
        if unit:
            updates["site.snow_load_unit"] = unit
    snow_unit = _SNOW_UNIT.search(text)
    if snow_unit:
        parsed = _snow_unit(snow_unit.group(1))
        if parsed:
            updates["site.snow_load_unit"] = parsed
    risk = _RISK.search(text)
    if risk:
        updates["site.risk_category"] = risk.group(1).upper()
    length = _LENGTH.search(text)
    if length:
        updates["geometry.module_length_mm"] = _number_token(length.group(1))
    width = _WIDTH.search(text)
    if width:
        updates["geometry.module_width_mm"] = _number_token(width.group(1))
    clearance = _CLEARANCE.search(text)
    if clearance:
        updates["geometry.ground_clearance_mm"] = _number_token(clearance.group(1))
    weight = _WEIGHT.search(text)
    if weight:
        updates["geometry.module_weight_kg"] = _number_token(weight.group(1))
    rows = _ROWS.search(text)
    if rows:
        updates["geometry.arrangement_rows"] = _number_token(rows.group(1))
    arrangement = arrangement_columns_update(text)
    if arrangement:
        updates["geometry.arrangement_columns"] = arrangement
    pile = _PILE.search(text)
    if pile:
        updates["geometry.pile_embedment_depth_mm"] = _number_token(pile.group(1))
    high = _TEMP_HIGH.search(text)
    if high:
        updates["site.temperature_high_c"] = _number_token(high.group(1))
    low = _TEMP_LOW.search(text)
    if low:
        updates["site.temperature_low_c"] = _number_token(low.group(1))
    altitude = _ALTITUDE.search(text)
    if altitude:
        updates["site.altitude_m"] = _number_token(altitude.group(1))
    orientation = _ORIENTATION.search(text)
    if orientation:
        updates["geometry.module_orientation"] = _ORIENTATION_VALUE[orientation.group(1).lower()]
    code = _design_code(text)
    if code:
        updates["site.design_code"] = code
    grade = _STEEL_GRADE.search(text)
    if grade:
        updates["materials.steel_grade"] = _steel_grade_name(grade)
    column_grade = _COLUMN_STEEL_GRADE.search(text)
    if column_grade:
        updates["materials.column_steel_grade"] = _column_grade_name(column_grade)
    return updates


def _steel_grade_name(match: re.Match[str]) -> str:
    """把认出的主梁牌号整理成表里的名字。"""
    if match.group(1):
        return f"Q{match.group(1)}B"
    return f"S{match.group(2)}"


def _column_grade_name(match: re.Match[str]) -> str:
    """把认出的立柱牌号整理成表里的名字。"""
    number, a572 = match.group(1), match.group(2)
    if a572:
        # A572 的数字在第二个组里。
        return f"A572G R{a572}"
    return f"Q{number}"


_DESIGN_CODE_ALIASES = (
    (ASCE, ("USA(ASCE7-16)", "USA(ASCE 7-16)", "ASCE7-16", "ASCE 7-16", "ASCE7-16", "美标ASCE7-16")),
    (
        EURO,
        (
            "Europe(Eurocode 1991-4)",
            "Eurocode 1991-4",
            "Eurocode1991-4",
            "EN 1991-1-4",
            "EN1991-1-4",
            "欧标Eurocode 1991-4",
        ),
    ),
)


def _design_code(text: str) -> str | None:
    """从这句话里认出设计规范。只认用户明确说出的那一个。"""
    lowered = text.lower()
    for canonical, aliases in _DESIGN_CODE_ALIASES:
        for alias in aliases:
            if alias.lower() in lowered:
                return canonical
    return None


def _relative(project_name: str) -> str:
    if project_name:
        return f"projects/{project_name}/成果/design_case.json"
    return "design_case.json"


def _wants_calculation(text: str) -> bool:
    return any(word in text for word in ("计算", "算一下", "算风", "算雪", "算荷载"))


def _wants_edit(text: str) -> bool:
    return any(word in text for word in ("改", "补", "填", "设为", "调成", "调为", "时距", "地形", "暴露"))


def _calculation_intent(text: str) -> str:
    wind = "风" in text
    snow = "雪" in text
    if wind and snow:
        return LOADS
    if snow and not wind:
        return SNOW
    if wind and not snow:
        return WIND
    return LOADS


def _stored_choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip()
    if token in allowed:
        return token
    return None


def _number_token(token: str) -> int | float:
    value = float(token)
    if value.is_integer():
        return int(value)
    return value


def _snow_unit(token: str | None) -> str | None:
    if not token:
        return None
    if token.lower() == "psf":
        return "psf"
    return "KN/m2"
