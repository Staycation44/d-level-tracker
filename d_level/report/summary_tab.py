"""
SUMMARY: the Summary tab, its tables, developed and written

headline KPIs, Progress, Targets and D level sections
"""

import datetime
import math

import pandas as pd
from openpyxl.styles import Alignment, Border, PatternFill, Side

from d_level.progress import targets
from d_level.progress.official import tier_position
from d_level.report.detail_tab import ACCURACY_ORDER
from d_level.report.theme import (ALT_FILL, CALCTIER, COUNT, HEADLINE_GROUPS, KPI_FONT, NOTE_FONT,
                                  PAGE_TITLE_FONT, PCT, SESSION_BEST_FONT, TIER_FORMAT, WARN_FONT,
                                  YOUR_D_CHANGE, YOUR_D_DECIMALS, YOUR_D_FORMATS, paint_canvas, put_label,
                                  style_header_cell, write_section, write_table)

HISTOGRAM_FLOOR = 85


def histogram_bucket(pct_floor, fc):
    if fc:
        return 'FC'
    if pct_floor < HISTOGRAM_FLOOR:
        return f'<{HISTOGRAM_FLOOR}%'
    return f'{int(pct_floor)}%'


HISTOGRAM_ORDER = (['FC'] + [f'{p}%' for p in range(100, HISTOGRAM_FLOOR - 1, -1)]
                   + [f'<{HISTOGRAM_FLOOR}%'])


def share(part, whole):
    return part / whole if whole else 0.0


def fc_count(completed):
    return int(completed['FC'].sum()) if len(completed) else 0


def count_passed(completed):
    return sum(targets.passes({'speed': speed}) for speed in completed['Speed'])


# D level snapshots shown (most recent)
TREND_ROWS = 10

# the tables on Summary: title, percent columns, bold last row
SUMMARY_TABLES = {
    'coverage': ('Coverage by CalcTier', ('Played %',), False),
    'stars': ('Songs by Stars', ('% completed', '% of songs'), False),
    'histogram': ('Notes hit, completed songs', ('% completed', 'Cumulative %'), False),
}
# Chart data only
MIX_TABLES = ('star_mix', 'accuracy_mix')

# Step up message update when ready
READY_TAG = ': Ready!'


# Step up's row label
def step_up_label(r, short=True):
    base = 'Step up' if short else r.name
    return f"{base}{READY_TAG}" if r.ready else base


def ready_font(rec, _column):
    return SESSION_BEST_FONT if str(rec['Target']).endswith(READY_TAG) else None


def summary_label(r):
    return step_up_label(r) if r.kind == targets.STEP_UP else r.name


# Step up's row measures how close you are to the threshold, not charts: D level less its margin of error against
# the threshold (three decimals), or FCs against the 10 needed on an all-FC record. Remaining is blank once ready
STEP_UP_FORMATS = {'D level': {'Complete': YOUR_D_DECIMALS, 'Of': YOUR_D_DECIMALS, 'Remaining': YOUR_D_DECIMALS,
                               'This session': YOUR_D_CHANGE}}


def target_values(r):
    if r.unit is not None:
        remaining = r.left
    else:
        remaining = r.left if r.left is not None else (
            r.total - r.met if r.met is not None and r.total is not None else None)
    return {'Complete': r.met, 'Of': r.total, 'Remaining': remaining}


# the Step up row's own number formats, over the table's per-column ones
def format_target_rows(worksheet, g, table, results):
    columns = list(table.columns)
    for i, r in enumerate(results):
        for name, fmt in STEP_UP_FORMATS.get(r.unit, {}).items():
            if name in columns:
                worksheet.cell(row=g['first_row'] + i, column=g['col'] + columns.index(name)).number_format = fmt


# the line under the targets table saying what Step up's numbers are
def step_up_note(results):
    for r in results:
        nxt = r.name.split()[-1]
        if r.unit == 'D level':
            return f"Step up: your D level less its margin of error, against the {nxt} threshold"
        if r.unit == 'FCs':
            return f"Step up: every result is a full combo, so it counts FCs ({r.total} needed for {nxt})"
    return None


def target_label(r):
    if r.kind == targets.STAR:
        return f"{r.name} on all played charts"
    if r.kind == targets.STEP_UP:
        return step_up_label(r, short=False)
    return r.name

