"""
THEME: the spreadsheet's color palette, fonts, number formats, and the cell and table helpers every tab uses
"""

import copy
import platform

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from d_level.columns import CHARTER, D_LEVEL, MOVED_D_LEVEL
from d_level.values import is_missing

FONT_NAME = 'Segoe UI' if platform.system() == 'Windows' else 'Arial'

# ----------------
# Colors
# ----------------

# structural colors
BG = '1E1E1E'
ROW_ALT = '272727'
HEADER_BG = '454545'
TEXT = 'E2E4E8'
MUTED = '8B9099'
ACCENT = '7AB8FF'
WARN = 'FF8A80'
GRID = '383838'
AXIS = '555555'
WHITE = 'FFFFFF'

# chart/tab/detail colors
GOLD = 'E8B931'
BLUE = '5B9BF0'
GREEN = '4CB782'
ORANGE = 'D08A3E'
RED = 'C0605C'
LEVEL_COLORS = {'easy': GREEN, 'medium': BLUE, 'hard': ORANGE, 'expert': RED}
VIOLET = '9B7BEA'
PINK = 'E07BB0'
PINK_TINT = '47283A'
TEAL = '3FB8AF'
GRAPHS_BLUE = '3D6FB8'
GRAY = '6B7280'
SLATE = '3A3F47'

BG_FILL = PatternFill('solid', fgColor=BG)
ALT_FILL = PatternFill('solid', fgColor=ROW_ALT)
HEADER_FILL = PatternFill('solid', fgColor=HEADER_BG)


def font(**kw):
    return Font(name=FONT_NAME, **kw)

# text formatting
TEXT_FONT = font(color=TEXT)
HEADER_FONT = font(color=WHITE, bold=True)
TITLE_FONT = font(color=ACCENT, bold=True, size=12)
PAGE_TITLE_FONT = font(color=TEXT, bold=True, size=16)
NOTE_FONT = font(color=TEXT, italic=True, size=9)
KPI_FONT = font(color=TEXT, bold=True, size=14)
WARN_FONT = font(color=WARN, bold=True)
SESSION_BEST_FONT = font(color=WHITE, bold=True)
SESSION_QUIET_FONT = font(color='5C6169', italic=True)

HEADER_BORDER = Border(bottom=Side(style='thin', color=ACCENT))

# chart colors
RANKS = [GOLD, GREEN, BLUE, VIOLET, ORANGE, RED]
STAR_COLORS = {
    'clonehero': {7: RANKS[0], 6: RANKS[1], 5: RANKS[2], 4: RANKS[3], 3: RANKS[4], 2: RANKS[5], 1: GRAY, 0: GRAY},
    'yarg': {6: RANKS[0], 5: RANKS[1], 4: RANKS[2], 3: RANKS[3], 2: RANKS[4], 1: RANKS[5], 0: GRAY},     # 6 = Gold
    'rb3': {6: RANKS[0], 5: RANKS[1], 4: RANKS[2], 3: RANKS[3], 2: RANKS[4], 1: RANKS[5], 0: GRAY},      # 6 = Gold
}
UNPLAYED_COLOR = SLATE
PLAYED_COLOR = BLUE
ACCURACY_COLORS = {'FC': RANKS[0], '100': RANKS[1], '99': RANKS[2],
                   '96-98': RANKS[3], '90-95': RANKS[4], '<90': RANKS[5]}
GROUP_COLORS = {'Complete': PLAYED_COLOR, 'Incomplete': GRAY, 'Unplayed': UNPLAYED_COLOR}     # target tabs' bars
YOUR_D_COLOR = GOLD

# the Graphs tab header, color per group (header / separator)
HEADLINE_GROUPS = {'songs': ('24364F', BLUE), 'fc': ('463C1C', GOLD),
                   'plays': ('35304F', VIOLET), 'level': ('1E4441', TEAL)}

# dark canvas extension for coverage
CANVAS_COLUMNS = 40


# ----------------
# Number formats
# ----------------

PCT = '0.0%'
COUNT = '#,##0'
SIGNED_COUNT = '+#,##0;-#,##0;0'
D_FORMAT = '0.0'
YOUR_D_DECIMALS = '0.000'
YOUR_D_CHANGE = '+0.000;-0.000;0.000'
TIER_FORMAT = '0.00'
YOUR_D_FORMATS = {D_LEVEL: YOUR_D_DECIMALS, 'Change': YOUR_D_CHANGE, 'D': D_FORMAT,
                  MOVED_D_LEVEL: YOUR_D_CHANGE}


# ----------------
# Cells
# ----------------

