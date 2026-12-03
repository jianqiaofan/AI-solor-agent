"""把章节块排成 Word 文档。

只用 python-docx，不做图片和图表。表格用 Word 内置样式，公式按独立段落排版。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from report import chapters as ch

# 正文的字体。中文用宋体，数字和西文用 Times New Roman。
_BODY_FONT = "宋体"
_LATIN_FONT = "Times New Roman"
_HEADING_FONT = "黑体"

# A4 纵向，页边距 25 mm。
_PAGE_WIDTH_MM = 210.0
_PAGE_HEIGHT_MM = 297.0
_MARGIN_MM = 25.0


def write_docx(blocks: list[dict[str, Any]], path: Path) -> Path:
    """把块写成一个 .docx 文件，返回写出的路径。"""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm, Pt

    document = Document()
    _setup_styles(document, Pt, Mm)
    _setup_page(document, WD_ORIENT, Mm)

    for block in blocks:
        for key, payload in block.items():
            if key == ch.HEADING:
                _heading(document, payload, Pt)
            elif key == ch.PARAGRAPH:
                _paragraph(document, payload, Pt, WD_ALIGN_PARAGRAPH)
            elif key == ch.TABLE:
                _table(document, payload, Pt, Mm)
            elif key == ch.FORMULA:
                _formula(document, payload, Pt)
            elif key == ch.NOTE:
                _note(document, payload, Pt)
            elif key == ch.TOC:
                _toc(document)
            elif key == ch.PAGE_BREAK:
                document.add_page_break()
            elif key == ch.SPACER:
                _spacer(document, payload, Pt)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(target))
    return target


# ------------------------------------------------------------------- 页面设置


def _setup_styles(document, Pt, Mm) -> None:
    normal = document.styles["Normal"]
    normal.font.name = _LATIN_FONT
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
        _BODY_FONT,
    )
    paragraph_format = normal.paragraph_format
    paragraph_format.space_after = Pt(0)
    paragraph_format.line_spacing = 1.4


def _setup_page(document, WD_ORIENT, Mm) -> None:
    section = document.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Mm(_PAGE_WIDTH_MM)
    section.page_height = Mm(_PAGE_HEIGHT_MM)
    section.top_margin = Mm(_MARGIN_MM)
    section.bottom_margin = Mm(_MARGIN_MM)
    section.left_margin = Mm(_MARGIN_MM)
    section.right_margin = Mm(_MARGIN_MM)


# --------------------------------------------------------------------- 段落


def _heading(document, payload: dict[str, Any], Pt) -> None:
    level = int(payload.get("level") or 1)
    text = str(payload.get("text") or "")
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    paragraph.paragraph_format.space_after = Pt(6)
    run = paragraph.add_run(text)
    run.bold = True
    run.font.size = Pt({1: 16, 2: 14, 3: 12}.get(level, 12))
    run.font.name = _HEADING_FONT
    run._element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
        _HEADING_FONT,
    )


def _paragraph(document, payload: dict[str, Any], Pt, WD_ALIGN_PARAGRAPH) -> None:
    text = str(payload.get("text") or "")
    align = str(payload.get("align") or "left")
    paragraph = document.add_paragraph()
    if align == "center":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "right":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    else:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    size = payload.get("size")
    if size:
        paragraph.paragraph_format.space_before = Pt(6)
        paragraph.paragraph_format.space_after = Pt(6)
    run = paragraph.add_run(text)
    if payload.get("bold"):
        run.bold = True
    if size:
        run.font.size = Pt(float(size))
    run.font.name = _LATIN_FONT
    run._element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
        _BODY_FONT,
    )


def _formula(document, payload: dict[str, Any], Pt) -> None:
    """一条计算过程：条款、公式、代入、结果。"""
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Pt(18)
    paragraph.paragraph_format.space_after = Pt(4)
    clause = str(payload.get("clause") or "").strip()
    expression = str(payload.get("expression") or "").strip()
    substitution = str(payload.get("substitution") or "").strip()
    result = str(payload.get("result") or "").strip()
    unit = str(payload.get("unit") or "").strip()
    pieces = []
    if clause:
        pieces.append(f"依据 {clause}")
    if expression:
        pieces.append(expression)
    if substitution:
        pieces.append(substitution)
    if result:
        pieces.append(f"= {result} {unit}".rstrip())
    text = "；".join(pieces) if pieces else "-"
    run = paragraph.add_run(text)
    run.font.size = Pt(10)
    run.font.name = _LATIN_FONT
    run._element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
        _BODY_FONT,
    )


def _note(document, payload: dict[str, Any], Pt) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Pt(18)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run("注：" + str(payload.get("text") or ""))
    run.font.size = Pt(10)
    run.italic = True
    run.font.name = _LATIN_FONT
    run._element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
        _BODY_FONT,
    )


def _spacer(document, payload: dict[str, Any], Pt) -> None:
    height = float(payload.get("height") or 6)
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(height)


# --------------------------------------------------------------------- 表格


def _table(document, payload: dict[str, Any], Pt, Mm) -> None:
    headers = payload.get("headers") or ()
    rows = payload.get("rows") or []
    align = payload.get("align") or ()
    widths = payload.get("widths") or ()
    if not headers:
        return
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = True
    header_cells = table.rows[0].cells
    for index, title in enumerate(headers):
        cell = header_cells[index]
        cell.text = ""
        paragraph = cell.paragraphs[0]
        paragraph.alignment = _align_of(align, index, center=True)
        run = paragraph.add_run(str(title))
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.name = _LATIN_FONT
        run._element.rPr.rFonts.set(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
            _HEADING_FONT,
        )
    for row in rows:
        cells = table.add_row().cells
        for index in range(len(headers)):
            value = row[index] if index < len(row) else ""
            cell = cells[index]
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.alignment = _align_of(align, index)
            run = paragraph.add_run(str(value))
            run.font.size = Pt(9.5)
            run.font.name = _LATIN_FONT
            run._element.rPr.rFonts.set(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia",
                _BODY_FONT,
            )
    if widths:
        _set_widths(table, widths, Mm)
    document.add_paragraph().paragraph_format.space_after = Pt(4)


def _set_widths(table, widths, Mm) -> None:
    usable = _PAGE_WIDTH_MM - 2 * _MARGIN_MM
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            if index >= len(widths):
                continue
            try:
                ratio = float(widths[index])
            except (TypeError, ValueError):
                continue
            cell.width = Mm(usable * ratio)


def _align_of(align, index: int, center: bool = False):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    value = align[index] if index < len(align) else ("center" if center else "left")
    if value == "right":
        return WD_ALIGN_PARAGRAPH.RIGHT
    if value == "center":
        return WD_ALIGN_PARAGRAPH.CENTER
    return WD_ALIGN_PARAGRAPH.LEFT


# ----------------------------------------------------------------------- 目录


def _toc(document) -> None:
    """插入一个域，Word 打开时按 F9 更新出目录。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    paragraph = document.add_paragraph()
    run = paragraph.add_run()

    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")

    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = r'TOC \o "1-3" \h \z \u'

    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")

    placeholder = OxmlElement("w:t")
    placeholder.text = "目录在 Word 中打开后按 Ctrl+A 再按 F9 更新。"

    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")

    for element in (begin, instruction, separate, placeholder, end):
        run._r.append(element)
