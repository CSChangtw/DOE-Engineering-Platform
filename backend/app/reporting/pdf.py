"""Render a report as a PDF file with embedded fonts."""

import io
import logging
import re

from fpdf import FPDF
from fpdf.fonts import FontFace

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
from app.reporting.fonts import font_files

# A unit that must not be split: a run of Latin text or one other character, together with
# the punctuation that may not start or end a line.
_UNIT = re.compile(
    r"[（「『《]*(?:[!-~\u00a0-\u02ff\u0370-\u03ff]+|[^\s])[）」』》，。；：、？！％]*|\s+"
)

NAVY, INK, MUTED, LINE = (22, 50, 79), (25, 25, 25), (92, 102, 112), (190, 199, 209)

# Building font subsets logs many lines that mean nothing to an operator.
logging.getLogger("fontTools").setLevel(logging.ERROR)


class _Pdf(FPDF):
    def __init__(self, heading: str):
        super().__init__(format="A4")
        self.heading = heading
        names = []
        for index, path in enumerate(font_files()):
            names.append(f"font{index}")
            self.add_font(names[-1], fname=path)
        self.set_fallback_fonts(names[1:], exact_match=False)
        self.set_margins(20, 20)
        self.set_auto_page_break(True, 20)

    def write_text(self, text: str, size: float, color=INK, *, indent: float = 0, **options):
        self.set_font("font0", size=size)
        self.set_text_color(*color)
        self.set_x(self.l_margin + indent)
        text = self._wrap(text, self.epw - indent - 2 * self.c_margin - 0.1)
        self.multi_cell(
            0, size * 0.56, text, align="L", new_x="LMARGIN", new_y="NEXT", **options
        )

    def _wrap(self, text: str, width: float) -> str:
        """Break lines between Chinese characters too; fpdf2 only prefers spaces."""
        lines = []
        for paragraph in text.split("\n"):
            line = ""
            for unit in _UNIT.findall(paragraph):
                if line and self.get_string_width(line + unit.rstrip()) > width:
                    lines.append(line.rstrip())
                    line = ""
                line += unit if line else unit.lstrip()
            lines.append(line)
        return "\n".join(lines)

    def header(self):
        self.set_y(10)
        self.set_font("font0", size=8)
        self.set_text_color(*MUTED)
        title = self.heading
        while self.get_string_width(title) > self.epw and len(title) > 1:
            title = title[:-2] + "…"
        self.cell(0, 5, title)
        self.set_y(self.t_margin)

    def footer(self):
        self.set_y(-14)
        self.set_font("font0", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, f"第 {self.page_no()} 頁，共 {{nb}} 頁", align="C")


def _table(pdf: _Pdf, table: Table) -> None:
    columns = len(table.columns)
    size = 9 if columns <= 7 else 8 if columns <= 9 else 7
    pdf.set_font("font0", size=size)
    pdf.set_text_color(*INK)
    pdf.set_draw_color(*LINE)
    with pdf.table(
        col_widths=tuple(table.widths()),
        text_align=tuple("RIGHT" if numeric else "LEFT" for numeric in table.numeric),
        headings_style=FontFace(emphasis="", color=NAVY, fill_color=(234, 240, 247)),
        line_height=size * 0.5,
        padding=1,
    ) as grid:
        for row in [table.columns, *table.rows]:
            grid.row(row)
    pdf.ln(5)


def render_pdf(document: Document, code: str) -> bytes:
    pdf = _Pdf(clean(f"{code}　{document.title}"))
    pdf.set_title(clean(document.title))
    pdf.set_author(clean(document.author))
    pdf.set_lang("zh-TW")
    pdf.add_page()
    pdf.write_text(clean(document.title), 22, NAVY)
    pdf.ln(4)
    tables = figures = 0
    for block in document.blocks:
        match block:
            case Heading():
                size = {1: 16, 2: 13, 3: 11.5}[block.level]
                # Keep a heading together with the first lines below it.
                if pdf.will_page_break(size + 25):
                    pdf.add_page()
                pdf.ln(3)
                pdf.start_section(clean(block.text), level=block.level - 1)
                pdf.write_text(clean(block.text), size, NAVY)
                pdf.ln(1.5)
            case Paragraph():
                note = block.kind == "note"
                pdf.write_text(clean(block.text), 9 if note else 10.5, MUTED if note else INK)
                pdf.ln(2)
            case Bullets():
                pdf.set_fill_color(255, 248, 230)
                for item in block.items:
                    pdf.write_text(f"• {clean(item)}", 10, indent=3, fill=block.warning)
                    pdf.ln(0.8)
                pdf.set_fill_color(255)  # tables would use it too
                pdf.ln(2)
            case Table():
                if pdf.will_page_break(30):
                    pdf.add_page()
                if block.caption:
                    tables += 1
                    pdf.write_text(clean(f"表 {tables}　{block.caption}"), 9.5, MUTED)
                    pdf.ln(1)
                _table(pdf, block)
            case Figure():
                figures += 1
                pdf.image(io.BytesIO(block.png), w=pdf.epw, alt_text=clean(block.caption))
                pdf.ln(1)
                pdf.write_text(clean(f"圖 {figures}　{block.caption}"), 9.5, MUTED)
                pdf.ln(4)
            case PageBreak():
                pdf.add_page()
    return bytes(pdf.output())
