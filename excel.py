"""Workbook building for the data the app exports.

The exports used to be csv.writer output: a header row, some rows, and for
payroll a TOTALS line padded with eighteen empty strings to reach the right
column. Opened in Excel that is naked text — money in a column that sorts
alphabetically, a header that scrolls away on the second screen of rows,
and columns narrow enough to show ####.

Everything here is layout. The numbers come from the same code the screens
use; nothing is recalculated on the way out, because an export that does
its own arithmetic is an export that can disagree with the app.

openpyxl rather than pandas or xlsxwriter: it reads as well as writes, so
the tests open the finished file and assert on real cells instead of
trusting that the writer did what it was told.
"""
import re
from copy import copy

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# One accent, the app's own, and greys that print legibly in mono.
ACCENT = '1E40AF'
HEADER_BG = 'F1F5F9'
RULE = 'CBD5E1'
MUTED = '64748B'

# Indian digit grouping is 2,2,3 — ₹12,34,567 and not ₹1,234,567. Excel
# takes the pattern literally, so this is written out rather than relying
# on a locale the opener's machine may not have.
MONEY = '[$₹-en-IN]##,##,##0.00'
MONEY_0 = '[$₹-en-IN]##,##,##0'
DATE = 'dd-mmm-yyyy'

_thin = Side(style='thin', color=RULE)
BORDER = Border(bottom=_thin)


def _title_block(ws, title, subtitle, company, width):
    """The three lines above the table: who, what, and when.

    An exported file outlives the screen it came from. A month-end payroll
    sheet mailed to an accountant has to say which company and which month
    it is without the covering email.
    """
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=width)
    cell = ws.cell(row=1, column=1, value=(company or 'SmartWorker'))
    cell.data_type = 's'
    cell.font = Font(size=15, bold=True, color=ACCENT)

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=width)
    cell = ws.cell(row=2, column=1, value=title)
    cell.font = Font(size=11, bold=True)

    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=width)
    cell = ws.cell(row=3, column=1, value=subtitle)
    cell.font = Font(size=9, italic=True, color=MUTED)
    ws.row_dimensions[1].height = 21
    ws.row_dimensions[3].height = 14
    return 5                      # first body row: 4 is left blank


def words(value):
    """For a CSV: what a person typed, as words and never as a sum.

    Excel takes a cell that begins with = + - or @ for something to work out.
    A name typed "=1+1" came out as 2, and one written on purpose could make
    the owner's computer fetch things. A phone number stays as it is."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r') and not re.fullmatch(r'[+-]?[\d\s.,()-]+', value):
        return "'" + value
    return value


def _put(ws, row, column, value, look):
    """One cell. In a workbook a cell knows for itself that it holds words."""
    cell = ws.cell(row=row, column=column, value=value)
    if cell.data_type == 'f':
        cell.data_type = 's'
    cell._style = copy(look)


def _looks(ws, columns, total=False):
    """The look of each column, worked out once. Made anew for every cell it was
    most of the minute that a year of attendance took to write."""
    looks = []
    for _heading, _key, kind, _width in columns:
        cell = WriteOnlyCell(ws)
        cell.font = Font(bold=total, size=9)
        if total:
            cell.fill = PatternFill('solid', fgColor=HEADER_BG)
        if kind == 'money':
            cell.number_format = MONEY
        elif kind == 'money0':
            cell.number_format = MONEY_0
        elif kind == 'date' and not total:
            cell.number_format = DATE
        elif kind == 'int' and not total:
            cell.alignment = Alignment(horizontal='right')
        looks.append(cell._style)
    return looks


def write_sheet(ws, columns, rows, title, subtitle, company, totals=None):
    """One table: title block, header, body, and an optional totals line.

    `columns` is a list of (heading, key, kind, width). `kind` drives the
    number format — 'money', 'money0', 'int', 'date' or None for text — so
    a column is described once and every cell in it agrees.
    """
    head_row = _title_block(ws, title, subtitle, company, len(columns))

    for i, (heading, _key, _kind, width) in enumerate(columns, start=1):
        cell = ws.cell(row=head_row, column=i, value=heading)
        cell.font = Font(bold=True, size=9)
        cell.fill = PatternFill('solid', fgColor=HEADER_BG)
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[head_row].height = 28

    plan = [(i, key, look) for i, ((_h, key, _k, _w), look) in enumerate(zip(columns, _looks(ws, columns)), start=1)]
    for r, row in enumerate(rows, start=head_row + 1):
        for i, key, look in plan:
            _put(ws, r, i, row.get(key), look)

    if totals:
        r = head_row + len(rows) + 1
        for i, ((_h, key, _k, _w), look) in enumerate(zip(columns, _looks(ws, columns, total=True)), start=1):
            _put(ws, r, i, totals.get(key), look)

    # Freeze under the header, so scrolling a thousand rows never loses the
    # column names, and turn on filters — the first thing anyone does with
    # a sheet like this is narrow it to one department.
    ws.freeze_panes = ws.cell(row=head_row + 1, column=1)
    if rows:
        ws.auto_filter.ref = '%s%d:%s%d' % (
            'A', head_row, get_column_letter(len(columns)),
            head_row + len(rows))
    ws.sheet_view.showGridLines = False
    return ws


def new_workbook():
    wb = Workbook()
    wb.remove(wb.active)          # drop the default empty 'Sheet'
    return wb


def to_bytes(wb):
    import io
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
