"""Fill in a downloaded worksheet: fill_worksheet.py SOURCE GOOD BAD"""

import sys

from openpyxl import load_workbook

source, good, bad = sys.argv[1:]
book = load_workbook(source)
sheet = book.active
last = sheet.max_column
for number, row in enumerate(sheet.iter_rows(min_row=2)):
    row[-1].value = 40 + number % 7
book.save(good)
sheet.cell(2, last).value = "壞"
book.save(bad)
