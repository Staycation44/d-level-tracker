"""
TARGET TABS: one tab per star target and per list

    star target     progress by CalcTier as a chart and table, then every song still short of it (nearest first)
    list            Climb (with EMHX Completion beside it), Below expected, dd gains: lines, then the table
"""

from openpyxl.utils import get_column_letter

from d_level.columns import CHARTER, LEVEL_AT
from d_level.progress.playlists import LIST_FORMATS, PP_GAIN
from d_level.progress.targets import SCOPE
from d_level.report.charts_tab import place_chart, tier_bar
from d_level.report.summary_tab import floor_share
from d_level.report.theme import (
    CALCTIER,
    D_FORMAT,
    GROUP_COLORS,
    LINE_FONT,
    NOTE_FONT,
    credit_width,
    fit_width,
    paint_canvas,
    put_label,
    put_title,
    write_table,
)

TARGET_LIST_COLUMNS = ['Title', 'Artist', 'Charter', 'Level', 'D', CALCTIER, 'Now', 'Needs']

TARGET_WIDTHS = {'Title': 40, 'Artist': 24, 'Charter': 18, 'Level': 10,
                 'D': 9, CALCTIER: 12, 'Now': 16, 'Needs': 40}

TEXT_COLUMNS = {'Title': 'left', 'Artist': 'left', 'Charter': 'left'}

NOW_WIDTH = (16, 30) # Now column range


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


LIST_WIDTHS = {**TARGET_WIDTHS, 'Expected': 12, LEVEL_AT: 17, PP_GAIN: 10}
BEST_WIDTH = (16, 26)       # Climb's Best column range

GROUP_NAMES = {'Met': 'Complete', 'Short': 'Incomplete'}

TARGET_ROWS = 50


def _is_d(name):
    return name == 'D' or name.endswith(' D')

# CLIMB completion table
ASIDE_WIDTHS = {'Level': 10, 'Songs': 9, 'Completed': 13, 'Completion': 13}


def write_list_tab(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    tables = [df for _t, df, _n in r.sections if len(df.columns)]
    widest = max(tables, key=lambda df: len(df.columns), default=None)
    columns = list(widest.columns) if widest is not None else ['Title']
    widths = {**LIST_WIDTHS, CHARTER: credit_width(credit), 'Now': now_width(*tables),
              'Best': fit_width([v for df in tables if 'Best' in df for v in df['Best']], BEST_WIDTH)}
    letters = {get_column_letter(i): widths.get(name, 9 if _is_d(name) else 11)
               for i, name in enumerate(columns, start=1)}
    aside_col = len(columns) + 2
    if r.aside is not None:
        letters[get_column_letter(aside_col - 1)] = 3
        letters.update({get_column_letter(aside_col + i): ASIDE_WIDTHS.get(name, 11)
                        for i, name in enumerate(r.aside[1].columns)})
    paint_canvas(worksheet, letters, 11)
    put_title(worksheet, f"{r.name}{suffix}", title_tag)
    row = 2
    for k, line in enumerate(r.lines or []):
        put_label(worksheet, row, 1, line, LINE_FONT if k == 0 else NOTE_FONT)
        row += 1
    row += 1
    if r.aside is not None:
        title, df = r.aside
        write_table(worksheet, df, row, aside_col, title, None,
                    formats={k: v for k, v in LIST_FORMATS.items() if k in df}, default_align='center')
    last = None
    for title, df, note in r.sections:
        if df.empty:
            put_label(worksheet, row, 1, title, NOTE_FONT)
            put_label(worksheet, row + 1, 1, 'None right now', NOTE_FONT)
            row += 3
            last = None
            continue
        last = write_table(worksheet, df, row, 1, title, note,
                           formats={**{k: '0.00' for k in df if _is_d(k)},
                                    **{k: v for k, v in LIST_FORMATS.items() if k in df}},
                           align=TEXT_COLUMNS, default_align='center', headers={CHARTER: credit})
        row = last['bottom'] + 3
    if last is not None:
        worksheet.auto_filter.ref = (f"A{last['header_row']}:{get_column_letter(last['last_col'])}"
                                     f"{last['last_row']}")
    worksheet.freeze_panes = 'A2'

# chart and table by tier at the top, the charts still short of the target underneath
def write_target_tab(worksheet, r, suffix='', title_tag=None, credit=CHARTER):
    if r.sections is not None:
        return write_list_tab(worksheet, r, suffix, title_tag, credit)
    cols = [c for c in TARGET_LIST_COLUMNS if c in r.remaining]
    remaining = r.remaining[cols]
    widths = {**TARGET_WIDTHS, CHARTER: credit_width(credit), 'Now': now_width(remaining.head(TARGET_ROWS))}
    paint_canvas(worksheet, {get_column_letter(i): widths.get(name, 11)
                             for i, name in enumerate(remaining.columns, start=1)}, 11)

    put_title(worksheet, f"{r.name}{suffix}", title_tag)
    since = f"   |   +{r.since_last:,} new this session" if r.since_last else ""
    put_label(worksheet, 2, 1, f"{SCOPE.capitalize()}: {r.met:,} of {r.total:,} complete "
                               f"({floor_share(r.met, r.total):.1%}){since}", LINE_FONT)
    if not r.total or r.by_group is None or r.by_group.empty:
        put_label(worksheet, 5, 1, f'No {SCOPE} played yet', NOTE_FONT)
        return
    by_group = r.by_group.iloc[::-1].reset_index(drop=True).rename(columns=GROUP_NAMES)   # highest first
    g = write_table(worksheet, by_group, 5, 1, f"By {CALCTIER}", default_align='center')
    colors = [GROUP_COLORS[col] for col in by_group.columns[1:]]
    chart = tier_bar(worksheet, g, 1, len(by_group.columns) - 1, 'stacked', colors, f"{r.name} by {CALCTIER}",
                     SCOPE.capitalize())
    table_cm = sum(worksheet.column_dimensions[get_column_letter(c)].width for c in range(1, g['last_col'] + 1)) * 0.2
    place_chart(worksheet, chart, table_cm + 1.0, 1.6, 17.0, 9.0)

    start = max(g['bottom'] + 3, 24)
    if remaining.empty:
        put_label(worksheet, start, 1, "Nothing left: every song you've played meets it", LINE_FONT)
        return
    title = (f"Remaining: {TARGET_ROWS} closest of {len(remaining):,}" if len(remaining) > TARGET_ROWS
             else f"Remaining: {len(remaining):,} {SCOPE}, closest first")
    remaining = remaining.head(TARGET_ROWS)
    g = write_table(worksheet, remaining, start, 1, title,
                    formats={'D': D_FORMAT}, align={**TEXT_COLUMNS, 'Needs': ('left', 1)}, default_align='center',
                    headers={CHARTER: credit})
    worksheet.auto_filter.ref = f"A{g['header_row']}:{get_column_letter(g['last_col'])}{g['last_row']}"
    worksheet.freeze_panes = 'A3'