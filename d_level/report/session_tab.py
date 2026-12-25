"""
SESSION TAB: what changed between the two newest snapshots, and what moved D Level

The charts played, movement on D Level or dd, then Target progress
"""

import math

import pandas as pd

from d_level.columns import CALCTIER, D_LEVEL, MOVED_D_LEVEL
from d_level.report.theme import (
    D_FORMAT,
    KPI_FONT,
    NOTE_FONT,
    SESSION_BEST_FONT,
    SESSION_QUIET_FONT,
    SIGNED_COUNT,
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

def target_values(r):
    remaining = r.total - r.met if r.met is not None and r.total is not None else None
    return {'Complete': r.met, 'Of': r.total, 'Remaining': remaining}


def target_label(r):
    return f"{r.name} on all played songs"


# column widths, besides A (Chart) and F (Changes)
SESSION_WIDTHS = {'B': 12, 'C': 11, 'D': 20, 'E': 14, 'G': 14, 'H': 16}
CHART_WIDTH = (30, 90)
CHANGES_WIDTH = (14, 60)

# chart  title/artist/charter combo
def chart_name(title, artist, charter):
    name = " - ".join(str(v) for v in (title, artist) if isinstance(v, str) and v)
    return f"{name} [{charter}]" if isinstance(charter, str) and charter else name

# title/artist/charter column drop
def with_chart(df):
    out = df.copy()
    out.insert(0, 'Chart', [chart_name(t, a, c) for t, a, c in zip(out['Title'], out['Artist'], out['Charter'])])
    return out.drop(columns=['Title', 'Artist', 'Charter'])

# chart names for column widths
def chart_names(df):
    return [chart_name(t, a, c) for t, a, c in zip(df['Title'], df['Artist'], df['Charter'])]

# formatting results
def _session_font(row, _column):
    if row['Changes'] == 'No new best':
        return SESSION_QUIET_FONT
    if row['Changes'] == 'New completion' and not row['Targets Met']:
        return None
    return SESSION_BEST_FONT

# Target progress, newly met this session
def _target_font(rec, _column):
    moved = rec['This Session']
    return SESSION_BEST_FONT if moved is not None and moved == moved and moved > 0 else None


# makes the Chart column fit a section's charts
def widen_charts(worksheet, charts):
    column_a = worksheet.column_dimensions['A']
    column_a.width = max(column_a.width or 0, fit_width(charts, CHART_WIDTH))


# D Level before -> after and the plays that moved it
def d_level_section(yd):
    def write(worksheet, row):
        ys = yd.session
        if ys is None or math.isnan(ys.after):
            return row
        before, after = ys.before, ys.after
        at_least = "≥ " if ys.floor else ""          # an all-FC record, D level is a floor
        text = (f"{D_LEVEL} {at_least}{after:.3f}" if math.isnan(before) else
                f"{D_LEVEL} {before:.3f} -> {at_least}{after:.3f}  ({after - before:+.3f})")
        put_label(worksheet, row, 1, text, KPI_FONT)
        if ys.rows.empty:
            put_label(worksheet, row + 1, 1, 'No results changed this session', NOTE_FONT)
            return row + 4
        moved = with_chart(ys.rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Expected', MOVED_D_LEVEL]]
        widen_charts(worksheet, moved['Chart'])
        g = write_table(worksheet, moved, row + 2, 1, f'Plays That Moved {D_LEVEL}', formats=YOUR_D_FORMATS,
                        align={'Chart': 'left'}, default_align='center')
        return g['bottom'] + 3
    return write


def write_session(worksheet, sess, results=(), goals=None, suffix='', sections=(), title_tag=None):
    paint_canvas(worksheet, {**SESSION_WIDTHS, 'A': fit_width(chart_names(sess.rows), CHART_WIDTH),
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
        rows['Targets Met'] = [goals.get((path, level), '') for path, level in zip(rows['SongPath'], rows['Level'])]
        rows = rows.assign(_goal=rows['Targets Met'].eq('')).sort_values('_goal', kind='stable').drop(columns='_goal')
        rows = with_chart(rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Changes', CALCTIER, 'Targets Met']]
        g = write_table(worksheet, rows, row, 1, 'Charts Played', formats={'D': D_FORMAT},
                        align={'Chart': 'left'}, default_align='center', font=_session_font)
        row = g['bottom'] + 3
    else:
        put_label(worksheet, row, 1, 'Nothing changed at any level', NOTE_FONT)
        row += 3

    # what moved D Level and dd
    for section in sections:
        row = section(worksheet, row)

    # then the targets
    if results:
        table = pd.DataFrame([{'Target': target_label(r), **target_values(r), 'This Session': r.since_last}
                              for r in results])[['Target', 'Complete', 'Of', 'Remaining', 'This Session']]
        write_table(worksheet, table, row, 1, 'Target Progress',
                    formats={'This Session': SIGNED_COUNT}, default_align='center', font=_target_font)