# dark style on columns first to keep blanks pretty + width set
def paint_canvas(worksheet, widths=None, default_width=None):
    worksheet.sheet_view.showGridLines = False
    for idx in range(1, CANVAS_COLUMNS + 1):
        letter = get_column_letter(idx)
        dim = worksheet.column_dimensions[letter]
        dim.fill = BG_FILL
        dim.font = TEXT_FONT
        if default_width is not None:
            dim.width = (widths or {}).get(letter, default_width)

# banded rows
def paint_range(worksheet, first_row, last_row, first_col, last_col, banded=True):
    templates = {}
    for r in range(first_row, last_row + 1):
        alt = bool(banded and (r - first_row) % 2)
        for c in range(first_col, last_col + 1):
            cell = worksheet.cell(row=r, column=c)
            if alt in templates:
                cell._style = copy.copy(templates[alt])
            else:
                cell.fill = ALT_FILL if alt else BG_FILL
                cell.font = TEXT_FONT
                templates[alt] = cell._style

# have to fill for libreoffice
def put_label(worksheet, row, col, value, font):
    cell = worksheet.cell(row=row, column=col, value=value)
    cell.font = font
    cell.fill = BG_FILL
    return cell

# every tab's title (yarg gets the engine tag)
def put_title(worksheet, text, tag=None):
    if tag:
        tag_text, color = tag
        title_font = dict(rFont=PAGE_TITLE_FONT.name, sz=PAGE_TITLE_FONT.sz, b=True)
        text = CellRichText([TextBlock(InlineFont(color=PAGE_TITLE_FONT.color.rgb, **title_font), text + " "),
                             TextBlock(InlineFont(color=color, **title_font), tag_text)])
    return put_label(worksheet, 1, 1, text, PAGE_TITLE_FONT)

# shrinking headers
def style_header_cell(cell, wrap=False):
    cell.fill = HEADER_FILL
    cell.font = HEADER_FONT
    cell.border = HEADER_BORDER
    cell.alignment = Alignment(horizontal='center', vertical='center',
                               wrap_text=wrap, shrink_to_fit=not wrap)


# 'left' / 'center', or (horizontal, indent) -> Alignment; None stays None
def alignment_of(spec):
    if spec is None:
        return None
    horizontal, indent = (spec, 0) if isinstance(spec, str) else spec
    return Alignment(horizontal=horizontal, indent=indent)


# ----------------
# Tables
# ----------------

# column width from longest entry
def fit_width(texts, bounds):
    longest = max((len(str(t)) for t in texts), default=0)
    return max(bounds[0], min(bounds[1], round(longest * 1.1) + 3))


# the charter column, wider when it shows sources
def credit_width(header):
    return 18 if header == CHARTER else 30


# titled / banded table + alignment
def write_table(worksheet, df, row, col, title, note=None, formats=None, align=None, default_align=None, font=None,
                headers=None):
    formats = formats or {}
    if title is not None:
        put_label(worksheet, row, col, title, TITLE_FONT)
    header_row = row + 1 if title is not None else row
    for offset, name in enumerate(df.columns):
        style_header_cell(worksheet.cell(row=header_row, column=col + offset, value=str((headers or {}).get(name, name))))

    first_row = header_row + 1
    last_row = header_row + len(df)
    last_col = col + len(df.columns) - 1
    paint_range(worksheet, first_row, last_row, col, last_col)

    alignments = [alignment_of((align or {}).get(name, default_align)) for name in df.columns]
    if alignments and alignments[0] is None:
        alignments[0] = Alignment(horizontal='center')
    for r_offset, record in enumerate(df.itertuples(index=False)):
        r = first_row + r_offset
        for c_offset, value in enumerate(record):
            if is_missing(value):
                continue
            if hasattr(value, 'item'):
                value = value.item()
            cell = worksheet.cell(row=r, column=col + c_offset, value=value)
            if df.columns[c_offset] in formats:
                cell.number_format = formats[df.columns[c_offset]]
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                cell.number_format = COUNT
        row_dict = dict(zip(df.columns, record)) if font else None
        for c_offset, name in enumerate(df.columns):
            cell = worksheet.cell(row=r, column=col + c_offset)
            if alignments[c_offset] is not None:
                cell.alignment = alignments[c_offset]
            chosen = font(row_dict, name) if font else None
            if chosen is not None:
                cell.font = chosen

    bottom = last_row
    if note:
        bottom += 1
        put_label(worksheet, bottom, col, note, NOTE_FONT)

    return {'header_row': header_row, 'first_row': first_row, 'last_row': last_row,
            'col': col, 'last_col': last_col, 'bottom': bottom}