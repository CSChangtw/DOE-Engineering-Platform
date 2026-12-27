"""Excel form for entering measured values, one row per specimen."""

import io
import zipfile
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.doe_engine.errors import DOEError
from app.doe_engine.factors import is_number
from app.models import Design

MAX_ROWS = 10_000
MAX_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED_BYTES = 60 * 1024 * 1024
RUN, BATCH, SPECIMEN, VALUE = "試驗順序", "拌次", "試體", "量測值"


def _factor_headers(design: Design) -> dict[str, str]:
    """Header -> factor name. The prefix keeps factor names from clashing with our columns."""
    return {
        f"因子：{factor['name']}" + (f"（{factor['unit']}）" if factor.get("unit") else ""):
        factor["name"]
        for factor in design.factors
    }


def build_worksheet(design: Design, batches: int, specimens: int) -> bytes:
    rows = design.design_size * batches * specimens
    if rows > MAX_ROWS:
        raise DOEError("DOE_INVALID_INPUT", "表單列數過多。", rows=rows, limit=MAX_ROWS)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "試驗數據"
    factors = _factor_headers(design)
    headers = [RUN, *factors, BATCH, SPECIMEN, VALUE]
    table = [headers]
    for run in design.runs:
        settings = [run.actual[name] for name in factors.values()]
        for batch in range(1, batches + 1):
            for specimen in range(1, specimens + 1):
                table.append([run.run_order, *settings, f"B{batch}", f"S{specimen}", None])
    entry = PatternFill("solid", fgColor="FFF6D6")
    for row_number, row in enumerate(table, start=1):
        for column, value in enumerate(row, start=1):
            cell = sheet.cell(row_number, column, value)
            if isinstance(value, str):
                cell.data_type = "s"  # names starting with "=" must stay text, not formulas
            if row_number == 1:
                cell.font = Font(bold=True)
            elif column == len(headers):
                cell.fill = entry
    for column, header in enumerate(headers, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = max(10, len(header) * 2 + 2)
    sheet.freeze_panes = "A2"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _label(value: Any) -> str:
    """Excel stores a typed 1 as a number; show it as "1", not "1.0"."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else str(value).strip()


def _open(content: bytes) -> list[tuple]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise DOEError("DOE_INVALID_INPUT", "檔案解壓縮後過大。")
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook["試驗數據"] if "試驗數據" in workbook.sheetnames else workbook.worksheets[0]
        rows = []
        for row in sheet.iter_rows(values_only=True):
            rows.append(row)
            if len(rows) > MAX_ROWS + 1:
                raise DOEError("DOE_INVALID_INPUT", "表單列數過多。", limit=MAX_ROWS)
        return rows
    except DOEError:
        raise
    except Exception as exc:  # openpyxl raises many types for damaged files
        raise DOEError("DOE_INVALID_INPUT", "無法讀取檔案，請使用 .xlsx 格式。") from exc


def _formula_rows(content: bytes, column: int) -> list[int]:
    """Rows with a formula in the given column."""
    workbook = load_workbook(io.BytesIO(content), read_only=True)
    sheet = workbook["試驗數據"] if "試驗數據" in workbook.sheetnames else workbook.worksheets[0]
    cells = sheet.iter_rows(min_col=column, max_col=column)
    return [number for number, row in enumerate(cells, start=1) if row and row[0].data_type == "f"]


def read_worksheet(design: Design, content: bytes) -> dict[str, Any]:
    """Return the filled rows, or reject the file listing every problem by Excel row number."""
    table = _open(content)
    headers = [_label(value) for value in table[0]] if table else []
    missing = [name for name in (RUN, BATCH, SPECIMEN, VALUE) if name not in headers]
    if missing:
        raise DOEError("DOE_INVALID_INPUT", "找不到必要欄位，請使用下載的表單。", missing=missing)
    index = {header: headers.index(header) for header in headers}
    factors = {index[h]: name for h, name in _factor_headers(design).items() if h in index}
    runs = {run.run_order: run for run in design.runs}

    rows, errors, empty, seen = [], [], set(), {}
    for number, cells in enumerate(table[1:], start=2):
        cells = [*cells, *[None] * (len(headers) - len(cells))]
        value = cells[index[VALUE]]
        if value is None or (isinstance(value, str) and not value.strip()):
            if any(cell is not None for cell in cells):
                empty.add(number)
            continue

        def problem(message: str, row: int = number) -> None:
            errors.append({"row": row, "reason": message})

        run = runs.get(cells[index[RUN]]) if is_number(cells[index[RUN]]) else None
        batch, specimen = _label(cells[index[BATCH]]), _label(cells[index[SPECIMEN]])
        if run is None:
            problem(f"設計中沒有試驗順序「{_label(cells[index[RUN]])}」")
            continue
        for column, name in factors.items():
            expected, actual = run.actual[name], cells[column]
            same = (
                abs(actual - expected) <= 1e-6 * max(abs(expected), 1e-6)
                if is_number(expected) and is_number(actual)
                else _label(actual) == _label(expected)
            )
            if not same:
                problem(f"{name} 為「{_label(actual)}」，但設計為「{_label(expected)}」，資料列可能錯位")
        if not is_number(value):
            problem(f"量測值「{_label(value)}」不是數值")
        if not batch or not specimen:
            problem("拌次與試體編號不可空白")
        elif len(batch) > 40 or len(specimen) > 40:
            problem("拌次或試體編號過長")
        elif first := seen.get((run.run_order, batch, specimen)):
            problem(f"與第 {first} 列的試驗順序、拌次、試體重複")
        seen.setdefault((run.run_order, batch, specimen), number)
        rows.append(
            {"run_order": run.run_order, "batch": batch, "specimen": specimen, "value": value}
        )
    if empty:
        # A formula that no spreadsheet program has calculated yet reads as an empty cell.
        errors += [
            {"row": number, "reason": "量測值是公式但沒有計算結果；請用 Excel 開啟並存檔，或直接填數值"}
            for number in _formula_rows(content, index[VALUE] + 1)
            if number in empty
        ]
        errors.sort(key=lambda error: error["row"])
    if errors:
        raise DOEError(
            "DOE_INVALID_INPUT", "表單內容有誤，未匯入任何資料。",
            errors=errors[:50], count=len(errors),
        )
    if not rows:
        raise DOEError("DOE_INVALID_INPUT", "表單沒有填寫任何量測值。")
    return {"rows": rows, "blank_rows": len(empty)}
