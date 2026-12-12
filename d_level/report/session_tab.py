"""
SESSION TAB: what changed between the two newest snapshots, and what moved D Level

the charts played, movement on D Level or dd, then Target progress (the star targets and Step up's row)
"""

import math

import pandas as pd

from d_level.columns import D_LEVEL, MOVED_D_LEVEL
from d_level.progress import targets
from d_level.report.theme import (
    CALCTIER,
    D_FORMAT,
    KPI_FONT,
    NOTE_FONT,
    SESSION_BEST_FONT,
    SESSION_QUIET_FONT,
    SIGNED_COUNT,
    YOUR_D_CHANGE,
    YOUR_D_DECIMALS,
    YOUR_D_FORMATS,
    fit_width,
    paint_canvas,
    put_label,
    put_title,
    write_table,
)

# ----------------
# Target progress
# ----------------

# Step up message
READY_TAG = ': Ready!'


def step_up_label(r):
    return f"{r.name}{READY_TAG}" if r.ready else r.name


def ready_font(rec, _column):
    return SESSION_BEST_FONT if str(rec['Target']).endswith(READY_TAG) else None


# Step up's row measures how close you are to the threshold
STEP_UP_FORMATS = {D_LEVEL: {'Complete': YOUR_D_DECIMALS, 'Of': YOUR_D_DECIMALS,
                               'Remaining': YOUR_D_DECIMALS, 'This session': YOUR_D_CHANGE}}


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


def target_label(r):
    if r.kind == targets.STAR:
        return f"{r.name} on all played charts"
    if r.kind == targets.STEP_UP:
        return step_up_label(r)
    return r.name


# column widths, besides A (Chart) and F (Changes)
SESSION_WIDTHS = {'B': 12, 'C': 11, 'D': 20, 'E': 14, 'G': 14, 'H': 16}
CHART_WIDTH = (30, 90)
CHANGES_WIDTH = (14, 60)

# chart  title/artist/charter combo
def chart_name(title, artist, charter):
    name = " - ".join(str(v) for v in (title, artist) if isinstance(v, str) and v)
    return f"{name} [{charter}]" if isinstance(charter, str) and charter else name

# title/artist/charter column drop
def _with_chart(df):
    out = df.copy()
    out.insert(0, 'Chart', [chart_name(t, a, c) for t, a, c in zip(out['Title'], out['Artist'], out['Charter'])])
    return out.drop(columns=['Title', 'Artist', 'Charter'])

# chart names for column widths
def chart_names(*frames):
    return [chart_name(t, a, c) for df in frames if df is not None and len(df)
            for t, a, c in zip(df['Title'], df['Artist'], df['Charter'])]

# formatting results
def _session_font(row, _column):
    if row['Changes'] == 'No new best':
        return SESSION_QUIET_FONT
    if row['Changes'] == 'New completion' and not row['Targets met']:
        return None
    return SESSION_BEST_FONT

# Target progress: a target that moved this session, or Step up once ready
def _target_font(rec, column):
    moved = rec['This session']
    if moved is not None and moved == moved and moved > 0:
        return SESSION_BEST_FONT
    return ready_font(rec, column)


# goals: {(song path, level title): target names met this session}
def write_session(worksheet, sess, yd=None, results=(), goals=None, suffix='', sections=(), title_tag=None):
    ys = yd.session if yd is not None else None
    moved_rows = ys.rows if ys is not None else None
    paint_canvas(worksheet, {**SESSION_WIDTHS, 'A': fit_width(chart_names(sess.rows, moved_rows), CHART_WIDTH),
                             'F': fit_width(sess.rows['Changes'], CHANGES_WIDTH)}, 11)
    put_title(worksheet, f'Session{suffix}', title_tag)
    if sess.note:
        put_label(worksheet, 2, 1, sess.note, NOTE_FONT)
        return
    put_label(worksheet, 2, 1, "What changed in the most recent snapshot", NOTE_FONT)
    row = 4

    # the charts that changed
    if len(sess.rows):
        rows = sess.rows.rename(columns={'Tier': CALCTIER})
        goals = goals or {}
        rows['Targets met'] = [goals.get((path, level), '') for path, level in zip(rows['SongPath'], rows['Level'])]
        rows = rows.assign(_goal=rows['Targets met'].eq('')).sort_values('_goal', kind='stable').drop(columns='_goal')
        rows = _with_chart(rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Changes', CALCTIER, 'Targets met']]
        g = write_table(worksheet, rows, row, 1, 'Charts played', formats={'D': D_FORMAT},
                        align={'Chart': 'left'}, default_align='center', font=_session_font)
        row = g['bottom'] + 3
    else:
        put_label(worksheet, row, 1, 'Nothing changed at any level', NOTE_FONT)
        row += 3

    # D Level + the plays that moved it
    if ys is not None and not math.isnan(ys.after):
        before, after = ys.before, ys.after
        at_least = "≥ " if ys.floor else ""          # an all-FC record, D level is a floor
        text = (f"{D_LEVEL} {at_least}{after:.3f}" if math.isnan(before) else
                f"{D_LEVEL} {before:.3f} -> {at_least}{after:.3f}  ({after - before:+.3f})")
        put_label(worksheet, row, 1, text, KPI_FONT)
        if ys.rows.empty:
            put_label(worksheet, row + 1, 1, 'No results changed this session', NOTE_FONT)
            row += 4
        else:
            moved = _with_chart(ys.rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Expected', MOVED_D_LEVEL]]
            g = write_table(worksheet, moved, row + 2, 1, f'Plays that moved {D_LEVEL}', formats=YOUR_D_FORMATS,
                            align={'Chart': 'left'}, default_align='center')
            row = g['bottom'] + 3

    # dd + plays that moved it
    for section in sections:
        row = section(worksheet, row)

    # then the targets
    results = [r for r in results if r.in_summary]
    if results:
        table = pd.DataFrame([{'Target': target_label(r), **target_values(r), 'This session': r.since_last}
                              for r in results])[['Target', 'Complete', 'Of', 'Remaining', 'This session']]
        g = write_table(worksheet, table, row, 1, 'Target progress',
                        formats={'This session': SIGNED_COUNT}, default_align='center', font=_target_font)
        format_target_rows(worksheet, g, table, results)