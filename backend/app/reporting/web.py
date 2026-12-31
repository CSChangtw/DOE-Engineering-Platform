"""Render a report as one HTML file that needs no network, for screens and phones."""

import base64
import hashlib
import json
from html import escape
from pathlib import Path

from app.reporting.document import (
    Bullets,
    Document,
    Figure,
    Heading,
    PageBreak,
    Paragraph,
    Surface,
    Table,
    clean,
)

SCRIPT = (Path(__file__).parent / "surface_view.js").read_text(encoding="utf-8")
# Only this script may run and nothing may be fetched, whatever names the user has entered.
POLICY = (
    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
    f"script-src 'sha256-{base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()}'"
)

STYLE = """
* { box-sizing: border-box; }
html { scroll-padding-top: 16px; -webkit-text-size-adjust: 100%; }
body { margin: 0; color: #191919; background: #f3f6fa; line-height: 1.7; overflow-wrap: anywhere;
  font-family: system-ui, "Noto Sans TC", "Microsoft JhengHei", "PingFang TC", sans-serif; }
header { padding: 14px 20px; color: #fff; background: #16324f; }
main { max-width: 960px; margin: 0 auto; padding: 24px 20px 60px; background: #fff; }
nav { max-width: 960px; margin: 0 auto; padding: 12px 20px; background: #eaf0f7; }
nav a { display: block; padding: 4px 0; color: #16324f; text-decoration: none; }
nav a:hover { text-decoration: underline; }
nav .l2 { display: none; }
h1, h2, h3, h4 { color: #16324f; line-height: 1.35; }
h1 { font-size: 1.8rem; margin: 0 0 16px; }
h2 { font-size: 1.4rem; margin: 40px 0 12px; padding-bottom: 6px; border-bottom: 2px solid #d5dfe9; }
h3 { font-size: 1.15rem; margin: 28px 0 8px; }
h4 { font-size: 1rem; margin: 20px 0 6px; }
p, li, td, th { white-space: pre-line; }
.note, figcaption, caption { color: #5c6670; font-size: .92rem; }
.warning { padding: 10px 12px 10px 32px; background: #fff8e6; border: 1px solid #ecd9a5; border-radius: 8px; }
.scroll { overflow-x: auto; margin: 12px 0 20px; }
table { width: 100%; border-collapse: collapse; font-size: .92rem; overflow-wrap: normal; }
caption { text-align: left; padding-bottom: 6px; }
th, td { padding: 6px 9px; border: 1px solid #bec7d1; text-align: left; vertical-align: top; min-width: 4em; }
th { color: #16324f; background: #eaf0f7; }
.n { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
figure { margin: 16px 0 24px; }
img { display: block; width: 100%; height: auto; }
.view { margin: 12px 0 20px; padding: 12px; border: 1px solid #d5dfe9; border-radius: 8px; }
.view p { margin: 0; }
canvas { display: block; width: 100%; height: 380px; cursor: grab; touch-action: pan-y; }
canvas:active { cursor: grabbing; }
output { display: block; min-height: 1.7em; font-size: .92rem; }
button { font: inherit; padding: 4px 12px; color: #16324f; background: #fff; border: 1px solid #16324f; border-radius: 6px; }
@media (min-width: 1100px) {
  body { display: grid; grid-template: auto 1fr / 280px 1fr; }
  header { grid-column: 1 / -1; }
  nav { position: sticky; top: 0; width: 280px; max-height: 100vh; overflow-y: auto; margin: 0; }
  nav .l2 { display: block; padding-left: 14px; font-size: .92rem; }
  main { width: 100%; }
}
@media print {
  @page { size: A4; margin: 18mm; }
  body { display: block; background: #fff; font-size: 10pt; }
  header { padding: 0 0 8px; color: #5c6670; background: none; }
  nav, .view { display: none; }
  main { max-width: none; padding: 0; }
  .scroll { overflow: visible; }
  .break { break-after: page; }
  h2, h3, h4, caption { break-after: avoid; }
  tr, figure { break-inside: avoid; }
}
"""


def _text(value: object) -> str:
    return escape(clean(value))


def _table(table: Table, number: int) -> str:
    kinds = [' class="n"' if numeric else "" for numeric in table.numeric]
    head = "".join(
        f'<th scope="col"{kind}>{_text(title)}</th>'
        for title, kind in zip(table.columns, kinds, strict=True)
    )
    rows = "".join(
        "<tr>"
        + "".join(f"<td{kind}>{_text(c)}</td>" for c, kind in zip(row, kinds, strict=True))
        + "</tr>\n"
        for row in table.rows
    )
    caption = f"<caption>表 {number}　{_text(table.caption)}</caption>" if table.caption else ""
    return (
        f'<div class="scroll"><table>{caption}<thead><tr>{head}</tr></thead>\n'
        f"<tbody>{rows}</tbody></table></div>"
    )


def _view(surface: Surface) -> str:
    data = json.dumps(
        {
            "labels": [clean(label) for label in surface.labels],
            "x": surface.x,
            "y": surface.y,
            "z": [
                [None if value is None else float(f"{value:.5g}") for value in row]
                for row in surface.z
            ],
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")  # a name must not be able to close the element
    name = _text(f"{surface.labels[0]}與{surface.labels[1]}")
    return (
        f'<div class="view" hidden><p><strong>可旋轉的反應曲面：{name}</strong></p>'
        '<p class="note">左右拖曳可旋轉，用滑鼠上下拖曳可改變俯仰，也可用方向鍵操作。'
        "顏色越深，預測值越高。這是模型預測值，不是實測值。</p>"
        f'<canvas tabindex="0" role="img" aria-label="{name}的 3D 反應曲面"></canvas>'
        '<output></output><button type="button">恢復視角</button>'
        f'<script type="application/json">{data}</script></div>'
    )


def render_web(document: Document, code: str) -> bytes:
    body, contents = [], []
    tables = figures = 0
    for block in document.blocks:
        match block:
            case Heading():
                key, tag = f"s{len(contents) + 1}", f"h{block.level + 1}"
                if block.level <= 2:
                    contents.append(f'<a class="l{block.level}" href="#{key}">{_text(block.text)}</a>')
                    body.append(f'<{tag} id="{key}">{_text(block.text)}</{tag}>')
                else:
                    body.append(f"<{tag}>{_text(block.text)}</{tag}>")
            case Paragraph():
                kind = ' class="note"' if block.kind == "note" else ""
                body.append(f"<p{kind}>{_text(block.text)}</p>")
            case Bullets():
                kind = ' class="warning"' if block.warning else ""
                items = "".join(f"<li>{_text(item)}</li>" for item in block.items)
                body.append(f"<ul{kind}>{items}</ul>")
            case Table():
                tables += bool(block.caption)
                body.append(_table(block, tables))
            case Figure():
                figures += 1
                picture = base64.b64encode(block.png).decode()
                caption = _text(block.caption)
                body.append(
                    f'<figure><img alt="{caption}" src="data:image/png;base64,{picture}">'
                    f"<figcaption>圖 {figures}　{caption}</figcaption></figure>"
                )
                body += [_view(surface) for surface in block.surfaces]
            case PageBreak():
                body.append('<div class="break"></div>')
    title = _text(document.title)
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{POLICY}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="author" content="{_text(document.author)}">
<title>{_text(code)}　{title}</title>
<style>{STYLE}</style>
</head>
<body>
<header>{_text(code)}　{title}</header>
<nav aria-label="目錄">{"".join(contents)}</nav>
<main>
<h1>{title}</h1>
{chr(10).join(body)}
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
    return page.encode()
