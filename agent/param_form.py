"""把设计案例里的全部参数做成一张表单。

用户说「展示设计参数」时，用这里的定义列出每一个参数：
有固定取值的用单选或下拉，其余用输入框。
每一条都带上现在的值，用户核对后按下确认就存成新的一版。

这个模块只管画表和收值，不写文件。写文件交给 case_edit。
"""

from __future__ import annotations

from typing import Any

# 控件的样子。
RADIO = "radio"
INPUT = "input"
SELECT = "select"

# 值的类型。存回去的时候按这个把用户填的字符串换成 JSON 里的类型。
TEXT = "text"
NUMBER = "number"
BOOLEAN = "boolean"
ENUM = "enum"

# 每个规范允许哪些风速时距。改了规范，时距要跟着换。
_AVERAGING_BY_CODE: dict[str | None, list[str | None]] = {
    None: [None],
    "USA(ASCE7-05)": ["3 s gust", "fastest-mile", "10 min mean", "1 h mean", None],
    "USA(ASCE7-10)": ["3 s gust", "10 min mean", "1 h mean", None],
    "USA(ASCE7-16)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Saudi(SBC301)": ["3 s gust", "10 min mean", "1 h mean", None],
    "India(IS875)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Brazil(NBR 6123)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Philippines(NSCP 2010)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Mexico(CFE Code)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Australia(AS 1170)": ["3 s gust", "10 min mean", "1 h mean", None],
    "Europe(Eurocode 1991-4)": ["10 min mean", "3 s gust", "1 h mean", None],
}

_DESIGN_CODES = [
    "USA(ASCE7-05)",
    "USA(ASCE7-10)",
    "USA(ASCE7-16)",
    "Saudi(SBC301)",
    "India(IS875)",
    "Brazil(NBR 6123)",
    "Philippines(NSCP 2010)",
    "Mexico(CFE Code)",
    "Australia(AS 1170)",
    "Europe(Eurocode 1991-4)",
]

_TERRAIN = ["0", "I", "II", "III", "IV"]
_RISK = ["I", "II", "III", "IV"]
_EXPOSURE = ["windswept", "normal", "sheltered"]
_GEOLOGICAL = ["Type 1", "Type 2", "Type 3", "Type 4"]
_CORROSION = ["C1", "C2", "C3", "C4", "C5"]
_STEEL_GRADES = ["Q355B", "Q235B", "S350", "S420", "S450", "S550"]
_COLUMN_STEEL_GRADES = ["Q235B", "Q355B", "Q420", "Q460", "A572G R50", "A572G R65"]
_MOUNTING = ["Single post", "Dual post", "Multi post", "Others"]
_MODULE_TYPE = ["Mono-facial", "Bifacial"]
_ORIENTATION = ["Portrait", "Landscape"]
_FOUNDATION = ["Ramming Pile", "Concrete Pile", "Screw Pile", "PHC Pipe Pile"]

# 参数分成几组，表单上一组一段，读起来清楚。
# 每组列出属于它的参数。
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "项目信息",
        (
            "site.client_name",
            "site.project_name",
            "site.country",
            "site.capacity_mw_dc",
            "site.remarks",
        ),
    ),
    (
        "场址坐标",
        (
            "site.latitude",
            "site.latitude_hemisphere",
            "site.longitude",
            "site.longitude_hemisphere",
            "site.altitude_m",
            "site.geological_type",
        ),
    ),
    (
        "设计条件",
        (
            "site.design_code",
            "site.wind_speed_averaging",
            "site.wind_speed",
            "site.wind_speed_unit",
            "site.risk_category",
            "site.terrain_category",
            "site.snow_load",
            "site.snow_load_unit",
            "site.snow_exposure",
            "site.seismic_load",
            "site.seismic_load_unit",
            "site.temperature_low_c",
            "site.temperature_high_c",
        ),
    ),
    (
        "组件参数",
        (
            "geometry.module_length_mm",
            "geometry.module_width_mm",
            "geometry.module_thickness_mm",
            "geometry.module_weight_kg",
            "geometry.module_power_wp",
            "geometry.modules_per_string",
            "geometry.module_type",
            "geometry.module_orientation",
        ),
    ),
    (
        "布置与基础",
        (
            "geometry.arrangement_rows",
            "geometry.arrangement_columns",
            "geometry.mounting_type",
            "geometry.foundation_type",
            "geometry.pile_embedment_depth_mm",
            "geometry.tilt_angle_deg",
            "geometry.ground_clearance_mm",
        ),
    ),
    ("材料", ("materials.corrosion_category", "materials.steel_grade", "materials.column_steel_grade")),
    (
        "资料清单",
        (
            "site.documents.module_datasheet",
            "site.documents.layout",
            "site.documents.site_geological_plan",
            "site.documents.pull_out_test_report",
            "site.documents.topographic_drawing",
            "site.documents.cable_route_plan",
        ),
    ),
)

