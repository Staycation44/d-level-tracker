"""
PP TAB: everything used to build out dd for the report, kept modular

    write_pp            the Top plays tab: the total and its change, the top plays with each one's weight
                        (pp over time is on the Charts tab, charts_tab.history_chart)
    headline            the Charts header's pp and its change (pp Δ) (charts_tab.write_headline)
    session_section     the Session tab's pp before -> after and the plays that moved it (session_tab.write_session)
    DETAIL_COLUMNS      the Detail tabs' pp column (detail_tab.frame_for / write_detail), filled by with_detail

report/__init__.py wires these in when RATING is "both" or "dd" in settings.py; with "d_level" none of this runs
pp gains (progress/playlists.py) is a playlist tab, written by target_tabs like the others
"""

from openpyxl.utils import get_column_letter

from d_level.columns import CHARTER
from d_level.progress import pp
from d_level.progress.pp import NAME
from d_level.report.detail_tab import Column
from d_level.report.session_tab import chart_name
from d_level.report.theme import (
    D_FORMAT,
    KPI_FONT,
    LINE_FONT,
    NOTE_FONT,
    PINK,
    PINK_TINT,
    credit_width,
    fit_width,
    paint_canvas,
    put_label,
    put_title,
    write_table,
)

# osu pink
COLOR = PINK
HEADLINE_COLORS = (PINK_TINT, PINK)
PP_FORMAT = '#,##0.0'
TOTAL_FORMAT = '#,##0'
CHANGE_FORMAT = '+#,##0.0;-#,##0.0;0.0'
SHEET = 'Top plays'

# the data's dd columns -> their names in the report
SHOWN = {'pp': NAME, 'Weighted pp': f'Weighted {NAME}', 'Moved pp': f'Moved {NAME}'}
WIDTHS = {'Rank': 7, 'Title': 40, 'Artist': 24, 'Charter': 18, 'Level': 10,
          'D': 8, 'CalcTier': 10, 'Result': 14, 'pp': 10, 'Weighted pp': 12}
TEXT_COLUMNS = {'Title': 'left', 'Artist': 'left', 'Charter': 'left'}
FORMATS = {'D': '0.00', SHOWN['pp']: PP_FORMAT, SHOWN['Weighted pp']: PP_FORMAT}


# -------------------
# Charts tab header
# -------------------

def headline(r):
    return [(NAME, r.value, TOTAL_FORMAT, HEADLINE_COLORS), (f'{NAME} Δ', r.change, CHANGE_FORMAT, HEADLINE_COLORS)]


# -------------
# Session tab
# -------------

SESSION_FORMATS = {'D': D_FORMAT, SHOWN['pp']: PP_FORMAT, SHOWN['Moved pp']: CHANGE_FORMAT}

# the Session tab's Chart column width range
CHART_COLUMN = (30, 90)


# pp before -> after and the plays that moved it
def session_section(r):
    def write(worksheet, row):
        ps = r.session
        if ps is None:
            return row
        put_label(worksheet, row, 1, f"{NAME} {ps.before:,.0f} -> {ps.after:,.0f}  ({ps.after - ps.before:+,.1f})",
                  KPI_FONT)
        if ps.rows.empty:
            put_label(worksheet, row + 1, 1, 'No counted results changed this session', NOTE_FONT)
            return row + 4
        moved = ps.rows.copy()
        moved.insert(0, 'Chart', [chart_name(t, a, c) for t, a, c in
                                  zip(moved['Title'], moved['Artist'], moved['Charter'])])
        moved = moved[['Chart', 'Level', 'D', 'Before', 'After', 'pp', 'Moved pp']].rename(columns=SHOWN)
        column_a = worksheet.column_dimensions['A']
        column_a.width = max(column_a.width or 0, fit_width(moved['Chart'], CHART_COLUMN))
        g = write_table(worksheet, moved, row + 2, 1, f'Plays that moved {NAME}', formats=SESSION_FORMATS,
                        align={'Chart': 'left'}, default_align='center')
        return g['bottom'] + 3
    return write


# ------------
# Detail tabs
# ------------

DETAIL_COLUMNS = (Column('pp', shown=NAME, width=9, number_format=PP_FORMAT),)


# a level's Detail frame with each played chart's pp (blank for a play that doesn't count)
def with_detail(frame, level, r):
    mine = r.by_level.get(level)
    out = frame.copy()
    out['pp'] = (out['SongPath'].map(mine['per_chart']).fillna(out['Key'].map(mine['per_key']))
                 if mine is not None else float('nan'))
    return out


# ----------------
# Top plays tab
# ----------------

# the total, its change and what counts
def summary_line(r):
    since = f"   |   {r.change:+,.1f} this session" if r.change else ""
    return f"{r.value:,.0f} {NAME} from {r.counted:,} counted plays{since}"


def write_pp(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    widths = {**WIDTHS, CHARTER: credit_width(credit)}
    paint_canvas(worksheet, {get_column_letter(i): w for i, w in enumerate(widths.values(), start=1)}, 11)
    put_title(worksheet, f"Top plays{suffix}", title_tag)
    put_label(worksheet, 2, 1, summary_line(r), LINE_FONT)
    worksheet.row_dimensions[1].height = 22
    worksheet.freeze_panes = 'A2'
    if not r.counted:
        put_label(worksheet, 4, 1, 'No counted plays yet', NOTE_FONT)
        return
    top = r.plays.head(pp.TOP_ROWS).rename(columns=SHOWN)
    rest = r.plays.iloc[pp.TOP_ROWS:]
    note = (f"{len(rest):,} more plays add {rest['Weighted pp'].sum():,.1f} {NAME}" if len(rest) else None)
    title = (f"Top {pp.TOP_ROWS} of {r.counted:,} plays" if len(rest) else f"All {r.counted:,} plays")
    g = write_table(worksheet, top, 4, 1, title, note, formats=FORMATS, align=TEXT_COLUMNS, default_align='center',
                    headers={CHARTER: credit})
    worksheet.auto_filter.ref = f"A{g['header_row']}:{get_column_letter(g['last_col'])}{g['last_row']}"