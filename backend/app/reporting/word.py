"""Render a report as a Word file."""

import io
from typing import Any

from docx import Document as new_document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.reporting.document import (
    Bullets,
    Document,
    Figure,
    Heading,
    PageBreak,
    Paragraph,
    Table,
    clean,
)

FONT = "Microsoft JhengHei"
WIDTH = 17.0  # cm between the margins of an A4 page
NAVY, MUTED, WARNING = RGBColor(0x16, 0x32, 0x4F), RGBColor(0x5C, 0x66, 0x70), "FFF8E6"


def _element(tag: str, **attributes: str) -> Any:
    element = OxmlElement(tag)
    for name, value in attributes.items():
        element.set(qn(f"w:{name}"), value)
    return element


def _set_font(style: Any, size: float, color: RGBColor | None = None) -> None:
    style.font.name = FONT
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for name in list(fonts.attrib):
        if "Theme" in name:
            del fonts.attrib[name]
    for name in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{name}"), FONT)
    style.font.size = Pt(size)
    if color is not None:
        style.font.color.rgb = color


def _field(paragraph: Any, code: str) -> None:
    for kind in ("begin", None, "end"):
        run = paragraph.add_run()
        if kind:
            run._r.append(_element("w:fldChar", fldCharType=kind))
        else:
            text = _element("w:instrText")
            text.text = code
            run._r.append(text)


def _table(word: Any, table: Table) -> None:
    grid = word.add_table(rows=len(table.rows) + 1, cols=len(table.columns), style="Table Grid")
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    grid.autofit = False
    weights = table.widths()
    widths = [Cm(WIDTH * weight / sum(weights)) for weight in weights]
    for column, width in zip(grid.columns, widths, strict=True):
        column.width = width
    size = Pt(9 if len(widths) <= 7 else 8 if len(widths) <= 9 else 7)
    cells = iter(grid._cells)  # looking cells up one by one is slow in long tables
    for number, row in enumerate([table.columns, *table.rows]):
        properties = grid.rows[number]._tr.get_or_add_trPr() if number == 0 else None
        if properties is not None:
            properties.append(_element("w:cantSplit"))
            properties.append(_element("w:tblHeader"))
        for text, width, numeric in zip(row, widths, table.numeric, strict=True):
            cell = next(cells)
            cell.width = width
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_before = Pt(2)
            paragraph.paragraph_format.space_after = Pt(2)
            if numeric:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            run = paragraph.add_run(text)
            run.font.size = size
            if number == 0:
                run.font.bold = True
                cell._tc.get_or_add_tcPr().append(
                    _element("w:shd", val="clear", color="auto", fill="EAF0F7")
                )
    word.add_paragraph().paragraph_format.space_after = Pt(4)


def render_word(document: Document, code: str) -> bytes:
    word = new_document()
    section = word.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(2)
    _set_font(word.styles["Normal"], 10.5)
    word.styles["Normal"].paragraph_format.space_after = Pt(6)
    _set_font(word.styles["Title"], 24, NAVY)
    _set_font(word.styles["Caption"], 9.5, MUTED)
    word.styles["Caption"].font.bold = False
    for level, size in ((1, 16), (2, 13), (3, 11.5)):
        _set_font(word.styles[f"Heading {level}"], size, NAVY)
    properties = word.core_properties
    properties.title, properties.author = clean(document.title), clean(document.author)
    properties.comments = ""

    section.header.paragraphs[0].text = clean(f"{code}　{document.title}")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("第 ")
    _field(footer, "PAGE")
    footer.add_run(" 頁，共 ")
    _field(footer, "NUMPAGES")
    footer.add_run(" 頁")

    word.add_paragraph(clean(document.title), style="Title")
    tables = figures = 0
    for block in document.blocks:
        match block:
            case Heading():
                word.add_heading(clean(block.text), block.level)
            case Paragraph():
                paragraph = word.add_paragraph()
                run = paragraph.add_run(clean(block.text))
                if block.kind == "note":
                    run.font.color.rgb, run.font.size = MUTED, Pt(9.5)
            case Bullets():
                for item in block.items:
                    paragraph = word.add_paragraph(clean(item), style="List Bullet")
                    if block.warning:  # the format requires shading before spacing
                        paragraph._p.get_or_add_pPr().append(
                            _element("w:shd", val="clear", color="auto", fill=WARNING)
                        )
                    paragraph.paragraph_format.space_after = Pt(2)
            case Table():
                if block.caption:
                    tables += 1
                    caption = word.add_paragraph(
                        clean(f"表 {tables}　{block.caption}"), style="Caption"
                    )
                    caption.paragraph_format.keep_with_next = True
                _table(word, block)
            case Figure():
                figures += 1
                word.add_picture(io.BytesIO(block.png), width=Cm(WIDTH))
                word.paragraphs[-1].paragraph_format.keep_with_next = True
                word.add_paragraph(clean(f"圖 {figures}　{block.caption}"), style="Caption")
            case PageBreak():
                word.add_page_break()
    buffer = io.BytesIO()
    word.save(buffer)
    return buffer.getvalue()
