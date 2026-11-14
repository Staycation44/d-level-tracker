"""
SESSION TAB: what changed between the two newest snapshots, and what moved D level

the charts played, the D level and the plays that moved it, then Target progress
(the session's counts at a glance are worked out for the console's "This session: ..." line only)
"""

import math

import pandas as pd

from d_level.report.summary_tab import (format_target_rows, ready_font, step_up_note, target_label,
                                        target_values)
from d_level.report.theme import (CALCTIER, D_FORMAT, KPI_FONT, NOTE_FONT, PAGE_TITLE_FONT, SESSION_BEST_FONT,
                                  SESSION_QUIET_FONT, SIGNED_COUNT, YOUR_D_FORMATS, paint_canvas, put_label,
                                  write_table)

# column widths, besides A (Chart) and F (Changes), each fitted to its longest entry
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

# column width for chart
def chart_width(*frames):
    names = [chart_name(t, a, c) for df in frames if df is not None and len(df)
             for t, a, c in zip(df['Title'], df['Artist'], df['Charter'])]
    longest = max((len(n) for n in names), default=0)
    return max(CHART_WIDTH[0], min(CHART_WIDTH[1], round(longest * 1.1) + 3))

# column width for Changes (column F): its longest entry, as chart_width does for A
def changes_width(rows):
    longest = max((len(str(v)) for v in rows['Changes']), default=0) if rows is not None and len(rows) else 0
    return max(CHANGES_WIDTH[0], min(CHANGES_WIDTH[1], round(longest * 1.1) + 3))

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


def write_session(worksheet, sess, yd=None, results=(), goals=None, suffix=''):
    ys = yd.session if yd is not None else None
    moved_rows = ys.rows if ys is not None else None
    paint_canvas(worksheet, {**SESSION_WIDTHS, 'A': chart_width(sess.rows, moved_rows), 'F': changes_width(sess.rows)},
                 11)
    put_label(worksheet, 1, 1, f'Session{suffix}', PAGE_TITLE_FONT)
    if sess.note:
        put_label(worksheet, 2, 1, sess.note, NOTE_FONT)
        return
    put_label(worksheet, 2, 1, "What changed in the most recent snapshot", NOTE_FONT)
    row = 4

    # the charts that changed
    if len(sess.rows):
        rows = sess.rows.rename(columns={'Tier': CALCTIER})
        goals = goals or {}
        rows['Targets met'] = [goals.get((t, a, c, d), '') for t, a, c, d in
                               zip(rows['Title'], rows['Artist'], rows['Charter'], rows['D'])]
        rows = rows.assign(_goal=rows['Targets met'].eq('')).sort_values('_goal', kind='stable').drop(columns='_goal')
        rows = _with_chart(rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Changes', CALCTIER, 'Targets met']]
        g = write_table(worksheet, rows, row, 1, 'Charts played', (), formats={'D': D_FORMAT},
                        align={'Chart': 'left'}, default_align='center', font=_session_font)
        row = g['bottom'] + 3
    else:
        put_label(worksheet, row, 1, 'Nothing changed at any level', NOTE_FONT)
        row += 3

    # D level + the plays that moved it
    if ys is not None and not math.isnan(ys.after):
        before, after = ys.before, ys.after
        at_least = "≥ " if ys.floor else ""          # an all-FC record, D level is a floor
        text = (f"D level {at_least}{after:.3f}" if math.isnan(before) else
                f"D level {before:.3f} -> {at_least}{after:.3f}  ({after - before:+.3f})")
        put_label(worksheet, row, 1, text, KPI_FONT)
        if ys.rows.empty:
            put_label(worksheet, row + 1, 1, 'No full-speed result changed this session', NOTE_FONT)
            row += 4
        else:
            title = ('Plays that moved D level' if ys.n <= len(ys.rows)
                     else f"Plays that moved D level most ({len(ys.rows)} of {ys.n})")
            moved = _with_chart(ys.rows)[['Chart', 'Level', 'D', 'Before', 'After', 'Expected', 'Moved D level']]
            g = write_table(worksheet, moved, row + 2, 1, title, (), formats=YOUR_D_FORMATS,
                            align={'Chart': 'left'}, default_align='center')
            row = g['bottom'] + 3

    # then the targets
    results = [r for r in results if r.in_summary]
    if results:
        table = pd.DataFrame([{'Target': target_label(r), **target_values(r), 'This session': r.since_last}
                              for r in results])[['Target', 'Complete', 'Of', 'Remaining', 'This session']]
        g = write_table(worksheet, table, row, 1, 'Target progress', (), note=step_up_note(results),
                        formats={'This session': SIGNED_COUNT}, default_align='center', font=_target_font)
        format_target_rows(worksheet, g, table, results)