# 每一个参数在表单上怎么填。
# key 是 design_case.json 里的位置，写回时按这个路径写。
_FIELDS: list[dict[str, Any]] = [
    # 项目信息
    {"key": "site.client_name", "label": "客户名称", "type": INPUT, "value_type": TEXT},
    {"key": "site.project_name", "label": "项目名称", "type": INPUT, "value_type": TEXT},
    {"key": "site.country", "label": "国家/地区", "type": INPUT, "value_type": TEXT},
    {"key": "site.capacity_mw_dc", "label": "直流容量", "type": INPUT, "value_type": NUMBER, "unit": "MW(DC)"},
    {"key": "site.remarks", "label": "备注", "type": INPUT, "value_type": TEXT},
    # 场址坐标
    {"key": "site.latitude", "label": "纬度", "type": INPUT, "value_type": TEXT},
    {
        "key": "site.latitude_hemisphere",
        "label": "纬度半球",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": "N", "label": "N"}, {"value": "S", "label": "S"}],
    },
    {"key": "site.longitude", "label": "经度", "type": INPUT, "value_type": TEXT},
    {
        "key": "site.longitude_hemisphere",
        "label": "经度半球",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": "E", "label": "E"}, {"value": "W", "label": "W"}],
    },
    {"key": "site.altitude_m", "label": "海拔高度", "type": INPUT, "value_type": NUMBER, "unit": "m"},
    {
        "key": "site.geological_type",
        "label": "场地类型",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _GEOLOGICAL],
    },
    # 设计条件
    {
        "key": "site.design_code",
        "label": "设计规范",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _DESIGN_CODES],
        "hint": "选 USA(ASCE7-16) 或 Europe(Eurocode 1991-4) 才能算荷载。",
    },
    {
        "key": "site.wind_speed_averaging",
        "label": "风速时距",
        "type": RADIO,
        "value_type": ENUM,
        "choices": [
            {"value": "3 s gust", "label": "3 s gust（3 秒阵风）"},
            {"value": "10 min mean", "label": "10 min mean（10 分钟平均）"},
            {"value": "1 h mean", "label": "1 h mean（1 小时平均）"},
            {"value": "fastest-mile", "label": "fastest-mile（最快 1 英里）"},
        ],
        "hint": "要跟设计规范对上。改了规范，这里可选项会跟着变。",
    },
    {"key": "site.wind_speed", "label": "风速", "type": INPUT, "value_type": NUMBER},
    {
        "key": "site.wind_speed_unit",
        "label": "风速单位",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [
            {"value": "m/s", "label": "m/s"},
            {"value": "km/h", "label": "km/h"},
            {"value": "mph", "label": "mph"},
        ],
    },
    {
        "key": "site.risk_category",
        "label": "风险类别",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _RISK],
        "hint": "ASCE 7-16 用它定雪荷载的形状系数。",
    },
    {
        "key": "site.terrain_category",
        "label": "地形类别",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _TERRAIN],
        "hint": "EN 1991-1-4 表 4.1。0 是海面，I 是开阔地，II 是乡村，III 是郊区，IV 是市区。",
    },
    {"key": "site.snow_load", "label": "雪荷载", "type": INPUT, "value_type": NUMBER},
    {
        "key": "site.snow_load_unit",
        "label": "雪荷载单位",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": "KN/m2", "label": "KN/m2"}, {"value": "psf", "label": "psf"}],
    },
    {
        "key": "site.snow_exposure",
        "label": "雪荷载暴露条件",
        "type": RADIO,
        "value_type": ENUM,
        "choices": [
            {"value": "windswept", "label": "windswept（四周无遮挡）"},
            {"value": "normal", "label": "normal（一般）"},
            {"value": "sheltered", "label": "sheltered（有遮挡）"},
        ],
        "hint": "EN 1991-1-3。决定屋顶积雪的形状系数。",
    },
    {"key": "site.seismic_load", "label": "地震作用", "type": INPUT, "value_type": NUMBER},
    {
        "key": "site.seismic_load_unit",
        "label": "地震作用单位",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": "KN/m2", "label": "KN/m2"}, {"value": "psf", "label": "psf"}],
    },
    {"key": "site.temperature_low_c", "label": "极端最低温度", "type": INPUT, "value_type": NUMBER, "unit": "°C"},
    {"key": "site.temperature_high_c", "label": "极端最高温度", "type": INPUT, "value_type": NUMBER, "unit": "°C"},
    # 组件参数
    {"key": "geometry.module_length_mm", "label": "组件长度", "type": INPUT, "value_type": NUMBER, "unit": "mm"},
    {"key": "geometry.module_width_mm", "label": "组件宽度", "type": INPUT, "value_type": NUMBER, "unit": "mm"},
    {"key": "geometry.module_thickness_mm", "label": "组件厚度", "type": INPUT, "value_type": NUMBER, "unit": "mm"},
    {"key": "geometry.module_weight_kg", "label": "组件重量", "type": INPUT, "value_type": NUMBER, "unit": "kg"},
    {"key": "geometry.module_power_wp", "label": "组件功率", "type": INPUT, "value_type": NUMBER, "unit": "Wp"},
    {"key": "geometry.modules_per_string", "label": "每串组件数", "type": INPUT, "value_type": NUMBER},
    {
        "key": "geometry.module_type",
        "label": "组件类型",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _MODULE_TYPE],
    },
    {
        "key": "geometry.module_orientation",
        "label": "组件朝向",
        "type": RADIO,
        "value_type": ENUM,
        "choices": [
            {"value": "Portrait", "label": "Portrait（竖排）"},
            {"value": "Landscape", "label": "Landscape（横排）"},
        ],
    },
    # 布置与基础
    {"key": "geometry.arrangement_rows", "label": "组件排数", "type": INPUT, "value_type": NUMBER},
    {
        "key": "geometry.arrangement_columns",
        "label": "布置列数",
        "type": INPUT,
        "value_type": TEXT,
        "hint": "每排的组件数量。多排写成 11/22 这样的形式。",
    },
    {
        "key": "geometry.mounting_type",
        "label": "支架形式",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _MOUNTING],
    },
    {
        "key": "geometry.foundation_type",
        "label": "基础类型",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _FOUNDATION],
    },
    {"key": "geometry.pile_embedment_depth_mm", "label": "桩入土深度", "type": INPUT, "value_type": NUMBER, "unit": "mm"},
    {"key": "geometry.tilt_angle_deg", "label": "组件倾角", "type": INPUT, "value_type": NUMBER, "unit": "°"},
    {"key": "geometry.ground_clearance_mm", "label": "组件下沿离地高度", "type": INPUT, "value_type": NUMBER, "unit": "mm"},
    # 材料
    {
        "key": "materials.corrosion_category",
        "label": "大气腐蚀等级",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _CORROSION],
        "hint": "ISO 9223，C1 到 C5。",
    },
    {
        "key": "materials.steel_grade",
        "label": "主梁钢构件材质",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _STEEL_GRADES],
        "hint": "决定主梁的屈服强度 fy。截面几何与材质无关，只换 fy。",
    },
    {
        "key": "materials.column_steel_grade",
        "label": "立柱钢构件材质",
        "type": SELECT,
        "value_type": ENUM,
        "choices": [{"value": item, "label": item} for item in _COLUMN_STEEL_GRADES],
        "hint": "决定立柱的屈服强度 fy。立柱查 W 形钢截面表，与主梁各查各的表。",
    },
    # 资料清单
    {"key": "site.documents.module_datasheet", "label": "组件规格书", "type": RADIO, "value_type": BOOLEAN},
    {"key": "site.documents.layout", "label": "布置图", "type": RADIO, "value_type": BOOLEAN},
    {"key": "site.documents.site_geological_plan", "label": "场地地质平面", "type": RADIO, "value_type": BOOLEAN},
    {"key": "site.documents.pull_out_test_report", "label": "拉拔试验报告", "type": RADIO, "value_type": BOOLEAN},
    {"key": "site.documents.topographic_drawing", "label": "地形图", "type": RADIO, "value_type": BOOLEAN},
    {"key": "site.documents.cable_route_plan", "label": "电缆路由图", "type": RADIO, "value_type": BOOLEAN},
]