# condensed date/time
def short_stamp(text):
    try:
        t = datetime.datetime.strptime(str(text), "%Y-%m-%d %H:%M")
    except ValueError:
        return text
    return f"{t:%b} {t.day} {t:%H:%M}"


def library_line(counts, level):
    return f"{counts['folders']:,} song folders, {counts['no_part']:,} with no {level.title()} guitar chart"


def headline(completed, counts, passed=None):
    fcs = fc_count(completed)
    songs = counts['songs']
    strip = [
        ('Songs', songs, COUNT, 'songs'),
        ('Completed', len(completed), COUNT, 'songs'),
    ]
    if passed is not None and passed != len(completed):
        strip.append(('Passed', passed, COUNT, 'songs'))
    return strip + [
        ('Unplayed', songs - len(completed), COUNT, 'songs'),
        ('Completion', share(len(completed), songs), PCT, 'songs'),
        ('FCs', fcs, COUNT, 'fc'),
        ('FC %', share(fcs, len(completed)), PCT, 'fc'),
    ]


def playtime_headline(pt):
    if not pt:
        return []
    return [('Plays', pt['plays'], COUNT, 'plays'), ('Playtime', pt['hours'], '"~"#,##0" h"', 'plays')]


def your_d_headline(yd):
    v = None if math.isnan(yd.value) else yd.value
    fmt = f'"≥ "{YOUR_D_DECIMALS}' if yd.floor else YOUR_D_DECIMALS
    tier_fmt = f'"≥ "{TIER_FORMAT}' if yd.floor else TIER_FORMAT
    return [('D level', v, fmt, 'level'), (CALCTIER, None if v is None else tier_position(v), tier_fmt, 'level'),
            ('D delta', yd.change, YOUR_D_CHANGE, 'level')]

# headline writer
def write_headline(worksheet, page_title, kpis, caption, warning):
    paint_canvas(worksheet, {'A': 14}, 12)
    put_label(worksheet, 1, 1, page_title, PAGE_TITLE_FONT)
    put_label(worksheet, 2, 1, caption, NOTE_FONT)
    if warning:
        put_label(worksheet, 3, 1, warning, WARN_FONT)

    previous = None
    for offset, (label, value, fmt, group) in enumerate(kpis):
        tint, accent = HEADLINE_GROUPS[group]
        head = worksheet.cell(row=4, column=1 + offset, value=label)
        style_header_cell(head, wrap=True)
        head.fill = PatternFill('solid', fgColor=tint)
        cell = worksheet.cell(row=5, column=1 + offset, value=value)
        cell.font = KPI_FONT
        cell.fill = ALT_FILL
        cell.number_format = fmt
        cell.alignment = Alignment(horizontal='center', vertical='center')
        # each group in its own color
        edge = Side(style='medium', color=accent) if previous is not None and group != previous else None
        head.border = Border(bottom=Side(style='medium', color=accent), left=edge)
        cell.border = Border(left=edge)
        previous = group
    worksheet.row_dimensions[4].height = 30
    worksheet.row_dimensions[5].height = 28
    worksheet.freeze_panes = 'A6'


def _left_width(tables):
    return max(len(tables['coverage'].columns), len(tables['stars'].columns))

# fixed width
def band_width(kpis, tables):
    return max(_left_width(tables) + 1 + len(tables['histogram'].columns), len(kpis))


def write_summary(worksheet, page_title, kpis, caption, warning, tables):
    write_headline(worksheet, page_title, kpis, caption, warning)
    left_width = _left_width(tables)
    geometry = {}

    def place(key, row, col):
        title, pcts, bold_last = SUMMARY_TABLES[key]
        geometry[key] = write_table(worksheet, tables[key], row, col, title, pcts, bold_last=bold_last,
                                    default_align='center')
        return geometry[key]

    # combined progress section
    row = 7
    write_section(worksheet, row, 'Progress', band_width(kpis, tables))
    coverage = place('coverage', row + 2, 1)
    place('stars', coverage['bottom'] + 2, 1)
    place('histogram', row + 2, 1 + left_width + 1)
    return geometry


