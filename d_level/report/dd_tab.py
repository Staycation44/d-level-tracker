"""
DD TAB: everything used to build out dd for the report, kept modular

    write_dd            the Top Plays tab: the total and its change, the top plays with each one's weight
                        (dd over time is on the Graphs tab, graphs_tab.history_graph)
    headline            the Graphs header's dd and its change (dd Δ) (graphs_tab.write_headline)
    session_section     the Session tab's dd before -> after and the plays that moved it (session_tab.write_session)
    DETAIL_COLUMNS      the Detail tabs' dd column (detail_tab.frame_for / write_detail), filled by with_detail

report/__init__.py includes these when RATING is "both" or "dd" in settings.py
"""

from openpyxl.utils import get_column_letter

from d_level.columns import CALCTIER, CHARTER, DD, MOVED_DD, WEIGHTED_DD
from d_level.progress import dd
from d_level.report.detail_tab import Column
from d_level.report.session_tab import widen_charts, with_chart
from d_level.report.theme import (D_FORMAT, KPI_FONT, NOTE_FONT, PINK, PINK_TINT,
                                  credit_width, paint_canvas, put_label, put_title, write_table,)

# osu pink
COLOR = PINK
HEADLINE_COLORS = (PINK_TINT, PINK)
DD_FORMAT = '#,##0.0'
TOTAL_FORMAT = '#,##0'
CHANGE_FORMAT = '+#,##0.0;-#,##0.0;0.0'
SHEET = 'Top Plays'

WIDTHS = {'Rank': 7, 'Title': 40, 'Artist': 24, 'Charter': 18, 'Level': 10,
          'D': 8, CALCTIER: 10, 'Result': 14, DD: 10, WEIGHTED_DD: 12}
TEXT_COLUMNS = {'Title': 'left', 'Artist': 'left', 'Charter': 'left'}
FORMATS = {'D': '0.00', DD: DD_FORMAT, WEIGHTED_DD: DD_FORMAT}


# ------------------
# Graphs tab header
# ------------------

def headline(r):
    return [(DD, r.value, TOTAL_FORMAT, HEADLINE_COLORS), (f'{DD} Δ', r.change, CHANGE_FORMAT, HEADLINE_COLORS)]


# ------------
# Session tab
# ------------

SESSION_FORMATS = {'D': D_FORMAT, DD: DD_FORMAT, MOVED_DD: CHANGE_FORMAT}


# dd before -> after and the plays that moved it
def session_section(r):
    def write(worksheet, row):
        ps = r.session
        if ps is None:
            return row
        put_label(worksheet, row, 1, f"{DD} {ps.before:,.0f} -> {ps.after:,.0f}  ({ps.after - ps.before:+,.1f})",
                  KPI_FONT)
        if ps.rows.empty:
            put_label(worksheet, row + 1, 1, 'No counted results changed this session', NOTE_FONT)
            return row + 4
        moved = with_chart(ps.rows)[['Chart', 'Level', 'D', 'Before', 'After', DD, MOVED_DD]]
        widen_charts(worksheet, moved['Chart'])
        g = write_table(worksheet, moved, row + 2, 1, f'Plays That Moved {DD}', formats=SESSION_FORMATS,
                        align={'Chart': 'left'}, default_align='center')
        return g['bottom'] + 3
    return write


# ------------
# Detail tabs
# ------------

DETAIL_COLUMNS = (Column(DD, width=9, number_format=DD_FORMAT),)


# a level's Detail frame with each played chart's dd (blank for a play that doesn't count)
def with_detail(frame, level, r):
    mine = r.by_level.get(level)
    out = frame.copy()
    out[DD] = (out['SongPath'].map(mine['per_chart']).fillna(out['Key'].map(mine['per_key']))
                 if mine is not None else float('nan'))
    return out


# --------------
# Top Plays tab
# --------------

# the total, its change and what counts
def summary_line(r):
    since = f"   |   {r.change:+,.1f} this session" if r.change else ""
    return f"{r.value:,.0f} {DD} from {r.counted:,} counted plays{since}"


def write_dd(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    widths = {**WIDTHS, CHARTER: credit_width(credit)}
    paint_canvas(worksheet, {get_column_letter(i): w for i, w in enumerate(widths.values(), start=1)}, 11)
    put_title(worksheet, f"{SHEET}{suffix}", title_tag)
    put_label(worksheet, 2, 1, summary_line(r), NOTE_FONT)
    worksheet.row_dimensions[1].height = 22
    worksheet.freeze_panes = 'A2'
    if not r.counted:
        put_label(worksheet, 4, 1, 'No counted plays yet', NOTE_FONT)
        return
    top = r.plays.head(dd.TOP_ROWS)
    rest = r.plays.iloc[dd.TOP_ROWS:]
    note = (f"{len(rest):,} more plays add {rest[WEIGHTED_DD].sum():,.1f} {DD}" if len(rest) else None)
    title = (f"Top {dd.TOP_ROWS} of {r.counted:,} plays" if len(rest) else f"All {r.counted:,} plays")
    g = write_table(worksheet, top, 4, 1, title, note, formats=FORMATS, align=TEXT_COLUMNS, default_align='center',
                    headers={CHARTER: credit})
    worksheet.auto_filter.ref = f"A{g['header_row']}:{get_column_letter(g['last_col'])}{g['last_row']}"