"""在模板上填 BOM 清单。

模板 `assets/bom_template.xlsx` 是现成的清单格式：
- 第 1 到 3 行是立柱（驱动立柱、非驱动立柱 1、非驱动立柱 2）
- 第 4 到 6 行是主梁（Torque Tube 1 到 3）
- 下面的檩条、连接件、紧固件、电气机械件原样保留

立柱和主梁的品种数不一定都是 3：多的往后插行，少的删掉空行，
其余的行整体跟着挪，格式和原来的模板一致。

写的时候只改立柱和主梁那几行，其他材料的规格、重量、价格一个格子都不动。
"""

from __future__ import annotations

import re
from copy import copy
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.formatting.formatting import ConditionalFormatting
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.cell_range import CellRange, MultiCellRange

from bom.rows import BomRow

# 模板文件。
TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "bom_template.xlsx"

# 清单的列。
COL_NO = 1  # 序号
COL_NAME = 2  # 名称
COL_PART = 3  # 件号
COL_SPEC = 4  # 规格
COL_LENGTH = 5  # 长度 mm
COL_UNIT = 6  # 单位
COL_QTY = 7  # 单数
COL_TOTAL_QTY = 8  # 总数
COL_MASS_PER_M = 9  # 米重
COL_UNIT_WEIGHT = 10  # 单重 kg
COL_TOTAL_WEIGHT = 11  # 总重 kg
COL_UNIT_PRICE = 12  # 单价
COL_TOTAL_PRICE = 13  # 总价
COL_MATERIAL = 14  # 材质
COL_SURFACE = 15  # 表面处理
COL_REMARK = 16  # Remark

# 模板上立柱和主梁那一段的起止行。
BLOCK_FIRST = 3
BLOCK_LAST = 8

# 清单一共多少列。
COLUMN_COUNT = 16

# 序号列和件数列的格式。
NO_FORMAT = "0"


def build_workbook(rows: list[BomRow], target: Path, template: Path | None = None) -> Path:
    """按模板生成清单，写到 target。"""
    source = Path(template or TEMPLATE)
    if not source.is_file():
        raise FileNotFoundError(f"清单模板没有找到：{source}")
    workbook = load_workbook(source)
    sheet = workbook.worksheets[0]
    _apply(sheet, rows)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)
    return target


def _apply(sheet: Any, rows: list[BomRow]) -> None:
    """把立柱和主梁的行写进去，其余的保持原样。"""
    styles = _row_styles(sheet)
    _resize(sheet, len(rows))
    for offset, row in enumerate(rows):
        _write_row(sheet, BLOCK_FIRST + offset, offset + 1, row, styles)
    _renumber(sheet, len(rows))


def _resize(sheet: Any, count: int) -> None:
    """按新的行数调整模板。

    行数多了就往后插，少了就把空行删掉。下面那些不动的材料跟着一起挪，
    格式、行高、合并单元格和条件格式都不变。
    """
    old = BLOCK_LAST - BLOCK_FIRST + 1
    delta = count - old
    if delta == 0:
        return
    donor = sheet.row_dimensions.get(BLOCK_LAST)
    if delta > 0:
        _shift_dimensions(sheet, BLOCK_FIRST + count, delta)
        _shift_merged(sheet, BLOCK_FIRST + count, delta)
        _shift_conditional(sheet, BLOCK_FIRST + count, delta)
        sheet.insert_rows(BLOCK_FIRST + count, delta)
        _fill_row_dimensions(sheet, BLOCK_FIRST + count, BLOCK_FIRST + count + delta - 1, donor)
    else:
        cut = BLOCK_FIRST + count
        _shift_dimensions(sheet, cut, delta)
        _shift_merged(sheet, cut, delta)
        _shift_conditional(sheet, cut, delta)
        sheet.delete_rows(cut, -delta)


def _shift_dimensions(sheet: Any, first: int, offset: int) -> None:
    """行高和行样式跟着行一起挪。

    往后挪时从 first 开始的行整体下移；在 first 之前的删掉，从 first + 删掉的行数
    开始的整体上移。
    """
    dimensions = sheet.row_dimensions
    moved: dict[int, Any] = {}
    for index in sorted(dimensions.keys()):
        dimension = dimensions.pop(index)
        if offset > 0:
            if index < first:
                moved[index] = dimension
            else:
                moved[index + offset] = dimension
        else:
            if index < first:
                moved[index] = dimension
            elif index < first - offset:
                # 这几行被删掉了，不要。
                continue
            else:
                moved[index + offset] = dimension
    for index, dimension in moved.items():
        dimension.index = index
        dimensions[index] = dimension


def _fill_row_dimensions(sheet: Any, first: int, last: int, donor: Any) -> None:
    """新插进来的行给上模板里的行高和行样式。"""
    if donor is None:
        return
    for index in range(first, last + 1):
        if index in sheet.row_dimensions:
            continue
        dimension = copy(donor)
        dimension.index = index
        sheet.row_dimensions[index] = dimension


def _shift_merged(sheet: Any, first: int, offset: int) -> None:
    """合并单元格跟着挪。"""
    ranges = []
    for cell_range in sheet.merged_cells.ranges:
        if cell_range.min_row >= first:
            cell_range.min_row += offset
            cell_range.max_row += offset
        ranges.append(cell_range)
    sheet.merged_cells = MultiCellRange(ranges)