def write_summary_targets(worksheet, geometry, results, band):
    row = max(g['bottom'] for g in geometry.values()) + 2
    write_section(worksheet, row, 'Targets', band)
    results = [r for r in results if r.in_summary]
    if not results:
        put_label(worksheet, row + 2, 1, 'No targets', NOTE_FONT)
        return {'header_row': row + 2, 'first_row': row + 3, 'last_row': row + 2, 'col': 1, 'last_col': 1,
                'bottom': row + 2}
    table = pd.DataFrame([{'Target': summary_label(r), **target_values(r),
                           'Complete %': share(r.met, r.total) if r.met is not None and r.total else None}
                          for r in results])[['Target', 'Complete', 'Of', 'Complete %', 'Remaining']]
    g = write_table(worksheet, table, row + 1, 1, None, ('Complete %',), note=step_up_note(results),
                    default_align='center', font=ready_font)
    format_target_rows(worksheet, g, table, results)
    return g


def write_your_d_trend(worksheet, geometry, trend, band):
    row = max(g['bottom'] for g in geometry.values()) + 2
    shown = trend.tail(TREND_ROWS)
    label = f'D level (newest {len(shown)} of {len(trend)})' if len(trend) > len(shown) else 'D level'
    write_section(worksheet, row, label, band)
    shown = shown.iloc[::-1]                     # newest first; the chart draws from the trend, not these cells
    shown = shown.assign(Snapshot=shown['Snapshot'].map(short_stamp)).rename(columns={'Snapshot': 'Scores at'})
    shown.insert(list(shown.columns).index('D level') + 1, CALCTIER, [tier_position(v) for v in shown['D level']])
    g = write_table(worksheet, shown, row + 1, 1, None, formats={**YOUR_D_FORMATS, CALCTIER: TIER_FORMAT},
                    default_align='center')
    g['trend'] = trend
    return g


# -------
# Tables
# -------

def star_table(completed, songs, game):
    rows = []
    for value in game.star_values:
        subset = completed[completed['Stars'] == value]
        rows.append({
            'Stars': game.star_label(value),
            'Songs': len(subset),
            '% completed': share(len(subset), len(completed)),
            '% of songs': share(len(subset), songs),
            'FCs': int(subset['FC'].sum()),
        })
    unplayed = songs - len(completed)
    rows.append({'Stars': 'Unplayed', 'Songs': unplayed, '% completed': None,
                 '% of songs': share(unplayed, songs), 'FCs': None})
    return pd.DataFrame(rows)


def notes_hit_table(completed):
    buckets = [histogram_bucket(p, fc) for p, fc in zip(completed['Pct'], completed['FC'])]
    counts = pd.Series(buckets).value_counts() if buckets else pd.Series(dtype=int)
    running = 0
    rows = []
    for name in HISTOGRAM_ORDER:
        count = int(counts.get(name, 0))
        running += count
        rows.append({'Notes hit': name, 'Songs': count,
                     '% completed': share(count, len(completed)),
                     'Cumulative %': share(running, len(completed))})
    return pd.DataFrame(rows)


def _by_tier(live):
    return sorted(live.groupby('CalcTier'), key=lambda kv: kv[0], reverse=True)


def coverage_table(live):
    rows = []
    for tier, group in _by_tier(live):
        played = int(group['Played'].sum())
        rows.append({'CalcTier': tier, 'Charts': len(group), 'Played': played,
                     'Remaining': len(group) - played, 'Played %': share(played, len(group))})
    return pd.DataFrame(rows, columns=['CalcTier', 'Charts', 'Played', 'Remaining', 'Played %'])


def mix_table(live, column, values, labeler=str):
    def counts(tier, scored):
        return {'CalcTier': tier, 'Played': len(scored),
                **{labeler(value): int((scored[column] == value).sum()) for value in values}}

    rows = [counts(tier, group[group['Played']]) for tier, group in _by_tier(live)]
    return pd.DataFrame(rows + [counts('All', live[live['Played']])])


def summary_tables(j, live, game):
    return {
        'coverage': coverage_table(live),
        'stars': star_table(j.completed, j.counts['songs'], game),
        'star_mix': mix_table(live, 'Stars', game.star_values, game.star_label),
        'histogram': notes_hit_table(j.completed),
        'accuracy_mix': mix_table(live, 'Accuracy', ACCURACY_ORDER),
    }