# 布尔值的三个状态。
_BOOL_CHOICES = [
    {"value": "true", "label": "已提供"},
    {"value": "false", "label": "未提供"},
    {"value": "", "label": "未识别"},
]

# 分组名 -> 属于这一组的参数。
_BY_GROUP: dict[str, list[dict[str, Any]]] = {}
for _group, _keys in GROUPS:
    _BY_GROUP[_group] = []
for _spec in _FIELDS:
    for _group, _keys in GROUPS:
        if _spec["key"] in _keys:
            _BY_GROUP[_group].append(_spec)
            break


def all_fields() -> list[dict[str, Any]]:
    """表单上要列出的全部参数。"""
    return [dict(spec) for spec in _FIELDS]


def build(case: dict[str, Any] | None, title: str = "设计参数") -> dict[str, Any]:
    """按现在的值做出一张表单。

    返回的每一项都带上现在的值，用户不用从空白开始填。
    """
    rows = _rows(case)
    groups: list[dict[str, Any]] = []
    for group, _keys in GROUPS:
        members = [row for row in rows if row["group"] == group]
        if not members:
            continue
        groups.append({"label": group, "fields": members})
    return {
        # save 表示按下确认直接存成新的一版，不是把话填进输入框。
        "mode": "save",
        "title": title,
        "groups": groups,
        "fields": [],
        "averaging_by_code": {
            str(code): list(values) for code, values in _AVERAGING_BY_CODE.items()
        },
        "current_revision": (case or {}).get("revision") or "",
    }


