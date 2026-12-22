"""
LEVEL FIT: D Level fit, from your plays
- the plays included
- D Level history
- Session tab "what moved D Level"
- Spreadsheet info about D Level

D Level is fitted to every chart played (same fit across EMHX levels), based on chart D score
Low D plays drop out as level rises

CH/YARG: plays less than 1.00x speed don't count
CH/YARG: plays above 1.00x speed count as a harder chart, D x speed ** 0.8 (capped at 1000%)
YARG: every chart's best play counts regardless of engine preset

ALL FCs
An all-FC record has no ceiling D level is a floor, shown as ≥X (only shows after 10 FCs as whole record)
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.columns import D_LEVEL, MOVED_D_LEVEL
from d_level.progress import d_model, plays
from d_level.levels import LEVELS

# FC RECORD
FLOOR_MIN_PLAYS = 10

# D level history, ordered + all-FC record rules
def walk(tables, each=None):
    out, last_placed = [], None
    for t in (each(tables, "D Level history") if each else tables):
        f = d_model.fit(t)
        if f['floor']:
            if last_placed is not None and last_placed > f['value']:
                f = {**f, 'value': last_placed}
            if f['n'] < FLOOR_MIN_PLAYS:
                f = {**f, 'value': float('nan')}
            else:
                last_placed = f['value']
        elif not math.isnan(f['value']):
            last_placed = f['value']
        out.append(f)
    return out

# a fit shown with "≥": an all-FC floor or a lower bound at d_model.MIN_COUNTED
def at_least(f):
    return bool(f['floor'] or f.get('bound'))

# D level for session tab
@dataclasses.dataclass(frozen=True)
class DLevelSession:
    before: float
    after: float
    floor: bool                 # "≥": all-FC floor or lower bound
    rows: pd.DataFrame          # plays that moved level, largest effect first

# everything the spreadsheet can show about D level
@dataclasses.dataclass(frozen=True)
class DLevel:
    value: float
    floor: bool                 # "≥": all-FC floor or lower bound
    change: float               # level delta since previous snapshot
    table: pd.DataFrame         # the plays level is fitted to (plays_all)
    by_level: dict              # each played chart's current contribution to D level
    trend: pd.DataFrame         # level history, oldest first
    session: DLevelSession      # None for <2 snapshots


MOVED_COLUMNS = [MOVED_D_LEVEL, 'Level', 'Title', 'Artist', 'Charter', 'D', 'Expected', 'Before', 'After']

# plays that impacted D level between 2 snapshots (largest first)
# a play is listed if it counted at either D level
def moved(before, after, left_out=None):
    now, then = d_model.value(after), d_model.value(before)
    ln_d = np.log(after['D'].to_numpy(dtype=float)) if len(after) else np.zeros(0)

    def counted(level):
        if not len(after) or not level > 0:            # no level (NaN)
            return np.ones(len(after))
        return d_model.weights(ln_d, math.log(level))

    weight = np.maximum(counted(now), counted(then))
    rows = []
    for (path, a), w in zip(after.iterrows(), weight):
        b = before.loc[path] if path in before.index else None
        if b is not None and b['result'] == a['result']:
            continue
        if w <= 0:
            continue    # too far below D level
        reverted = after.drop(path)
        if b is not None:
            reverted = pd.concat([reverted, before.loc[[path]]])
        rows.append({MOVED_D_LEVEL: now - d_model.value(reverted),
                     'Level': str(a.get('level', '')).title() or None,
                     'Title': a['title'], 'Artist': a['artist'],
                     'Charter': a['charter'], 'D': a['chart_D'],
                     'Expected': d_model.expected_text(d_model.expected(a['D'], now, a['notes'])),
                     'Before': b['result'] if b is not None else (left_out or {}).get(path, 'unplayed'),
                     'After': a['result']})
    df = pd.DataFrame(rows, columns=MOVED_COLUMNS)
    if not df.empty:
        df = df.sort_values(MOVED_D_LEVEL, ascending=False, key=lambda s: s.abs())
    return df


# -------------
# Report data
# -------------

TREND_COLUMNS = ['Snapshot', 'Level', D_LEVEL, 'Change', 'Plays counted']

# each play's current contribution to D level
def _contributions(table, now):
    if now['floor'] and len(table) and now['value'] > table['D'].max() * (1 + 1e-9):
        return pd.Series(0.0, index=table.index)
    return d_model.contributions(table)

# spreadsheet d level info
def report_parts(points, levels, left_out, each=None):
    tables = [p.table for p in points]
    fits = walk(tables, each)
    table, now = tables[-1], fits[-1]
    level_now = now['value']
    rows, last = [], None
    for point, t, f, lvl in zip(points, tables, fits, levels):
        v = f['value']
        rows.append({'Snapshot': point.taken, 'Level': lvl.title() if len(t) else None, D_LEVEL: v,
                     'Change': (v - last) if last is not None and not math.isnan(last) else None,
                     'Plays counted': len(t),
                     'Bound': '≥' if at_least(f) and not math.isnan(v) else None})
        last = v
    trend = pd.DataFrame(rows, columns=TREND_COLUMNS + ['Bound'])
    if not trend['Bound'].notna().any():
        trend = trend.drop(columns='Bound')
    before_now = [f for p, f in zip(points[:-1], fits[:-1]) if p.kind != plays.DAY]
    previous = before_now[-1] if before_now else None
    change = level_now - previous['value'] if previous and not math.isnan(previous['value']) else None

    contrib = _contributions(table, now)
    moved_session = None
    if pair := plays.last_sessions(points):
        b, a = pair
        moved_session = DLevelSession(fits[b]['value'], fits[a]['value'], at_least(fits[a]),
                                      moved(tables[b], tables[a], left_out=left_out))

    by_level = {}
    for lvl in LEVELS:
        part = table[table['level'] == lvl] if len(table) else table
        per_chart = pd.DataFrame({'contribution': contrib.reindex(part.index)}, index=part.index)
        per_chart.index = part['song_path'] if len(part) else per_chart.index
        per_key = per_chart.set_axis(part['key'] if len(part) else per_chart.index) \
            .loc[lambda df: ~df.index.duplicated()]
        by_level[lvl] = {'per_chart': per_chart, 'per_key': per_key}
    return DLevel(value=level_now, floor=at_least(now),
                  change=None if change is None or pd.isna(change) else float(change),
                  table=table, by_level=by_level, trend=trend, session=moved_session)


# the line a list shows when there's no D Level to place it
def no_level_line(yd):
    if yd.floor:
        return "No D Level: everything is an FC!" + (
            "" if (yd.table is not None and len(yd.table) >= FLOOR_MIN_PLAYS)
            else f" (it needs {FLOOR_MIN_PLAYS}+ plays)")
    return "No D Level yet: play a few more songs (at 100% speed or faster)"