def _shift_conditional(sheet: Any, first: int, offset: int) -> None:
    """条件格式的范围和公式跟着挪。

    条件格式公式里的相对引用以那一段范围的左上角为锚点，所以公式挪不挪，
    看的是左上角挪没挪。绝对引用不动。
    """
    if offset == 0:
        return
    prepared = []
    for group in sheet.conditional_formatting:
        rules = list(group.rules)
        moved_ranges = []
        for cell_range in group.sqref.ranges:
            moved_ranges.append(_moved_range(cell_range, first, offset))
        moved = MultiCellRange(moved_ranges)
        # 公式的锚点是这一段范围的左上角。左上角跟着挪了，公式里的相对引用
        # 才跟着挪；左上角没挪（范围跨过分界线），公式里的相对引用也不挪。
        origin = _origin_of(min(group.sqref.ranges, key=lambda item: item.min_row))
        anchor_moved = _origin_row(origin) >= first
        for rule in rules:
            rule.formula = [
                _translate(formula, origin, offset if anchor_moved else 0)
                for formula in (rule.formula or [])
            ]
        prepared.append((moved, rules))
    sheet.conditional_formatting._cf_rules.clear()
    for moved, rules in prepared:
        group = ConditionalFormatting(moved)
        group.rules = rules
        sheet.conditional_formatting._cf_rules[group] = rules


def _origin_of(cell_range: CellRange) -> str:
    """那一段范围的左上角。公式里的相对引用以它为锚点。"""
    column = get_column_letter(cell_range.min_col)
    return f"{column}{cell_range.min_row}"


def _origin_row(origin: str) -> int:
    """锚点所在的行号。"""
    return int("".join(ch for ch in origin if ch.isdigit()))


def _moved_range(cell_range: CellRange, first: int, offset: int) -> CellRange:
    """一段范围整体挪。跨过分界线的，起点不动、终点跟着挪。"""
    if cell_range.min_row >= first:
        return CellRange(
            min_col=cell_range.min_col,
            min_row=cell_range.min_row + offset,
            max_col=cell_range.max_col,
            max_row=cell_range.max_row + offset,
        )
    if cell_range.max_row >= first:
        return CellRange(
            min_col=cell_range.min_col,
            min_row=cell_range.min_row,
            max_col=cell_range.max_col,
            max_row=cell_range.max_row + offset,
        )
    return cell_range


def _translate(formula: str, origin: str, offset: int) -> str:
    """公式里的相对引用跟着挪，绝对引用不动。

    公式自带它引用着的那一格，用它当锚点，挪的才是它自己。
    openpyxl 存的公式不带等号，翻译时补上，译完再去掉。
    """
    text = str(formula or "")
    if not text or offset == 0:
        return text
    try:
        translated = Translator("=" + text, origin=origin).translate_formula(row_delta=offset)
    except Exception:  # noqa: BLE001  翻译不了就保持原样
        return text
    if translated.startswith("="):
        return translated[1:]
    return translated


def _row_styles(sheet: Any) -> list[dict[str, Any]]:
    """拿模板上样板行的样式，抄给每一行。"""
    styles = []
    for column in range(1, COLUMN_COUNT + 1):
        cell = sheet.cell(BLOCK_FIRST, column)
        styles.append(
            {
                "font": copy(cell.font),
                "fill": copy(cell.fill),
                "border": copy(cell.border),
                "alignment": copy(cell.alignment),
                "number_format": cell.number_format,
            }
        )
    return styles


def _write_row(
    sheet: Any,
    index: int,
    number: int,
    row: BomRow,
    styles: list[dict[str, Any]],
) -> None:
    """写一行。序号接着往下排，件号和备注留空。"""
    values = {
        COL_NO: number,
        COL_NAME: row.name,
        COL_PART: None,
        COL_SPEC: format_spec(row.spec),
        COL_LENGTH: int(round(row.length_mm)),
        COL_UNIT: row.unit,
        COL_QTY: row.qty,
        COL_TOTAL_QTY: row.qty,
        COL_MASS_PER_M: row.mass_per_m,
        COL_UNIT_WEIGHT: row.unit_weight,
        COL_TOTAL_WEIGHT: row.total_weight,
        COL_UNIT_PRICE: row.unit_price,
        COL_TOTAL_PRICE: row.total_price,
        COL_MATERIAL: row.material,
        COL_SURFACE: row.surface,
        COL_REMARK: row.remark or None,
    }
    for column in range(1, COLUMN_COUNT + 1):
        cell = sheet.cell(index, column)
        style = styles[column - 1]
        cell.value = values.get(column)
        cell.font = copy(style["font"])
        cell.fill = copy(style["fill"])
        cell.border = copy(style["border"])
        cell.alignment = copy(style["alignment"])
        cell.number_format = style["number_format"]


def _renumber(sheet: Any, count: int) -> None:
    """把第一段里没改的行接着往下编号。

    立柱和主梁占了几行，后面的檩条、连接件接着排，序号不能断。
    遇到空行就停，空行往下就是紧固件和电气机械件，它们自己从 1 开始编号。
    """
    index = BLOCK_FIRST + count
    number = count
    while index <= sheet.max_row:
        cell = sheet.cell(index, COL_NO)
        if cell.value is None:
            break
        number += 1
        cell.value = number
        cell.number_format = NO_FORMAT
        index += 1


def format_spec(name: str) -> str:
    """把截面表的型号写成清单上的规格。

    模板上主梁写 S165x2.7，立柱写 W8*10。
    """
    text = str(name or "").strip()
    octagon = re.match(r"^OCT(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)$", text, re.IGNORECASE)
    if octagon:
        return f"S{octagon.group(1)}x{octagon.group(2)}"
    wide = re.match(r"^W(\d+)X(\d+(?:\.\d+)?)$", text, re.IGNORECASE)
    if wide:
        return f"W{wide.group(1)}*{wide.group(2)}"
    return text
