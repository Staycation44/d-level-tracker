"""
TARGET TABS: one tab per star target and per list

    star target     progress by CalcTier as a chart and table, then every song still short of it (nearest first)
    list            Climb, Below Expected, dd Gains: lines, then the table
"""

from openpyxl.utils import get_column_letter

from d_level.columns import CALCTIER, CHARTER
from d_level.progress.chart_list import UNPLAYED
from d_level.progress.targets import REMAINING_COLUMNS, SCOPE
from d_level.report.graph_helpers import place_graph, tier_bar
from d_level.report.theme import (
    D_FORMAT,
    GROUP_COLORS,
    MUTED,
    NOTE_FONT,
    credit_width,
    fit_width,
    font,
    paint_canvas,
    put_label,
    put_title,
    write_table,
)
from d_level.values import floor_share

TARGET_WIDTHS = {'Title': 40, 'Artist': 24, 'Charter': 18, 'Level': 10,
                 'D': 9, CALCTIER: 12, 'Now': 16, 'Needs': 40}
TEXT_COLUMNS = {'Title': 'left', 'Artist': 'left', 'Charter': 'left'}
NOW_WIDTH = (16, 30) # Now column range
LIST_WIDTHS = {**TARGET_WIDTHS, 'Expected': 12}
BEST_WIDTH = (16, 26)
GROUP_NAMES = {'Met': 'Complete', 'Short': 'Incomplete'}
TARGET_ROWS = 50

# unplayed rows are faded, (like Detail)
FADED_FONT = font(color=MUTED)
UNPLAYED_FONT = font(color=MUTED, bold=True)

def _is_d(name):
    return name == 'D' or name.endswith(' D')


def _list_font(row, column):
    if row.get('Now') != UNPLAYED:
        return None
    return UNPLAYED_FONT if column == 'Now' else FADED_FONT


# Now column width (sped up results fix)
def now_width(*frames):
    return fit_width([v for df in frames if df is not None and 'Now' in df for v in df['Now']], NOW_WIDTH)


def sheet_name(name, taken):
    clean = ''.join(ch for ch in name if ch not in '[]:*?/\\').strip() or 'Target'
    base = clean[:31]
    candidate, k = base, 2
    while candidate.lower() in {t.lower() for t in taken}:
        suffix = f" ({k})"
        candidate, k = base[:31 - len(suffix)] + suffix, k + 1
    return candidate

# a list tab
def write_list_tab(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    df = r.table
    widths = {**LIST_WIDTHS, CHARTER: credit_width(credit), 'Now': now_width(df),
              **{name: width for name, (width, _format) in r.styles.items()}}
    if df is not None and 'Best' in df:
        widths['Best'] = fit_width(df['Best'], BEST_WIDTH)
    columns = ['Title'] if df is None else df.columns
    paint_canvas(worksheet, {get_column_letter(i): widths.get(name, 9 if _is_d(name) else 11)
                             for i, name in enumerate(columns, start=1)}, 11)
    put_title(worksheet, f"{r.name}{suffix}", title_tag)
    worksheet.freeze_panes = 'A2'
    for row, line in enumerate(r.lines, start=2):
        put_label(worksheet, row, 1, line, NOTE_FONT)
    if df is None:
        return
    row = 3 + len(r.lines)
    if df.empty:
        put_label(worksheet, row, 1, r.title, NOTE_FONT)
        put_label(worksheet, row + 1, 1, 'None right now', NOTE_FONT)
        return
    g = write_table(worksheet, df, row, 1, r.title,
                    formats={**{k: '0.00' for k in df if _is_d(k)},
                             **{name: fmt for name, (_width, fmt) in r.styles.items()}},
                    align=TEXT_COLUMNS, default_align='center', font=_list_font, headers={CHARTER: credit})
    worksheet.auto_filter.ref = f"A{g['header_row']}:{get_column_letter(g['last_col'])}{g['last_row']}"

# chart and table by tier at the top, the charts still short of the target underneath
def write_target_tab(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    remaining = r.remaining[REMAINING_COLUMNS]
    widths = {**TARGET_WIDTHS, CHARTER: credit_width(credit), 'Now': now_width(remaining.head(TARGET_ROWS))}
    paint_canvas(worksheet, {get_column_letter(i): widths.get(name, 11)
                             for i, name in enumerate(remaining.columns, start=1)}, 11)

    put_title(worksheet, f"{r.name}{suffix}", title_tag)
    since = f"   |   +{r.since_last:,} new this session" if r.since_last else ""
    put_label(worksheet, 2, 1, f"{SCOPE.capitalize()}: {r.met:,} of {r.total:,} complete "
                               f"({floor_share(r.met, r.total):.1%}){since}", NOTE_FONT)
    if not r.total or r.by_group.empty:
        put_label(worksheet, 5, 1, f'No {SCOPE} played yet', NOTE_FONT)
        return
    by_group = r.by_group.iloc[::-1].reset_index(drop=True).rename(columns=GROUP_NAMES)   # highest first
    g = write_table(worksheet, by_group, 5, 1, f"By {CALCTIER}", default_align='center')
    colors = [GROUP_COLORS[col] for col in by_group.columns[1:]]
    chart = tier_bar(worksheet, g, 1, len(by_group.columns) - 1, 'stacked', colors, f"{r.name} by {CALCTIER}",
                     SCOPE.capitalize())
    table_cm = sum(worksheet.column_dimensions[get_column_letter(c)].width for c in range(1, g['last_col'] + 1)) * 0.2
    place_graph(worksheet, chart, table_cm + 1.0, 1.6, 17.0, 9.0)

    start = max(g['bottom'] + 3, 24)
    if remaining.empty:
        put_label(worksheet, start, 1, "Nothing left: every song you've played meets it", NOTE_FONT)
        return
    title = (f"Remaining: {TARGET_ROWS} closest of {len(remaining):,}" if len(remaining) > TARGET_ROWS
             else f"Remaining: {len(remaining):,} {SCOPE}, closest first")
    remaining = remaining.head(TARGET_ROWS)
    g = write_table(worksheet, remaining, start, 1, title,
                    formats={'D': D_FORMAT}, align={**TEXT_COLUMNS, 'Needs': ('left', 1)}, default_align='center',
                    headers={CHARTER: credit})
    worksheet.auto_filter.ref = f"A{g['header_row']}:{get_column_letter(g['last_col'])}{g['last_row']}"
    worksheet.freeze_panes = 'A3'