def _rows(case: dict[str, Any] | None) -> list[dict[str, Any]]:
    """每个参数加上现在的值。"""
    source = case or {}
    rows: list[dict[str, Any]] = []
    for spec in _FIELDS:
        row = dict(spec)
        value = _lookup(source, spec["key"])
        row["value"] = _shown(spec, value)
        row["empty"] = value is None or value == ""
        row["group"] = _group_of(spec["key"])
        if spec.get("value_type") == BOOLEAN:
            row["choices"] = list(_BOOL_CHOICES)
        rows.append(row)
    return rows


def _group_of(key: str) -> str:
    for group, keys in GROUPS:
        if key in keys:
            return group
    return ""


def _shown(spec: dict[str, Any], value: Any) -> str:
    """现在这个值，在表单上怎么显示。"""
    if value is None:
        return ""
    if spec.get("value_type") == BOOLEAN:
        return "true" if value else "false"
    return str(value)


def coerce(spec: dict[str, Any], raw: Any) -> Any:
    """把用户填的字符串换成 design_case.json 里的类型。"""
    kind = spec.get("value_type", TEXT)
    text = "" if raw is None else str(raw).strip()
    if kind == NUMBER:
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return text
        # 整数就写成整数，文件里看着干净。
        return int(number) if number.is_integer() else number
    if kind == BOOLEAN:
        if not text:
            return None
        return text.lower() in ("true", "1", "yes", "on")
    if not text:
        return None
    return text


def coerce_all(case: dict[str, Any] | None, values: dict[str, Any]) -> dict[str, Any]:
    """把整张表单填的值换成能写进文件的类型。"""
    known = {spec["key"]: spec for spec in _FIELDS}
    out: dict[str, Any] = {}
    for key, raw in (values or {}).items():
        spec = known.get(key)
        if spec is None:
            continue
        out[key] = coerce(spec, raw)
    return out


def _lookup(target: dict[str, Any], dotted: str) -> Any:
    cursor: Any = target
    for part in dotted.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor
