"""计算书的章节编排。

把输入变成一串章节块。每块只有一个键，就是块的类型：

    {"heading": {"level": 1, "text": "..."}}
    {"paragraph": {"text": "..."}}
    {"table": {"headers": (...), "rows": [[...]], "align": (...), "widths": (...)}}
    {"formula": {"clause": ..., "expression": ..., "substitution": ..., "result": ..., "unit": ...}}
    {"note": {"text": "..."}}
    {"toc": {}}
    {"page_break": {}}
    {"spacer": {"height": 6}}

真正的排版交给 report.docx，这里只管内容和顺序。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from report.inputs import ReportInputs

# 块类型。
HEADING = "heading"
PARAGRAPH = "paragraph"
TABLE = "table"
FORMULA = "formula"
NOTE = "note"
TOC = "toc"
PAGE_BREAK = "page_break"
SPACER = "spacer"

# 设计规范对应的依据文件。计算书里的依据按本项目实际用到的规范列。
CODE_REFERENCES: dict[str, list[str]] = {
    "USA(ASCE7-16)": [
        "ASCE 7-16《Minimum Design Loads and Associated Criteria for Buildings and "
        "Other Structures》第 26 章 风荷载、第 7 章 雪荷载、第 2.3.1 节 强度设计组合",
        "AISC Shapes Database v15.0，W 形宽翼缘工字钢截面特性",
        "项目组件与支架产品技术资料（products/qizhuo30）",
    ],
    "Europe(Eurocode 1991-4)": [
        "EN 1991-1-4《Eurocode 1: Actions on structures - Part 1-4: Wind actions》",
        "EN 1991-1-3《Eurocode 1: Part 1-3: General actions - Snow loads》",
        "EN 1993-1-1《Eurocode 3: Design of steel structures - Part 1-1: General rules》",
        "AISC Shapes Database v15.0，W 形宽翼缘工字钢截面特性",
        "项目组件与支架产品技术资料（products/qizhuo30）",
    ],
}

# 计算书按国标口径组织章节，同时列出本项目实际采用的规范条文。
_COMMON_REFERENCES = [
    "GB 50017《钢结构设计标准》",
    "GB 50009《建筑结构荷载规范》",
    "GB 50797《光伏发电站设计规范》",
]

# 公式编号到小节名的映射。
_FORMULA_TITLES = {
    "dead.module": "组件自重",
    "wind.ke": "地面高度修正系数",
    "wind.qh": "速度风压",
    "wind.p": "设计风压",
    "wind.en.vb": "基本风速",
    "wind.en.qp": "峰值速度风压",
    "wind.en.we": "板面风压",
    "snow.pf": "屋面雪荷载",
    "snow.pm": "屋面雪荷载最低值",
    "snow.ps": "设计雪荷载",
    "snow.en.s": "设计雪荷载",
    "line.module": "主梁线荷载换算",
}


# --------------------------------------------------------------------- 构造


def _heading(level: int, text: str) -> dict[str, Any]:
    return {HEADING: {"level": level, "text": text}}


def _paragraph(text: str, **extra: Any) -> dict[str, Any]:
    return {PARAGRAPH: {"text": text, **extra}}


def _table(
    headers: tuple[str, ...],
    rows: list[list[str]],
    align: tuple[str, ...] = (),
    widths: tuple[float, ...] = (),
) -> dict[str, Any]:
    return {TABLE: {"headers": headers, "rows": rows, "align": align, "widths": widths}}


def _note(text: str) -> dict[str, Any]:
    return {NOTE: {"text": text}}


def _formula(
    clause: str,
    expression: str,
    substitution: str,
    result: str,
    unit: str,
) -> dict[str, Any]:
    return {
        FORMULA: {
            "clause": clause,
            "expression": expression,
            "substitution": substitution,
            "result": result,
            "unit": unit,
        }
    }


# --------------------------------------------------------------------- 主入口


def build_document(inputs: ReportInputs) -> list[dict[str, Any]]:
    """把输入编成一串章节块。"""
    blocks: list[dict[str, Any]] = []
    blocks.extend(_cover(inputs))
    blocks.append(_heading(1, "目录"))
    blocks.append({TOC: {}})
    blocks.append({PAGE_BREAK: {}})
    blocks.extend(_basis(inputs))
    blocks.extend(_overview(inputs))
    blocks.extend(_geometry(inputs))
    blocks.extend(_materials(inputs))
    blocks.extend(_loads(inputs))
    blocks.extend(_combinations(inputs))
    blocks.extend(_model(inputs))
    blocks.extend(_internal_forces(inputs))
    blocks.extend(_checks(inputs))
    blocks.extend(_conclusion(inputs))
    return blocks


# --------------------------------------------------------------------- 封面


def _cover(inputs: ReportInputs) -> list[dict[str, Any]]:
    site = inputs.site
    project = str(site.get("project_name") or "").strip() or "未命名项目"
    blocks: list[dict[str, Any]] = [
        _paragraph(project, align="center", size=22, bold=True),
        _paragraph("光伏支架结构计算书", align="center", size=36, bold=True),
        {SPACER: {"height": 12}},
    ]
    rows = [
        ["项目名称", project],
        ["客户名称", _text(site.get("client_name"))],
        ["国家/地区", _text(site.get("country"))],
        ["项目容量", _capacity(site.get("capacity_mw_dc"))],
        ["设计规范", _text(site.get("design_code")) or inputs.design_code],
        ["设计案例版本", inputs.revision or "-"],
        ["计算程序", "SAP2000"],
        ["计算日期", datetime.now().strftime("%Y-%m-%d")],
        ["编制单位", "ESET Solor 设计助手"],
    ]
    blocks.append(_table(("项目", "内容"), rows, ("center", "left"), (0.28, 0.72)))
    blocks.append({PAGE_BREAK: {}})
    return blocks


# ----------------------------------------------------------------- 一、设计依据


def _basis(inputs: ReportInputs) -> list[dict[str, Any]]:
    code = inputs.design_code
    references = list(CODE_REFERENCES.get(code, []))
    if code.startswith("USA"):
        references = references + _COMMON_REFERENCES
    blocks: list[dict[str, Any]] = [
        _heading(1, "一、设计依据"),
        _heading(2, "1.1 设计规范与标准"),
    ]
    if references:
        blocks.append(_paragraph("本计算书依据下列规范和标准编制："))
        for index, item in enumerate(references, start=1):
            blocks.append(_paragraph(f"（{index}）{item}"))
    else:
        blocks.append(
            _note(
                f"设计案例里的设计规范是「{code or '空'}」，"
                "本项目暂未建立对应的规范条款清单，下面的计算按成果文件里记录的公式和条款执行。"
            )
        )
    blocks.append(_heading(2, "1.2 项目资料"))
    documents = inputs.site.get("documents")
    documents = documents if isinstance(documents, dict) else {}
    rows = [
        [label, _yes_no(documents.get(key))]
        for label, key in (
            ("组件规格书", "module_datasheet"),
            ("布置图", "layout"),
            ("场地地质平面", "site_geological_plan"),
            ("拉拔试验报告", "pull_out_test_report"),
            ("地形图", "topographic_drawing"),
            ("电缆路由图", "cable_route_plan"),
        )
    ]
    blocks.append(_table(("资料", "是否提供"), rows, ("center", "center"), (0.6, 0.4)))
    remarks = str(inputs.site.get("remarks") or "").strip()
    if remarks:
        blocks.append(_paragraph(f"资料备注：{remarks}"))
    blocks.append(_heading(2, "1.3 计算假定与适用范围"))
    blocks.extend(_assumptions(inputs))
    return blocks


def _assumptions(inputs: ReportInputs) -> list[dict[str, Any]]:
    section = inputs.section
    lines = [
        "本计算书针对单榀光伏支架，按平面内刚架模型计算，模型由 SAP2000 建立并求解。",
        "柱脚按铰接处理，柱顶与主梁刚接；主梁与立柱连接按刚接。",
        "模型只保留支架平面内的平动和弯曲自由度，平面外不作为受力方向考虑。",
        "组件自重、风荷载和雪荷载以线荷载形式加在主梁上。",
        "风荷载和雪荷载取自本项目的荷载计算成果，计算过程见第五章。",
    ]
    check = str(section.get("check") or "").strip()
    if check:
        lines.append(check)
    return [_paragraph(f"（{index}）{text}") for index, text in enumerate(lines, start=1)]


# --------------------------------------------------------------- 二、项目概况


def _overview(inputs: ReportInputs) -> list[dict[str, Any]]:
    site = inputs.site
    geometry = inputs.geometry
    blocks: list[dict[str, Any]] = [
        _heading(1, "二、项目概况与设计条件"),
        _heading(2, "2.1 场地与气象条件"),
    ]
    rows = [
        ["项目地点", _location(site)],
        ["经纬度", _coordinate(site)],
        ["海拔", _with_unit(site.get("altitude_m"), "m")],
        ["设计规范", _text(site.get("design_code")) or inputs.design_code],
        ["基本风速", _wind_speed(site)],
        ["风速时距", _text(site.get("wind_speed_averaging"))],
        ["地面雪荷载", _snow_load(site)],
        ["风险类别", _text(site.get("risk_category"))],
        ["地形类别", _text(site.get("terrain_category"))],
        ["雪荷载暴露条件", _text(site.get("snow_exposure"))],
        ["抗震设防", _seismic(site)],
        ["温度范围", _temperature(site)],
        ["场地类型", _text(site.get("geological_type"))],
        ["大气腐蚀等级", _text(inputs.materials.get("corrosion_category"))],
    ]
    blocks.append(_table(("项目", "取值"), rows, ("center", "left"), (0.35, 0.65)))
    blocks.append(_heading(2, "2.2 光伏组件"))
    rows = [
        ["组件规格（长×宽×厚）", _module_size(geometry)],
        ["组件重量", _with_unit(geometry.get("module_weight_kg"), "kg")],
        ["组件功率", _with_unit(geometry.get("module_power_wp"), "Wp")],
        ["组件类型", _text(geometry.get("module_type"))],
        ["组件朝向", _text(geometry.get("module_orientation"))],
        ["每串组件数", _with_unit(geometry.get("modules_per_string"), "块")],
        ["布置行数", _with_unit(geometry.get("arrangement_rows"), "排")],
        ["布置列数", _text(geometry.get("arrangement_columns"))],
        ["倾角", _with_unit(geometry.get("tilt_angle_deg"), "°")],
        ["组件下沿离地高度", _with_unit(geometry.get("ground_clearance_mm"), "mm")],
    ]
    blocks.append(_table(("项目", "取值"), rows, ("center", "left"), (0.35, 0.65)))
    blocks.append(_heading(2, "2.3 基础与布置形式"))
    rows = [
        ["支架形式", _text(geometry.get("mounting_type"))],
        ["基础形式", _text(geometry.get("foundation_type"))],
        ["桩入土深度", _with_unit(geometry.get("pile_embedment_depth_mm"), "mm")],
    ]
    blocks.append(_table(("项目", "取值"), rows, ("center", "left"), (0.35, 0.65)))
    return blocks


# ----------------------------------------------------------------- 三、结构布置


def _geometry(inputs: ReportInputs) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [_heading(1, "三、结构布置与几何")]
    line = inputs.line_model
    if not line:
        blocks.append(
            _note(
                "没有读到线模文件，这一节按设计案例里的几何参数描述，"
                "立柱的具体位置以线模成果为准。"
            )
        )
        return blocks

    height = _mm(line.get("h_mm"))
    length = _mm(line.get("length_mm"))
    blocks.append(_heading(2, "3.1 计算单元与主梁"))
    blocks.append(
        _paragraph(
            f"计算单元取单榀支架。主梁沿 Y 轴布置，起点 (0, 0, {height})，"
            f"终点 (0, {length}, {height})，主梁总长 {length} mm。"
            f"支架倾角按 {_deg(line.get('tilt_angle_deg'))} 布置。"
        )
    )
    blocks.append(_heading(2, "3.2 立柱布置"))
    columns = [item for item in line.get("columns") or [] if isinstance(item, dict)]
    rows = []
    for index, column in enumerate(columns, start=1):
        notes = []
        if index == 1:
            notes.append(f"起点侧悬挑 {_mm(column.get('y_mm'))} mm")
        else:
            previous = columns[index - 2]
            gap = float(column.get("y_mm") or 0) - float(previous.get("y_mm") or 0)
            notes.append(f"与前一柱间距 {_mm(gap)} mm")
        if index == len(columns):
            total = float(line.get("length_mm") or 0)
            notes.append(f"终点侧悬挑 {_mm(total - float(column.get('y_mm') or 0))} mm")
        rows.append(
            [
                str(index),
                "驱动立柱" if column.get("kind") == "drive" else "非驱动立柱",
                _mm(column.get("y_mm")),
                height,
                "；".join(notes),
            ]
        )
    blocks.append(
        _table(
            ("编号", "类型", "Y 坐标 (mm)", "高度 (mm)", "说明"),
            rows,
            ("center", "center", "right", "right", "left"),
            (0.1, 0.16, 0.18, 0.18, 0.38),
        )
    )
    return blocks


# ------------------------------------------------------------------- 四、材料


def _materials(inputs: ReportInputs) -> list[dict[str, Any]]:
    section = inputs.section
    blocks: list[dict[str, Any]] = [
        _heading(1, "四、材料与截面"),
        _heading(2, "4.1 钢材"),
    ]
    rows = [
        [
            "主梁钢构件材质",
            _text(section.get("material")) or _text(inputs.materials.get("steel_grade")),
        ],
        ["主梁屈服强度 fy", _with_unit(section.get("fy_mpa"), "MPa")],
        [
            "立柱钢构件材质",
            _text(section.get("column_material"))
            or _text(inputs.materials.get("column_steel_grade")),
        ],
        ["立柱屈服强度 fy", _with_unit(section.get("column_fy_mpa"), "MPa")],
        ["强度设计值 φ·fy", _phi_fy(section)],
        ["钢材弹性模量 E", "206000 MPa（W 形钢 A572 按 200000 MPa）"],
        ["钢材密度", "7850 kg/m³"],
    ]
    blocks.append(_table(("项目", "取值"), rows, ("center", "left"), (0.35, 0.65)))
    available = section.get("materials_available")
    if isinstance(available, list) and available:
        blocks.append(
            _paragraph("主梁截面表可选材质：" + "、".join(str(item) for item in available))
        )
    column_available = section.get("column_materials_available")
    if isinstance(column_available, list) and column_available:
        blocks.append(
            _paragraph(
                "立柱截面表可选材质：" + "、".join(str(item) for item in column_available)
            )
        )
    blocks.append(_heading(2, "4.2 截面选型依据"))
    rows = [
        ["主梁截面表", _text(section.get("table"))],
        ["主梁截面高（对边距离）", _with_unit(section.get("across_flats_mm"), "mm")],
        ["立柱截面表", _text(section.get("column_table"))],
        ["钢构件总重（不含连接件）", _with_unit(section.get("total_mass_kg"), "kg")],
    ]
    blocks.append(_table(("项目", "取值"), rows, ("center", "left"), (0.35, 0.65)))
    blocks.append(_heading(2, "4.3 截面选型结果"))
    blocks.extend(_member_table(inputs, with_ratio=False))
    return blocks


# ------------------------------------------------------------------- 五、荷载


def _loads(inputs: ReportInputs) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [
        _heading(1, "五、荷载计算"),
        _heading(2, "5.1 荷载工况汇总"),
    ]
    rows = [
        [
            _text(item.get("id")),
            _text(item.get("name")),
            _number(item.get("value")),
            _text(item.get("unit")),
        ]
        for item in inputs.area_loads
    ]
    if rows:
        blocks.append(
            _table(
                ("编号", "荷载名称", "标准值", "单位"),
                rows,
                ("center", "left", "right", "center"),
                (0.2, 0.46, 0.18, 0.16),
            )
        )
    else:
        blocks.append(_note("荷载文件里没有组件面荷载。"))
    blocks.append(_heading(2, "5.2 荷载计算过程"))
    blocks.extend(_trace_blocks(inputs))
    blocks.append(_heading(2, "5.3 主梁线荷载换算"))
    rows = [
        [
            _text(item.get("id")),
            _text(item.get("name")),
            _number(item.get("value")),
            _text(item.get("unit")),
        ]
        for item in inputs.line_loads
    ]
    if rows:
        blocks.append(
            _table(
                ("编号", "线荷载名称", "标准值", "单位"),
                rows,
                ("center", "left", "right", "center"),
                (0.24, 0.42, 0.18, 0.16),
            )
        )
        blocks.append(
            _paragraph(
                "组件长度方向的中线与主梁轴线对齐，"
                "所以主梁每沿轴线 1 m 承受的线荷载等于这一米组件长度上的面荷载，"
                "即线荷载 = 面荷载 × 组件长度。"
            )
        )
    else:
        blocks.append(_note("荷载文件里没有主梁线荷载。"))
    return blocks


def _trace_blocks(inputs: ReportInputs) -> list[dict[str, Any]]:
    """把荷载计算的追溯过程按公式分组列出。"""
    blocks: list[dict[str, Any]] = []
    order: list[str] = []
    grouped: dict[str, list[dict[str, Any]]] = {}
    for step in inputs.trace:
        formula_id = str(step.get("formula_id") or "")
        if formula_id not in grouped:
            grouped[formula_id] = []
            order.append(formula_id)
        grouped[formula_id].append(step)
    if not order:
        blocks.append(_note("荷载文件里没有记录计算过程。"))
        return blocks
    for formula_id in order:
        blocks.append(_heading(3, _FORMULA_TITLES.get(formula_id, formula_id)))
        for step in grouped[formula_id]:
            blocks.append(
                _formula(
                    _text(step.get("clause")),
                    _text(step.get("expression")),
                    _text(step.get("substitution")),
                    _number(step.get("result")),
                    _text(step.get("unit")),
                )
            )
    return blocks


# ----------------------------------------------------------------- 六、荷载组合


def _combinations(inputs: ReportInputs) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [_heading(1, "六、荷载组合")]
    basis = str(inputs.section.get("combination_basis") or "").strip()
    if basis:
        blocks.append(_paragraph(f"组合依据：{basis}。"))
    rows = [
        [_text(combo.get("id")), _combination_formula(combo)]
        for combo in inputs.combinations
    ]
    if rows:
        blocks.append(
            _table(
                ("组合编号", "组合表达式"),
                rows,
                ("center", "left"),
                (0.3, 0.7),
            )
        )
    else:
        blocks.append(_note("荷载文件里没有荷载组合。"))
    return blocks


# ------------------------------------------------------------- 七、计算模型


def _model(inputs: ReportInputs) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [
        _heading(1, "七、计算模型与边界条件"),
        _heading(2, "7.1 模型说明"),
        _paragraph(
            "采用 SAP2000 建立平面刚架模型。杆件为 SAP2000 的 Frame 单元，"
            "节点为 Cartesian 节点。模型按线模给出的主梁与立柱中心线建立，"
            "每根主梁按立柱位置分段，每段可独立选用截面。"
        ),
        _heading(2, "7.2 边界条件"),
        _table(
            ("部位", "约束方式"),
            [
                ["柱脚", "铰接（平动约束，转角释放）"],
                ["柱顶与主梁", "刚接"],
                ["主梁分段", "按立柱位置连续"],
                ["平面外自由度", "不激活"],
            ],
            ("center", "left"),
            (0.3, 0.7),
        ),
        _heading(2, "7.3 荷载施加方式"),
        _paragraph(
            "各荷载工况以均布线荷载的形式加在主梁上，方向为全局竖向。"
            "钢构件自重按程序的构件自重计入组件自重工况，一起参与组合。"
        ),
    ]
    model_file = _text(inputs.analysis.get("model_file"))
    if model_file:
        blocks.append(_paragraph(f"SAP2000 模型文件：{model_file}"))
    return blocks


# --------------------------------------------------------------- 八、内力计算


def _internal_forces(inputs: ReportInputs) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [
        _heading(1, "八、内力计算结果"),
        _paragraph(
            "内力取全部工况和组合里绝对值最大的值，保留正负号。"
            "下表按杆件列出控制内力。N 为轴力，Vy、Vz 为剪力，"
            "My、Mz 为弯矩，单位 kN 和 kN·m。"
        ),
    ]
    rows = []
    for member in inputs.members:
        forces = member.get("forces")
        forces = forces if isinstance(forces, dict) else {}
        design = inputs.design_member(str(member.get("id")))
        rows.append(
            [
                _text(member.get("id")),
                _role(design.get("role"), str(member.get("id"))),
                _number(member.get("length")),
                _text(member.get("section")),
                _number(forces.get("N")),
                _number(forces.get("Vy")),
                _number(forces.get("Vz")),
                _number(forces.get("My")),
                _number(forces.get("Mz")),
                _text(design.get("governing")),
            ]
        )
    if rows:
        blocks.append(
            _table(
                (
                    "编号",
                    "构件",
                    "长度 (m)",
                    "截面",
                    "N (kN)",
                    "Vy (kN)",
                    "Vz (kN)",
                    "My (kN·m)",
                    "Mz (kN·m)",
                    "控制工况",
                ),
                rows,
                (
                    "center",
                    "center",
                    "right",
                    "center",
                    "right",
                    "right",
                    "right",
                    "right",
                    "right",
                    "center",
                ),
                (0.08, 0.09, 0.09, 0.14, 0.09, 0.09, 0.09, 0.1, 0.1, 0.13),
            )
        )
    else:
        blocks.append(_note("分析结果里没有杆件内力。"))
    return blocks


# --------------------------------------------------------------- 九、强度验算


def _checks(inputs: ReportInputs) -> list[dict[str, Any]]:
    section = inputs.section
    blocks: list[dict[str, Any]] = [
        _heading(1, "九、强度验算"),
        _heading(2, "9.1 验算方法"),
    ]
    check = str(section.get("check") or "").strip()
    if check:
        blocks.append(_paragraph(check))
    else:
        blocks.append(
            _paragraph(
                "按截面强度验算：每个输出点、每个工况或组合各算一次，取最大值。"
                "正应力 σ = |N|/A + √(M2²+M3²)/W，剪应力 τ = √(V2²+V3²)/As + |T|/Wt，"
                "应力比 = √(σ²+3τ²)/(φ·fy)，φ = 0.9。"
            )
        )
    blocks.append(
        _table(
            ("项目", "取值"),
            [
                ["选型时的应力比上限", _number(section.get("select_limit"))],
                ["验收时的应力比上限", _number(section.get("accept_limit"))],
            ],
            ("center", "left"),
            (0.5, 0.5),
        )
    )
    blocks.append(_heading(2, "9.2 验算结果"))
    blocks.extend(_member_table(inputs))
    blocks.append(_heading(2, "9.3 选型迭代过程"))
    rounds = [item for item in section.get("rounds") or [] if isinstance(item, dict)]
    if rounds:
        rows = []
        for item in rounds:
            ratios = item.get("ratios")
            ratios = ratios if isinstance(ratios, dict) else {}
            worst_id, worst_ratio = "", 0.0
            for member_id, ratio in ratios.items():
                try:
                    value = float(ratio)
                except (TypeError, ValueError):
                    continue
                if value > worst_ratio:
                    worst_id, worst_ratio = str(member_id), value
            sections = item.get("sections")
            used = (
                sorted({str(value) for value in sections.values()})
                if isinstance(sections, dict)
                else []
            )
            rows.append(
                [
                    _number(item.get("round")),
                    "、".join(used),
                    _number(worst_ratio),
                    worst_id,
                ]
            )
        blocks.append(
            _table(
                ("轮次", "选用截面", "最大应力比", "控制杆件"),
                rows,
                ("center", "left", "right", "center"),
                (0.12, 0.48, 0.2, 0.2),
            )
        )
    else:
        blocks.append(_note("选型成果里没有记录迭代过程。"))
    return blocks


def _member_table(inputs: ReportInputs, with_ratio: bool = True) -> list[dict[str, Any]]:
    """杆件明细表：编号、构件、截面、长度、单米重、重量、应力比。"""
    rows = []
    for design in inputs.design_members:
        member_id = _text(design.get("id"))
        row = [
            member_id,
            _role(design.get("role"), member_id),
            _text(design.get("section")),
            _number(design.get("length_m")),
            _number(design.get("mass_kg_per_m")),
            _number(design.get("mass_kg")),
        ]
        if with_ratio:
            row.append(_number(_member_ratio(inputs, member_id, design)))
        rows.append(row)
    if not rows:
        return [_note("选型成果里没有杆件明细。")]
    headers = (
        "编号",
        "构件",
        "截面",
        "长度 (m)",
        "单米重 (kg/m)",
        "重量 (kg)",
    )
    widths = (0.12, 0.12, 0.24, 0.13, 0.13, 0.13)
    align = ("center", "center", "center", "right", "right", "right")
    if with_ratio:
        headers = headers + ("应力比",)
        widths = widths + (0.13,)
        align = align + ("right",)
    return [
        _table(
            headers,
            rows,
            align,
            widths,
        )
    ]


# ------------------------------------------------------------------- 十、结论


def _conclusion(inputs: ReportInputs) -> list[dict[str, Any]]:
    passed = inputs.check_status == "passed"
    section = inputs.section
    blocks: list[dict[str, Any]] = [_heading(1, "十、结论")]
    worst = _worst_ratio(inputs)
    if worst is None:
        verdict = "本次没有取到杆件应力比，无法给出合格判定。"
    elif passed:
        verdict = f"本次结构计算全部杆件的应力比均不超过 {worst:.3f}，满足设计要求。"
    else:
        verdict = (
            f"本次结构计算最大应力比为 {worst:.3f}，超过验收限值 1.0，"
            "不满足设计要求，需要调整截面或布置后重新计算。"
        )
    blocks.append(_paragraph(verdict))
    blocks.append(
        _table(
            ("项目", "取值"),
            [
                ["计算程序", "SAP2000"],
                ["计算状态", "设计合格" if passed else "设计不合格"],
                ["最大应力比", _number(worst)],
                ["钢构件总重（不含连接件）", _with_unit(section.get("total_mass_kg"), "kg")],
                ["主梁截面高（对边距离）", _with_unit(section.get("across_flats_mm"), "mm")],
                ["主梁材质", _text(section.get("material"))],
                ["立柱材质", _text(section.get("column_material"))],
            ],
            ("center", "left"),
            (0.4, 0.6),
        )
    )
    message = str(section.get("message") or "").strip()
    if message:
        blocks.append(_note(message))
    blocks.append(_heading(2, "10.1 未包含的内容"))
    blocks.append(
        _table(
            ("项目", "说明"),
            [
                ["立柱整体稳定", "未验算压弯构件的整体稳定，长细比和稳定系数没有校核。"],
                ["板件局部屈曲", "未验算板件局部屈曲，宽厚比没有校核。"],
                ["连接节点", "螺栓、焊缝和节点板未验算。"],
                ["基础", "桩基承载力、抗拔和抗倾覆未验算，需要地勘资料和拉拔试验报告。"],
                ["地震作用", "本项目的地震参数未纳入计算。"],
                ["温度作用", "本项目的温度作用未纳入计算。"],
            ],
            ("center", "left"),
            (0.25, 0.75),
        )
    )
    blocks.append(_heading(2, "10.2 施工与使用建议"))
    for text in (
        "钢构件进场应核对材质证明书，材质牌号与本计算书一致。",
        "主梁壁厚按第 4.3 节的选型结果执行，同一支架主梁截面高统一。",
        "立柱与主梁的连接、主梁分段处的连接按产品标准做法执行并做抽检。",
        "立柱垂直度和组件安装平整度应在施工中控制，累积偏差不应超过设计假定。",
        "光伏阵列应定期检查连接件松动、构件变形和腐蚀情况。",
    ):
        blocks.append(_paragraph(f"（{text}）"))
    return blocks


# ------------------------------------------------------------------- 小工具


def _worst_ratio(inputs: ReportInputs) -> float | None:
    best: float | None = None
    for member in inputs.members:
        try:
            value = float(member.get("ratio"))
        except (TypeError, ValueError):
            continue
        if value < 0:
            continue
        if best is None or value > best:
            best = value
    return best


def _member_ratio(
    inputs: ReportInputs, member_id: str, design: dict[str, Any]
) -> float | None:
    """一根杆件的应力比。

    选型成果里有就用选型的，没有就看分析结果里的。分析结果里也没有就返回空。
    """
    for source in (design,):
        try:
            value = float(source.get("ratio"))
        except (TypeError, ValueError):
            continue
        return value
    for member in inputs.members:
        if str(member.get("id")) != member_id:
            continue
        try:
            return float(member.get("ratio"))
        except (TypeError, ValueError):
            return None
    return None


def _role(role: Any, member_id: str) -> str:
    if role == "beam":
        return "主梁"
    if role == "column":
        return "立柱"
    if member_id.startswith("B"):
        return "主梁"
    if member_id.startswith("C"):
        return "立柱"
    return "杆件"


def _combination_formula(combo: dict[str, Any]) -> str:
    parts = []
    for item in combo.get("factors") or []:
        if not isinstance(item, dict):
            continue
        try:
            factor = float(item.get("factor"))
        except (TypeError, ValueError):
            continue
        name = str(item.get("case_id") or "").removesuffix("_LINE")
        parts.append(f"{factor:g}{name}")
    return " + ".join(parts) if parts else "-"


def _phi_fy(section: dict[str, Any]) -> str:
    phi = section.get("phi")
    fy = section.get("fy_mpa")
    if phi is None or fy is None:
        return "-"
    try:
        return f"{float(phi) * float(fy):.1f} MPa"
    except (TypeError, ValueError):
        return "-"


def _location(site: dict[str, Any]) -> str:
    parts = [
        str(site.get("country") or "").strip(),
        str(site.get("project_name") or "").strip(),
    ]
    return "，".join(item for item in parts if item) or "-"


def _coordinate(site: dict[str, Any]) -> str:
    longitude = str(site.get("longitude") or "").strip()
    latitude = str(site.get("latitude") or "").strip()
    if not longitude and not latitude:
        return "-"
    east = str(site.get("longitude_hemisphere") or "").strip()
    north = str(site.get("latitude_hemisphere") or "").strip()
    parts = []
    if longitude:
        parts.append(f"{longitude} {east}".strip())
    if latitude:
        parts.append(f"{latitude} {north}".strip())
    return "，".join(parts) if parts else "-"


def _wind_speed(site: dict[str, Any]) -> str:
    value = site.get("wind_speed")
    unit = str(site.get("wind_speed_unit") or "").strip()
    if value is None:
        return "-"
    return f"{_number(value)} {unit}".strip()


def _snow_load(site: dict[str, Any]) -> str:
    value = site.get("snow_load")
    unit = str(site.get("snow_load_unit") or "").strip()
    if value is None:
        return "-"
    return f"{_number(value)} {unit}".strip()


def _seismic(site: dict[str, Any]) -> str:
    value = site.get("seismic_load")
    unit = str(site.get("seismic_load_unit") or "").strip()
    if value is None:
        return "-"
    return f"{_number(value)} {unit}".strip()


def _temperature(site: dict[str, Any]) -> str:
    low = site.get("temperature_low_c")
    high = site.get("temperature_high_c")
    if low is None and high is None:
        return "-"
    low_text = "-" if low is None else _number(low)
    high_text = "-" if high is None else _number(high)
    return f"{low_text} ~ {high_text} °C"


def _module_size(geometry: dict[str, Any]) -> str:
    length = geometry.get("module_length_mm")
    width = geometry.get("module_width_mm")
    thick = geometry.get("module_thickness_mm")
    if length is None or width is None:
        return "-"
    text = f"{_number(length)} × {_number(width)}"
    if thick is not None:
        text += f" × {_number(thick)}"
    return text + " mm"


def _capacity(value: Any) -> str:
    if value is None:
        return "-"
    return f"{_number(value)} MW(DC)"


def _yes_no(value: Any) -> str:
    if value is True:
        return "已提供"
    if value is False:
        return "未提供"
    return "未识别"


def _text(value: Any) -> str:
    if value is None:
        return "-"
    text = str(value).strip()
    return text if text else "-"


def _number(value: Any) -> str:
    if value is None:
        return "-"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == 0:
        return "0"
    if abs(number - round(number)) < 1e-9:
        return str(int(round(number)))
    return f"{number:.4f}".rstrip("0").rstrip(".")


def _with_unit(value: Any, unit: str) -> str:
    if value is None:
        return "-"
    return f"{_number(value)} {unit}"


def _mm(value: Any) -> str:
    if value is None:
        return "-"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 0.05:
        return str(int(round(number)))
    return f"{number:.1f}"


def _deg(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):g}°"
    except (TypeError, ValueError):
        return str(value)
