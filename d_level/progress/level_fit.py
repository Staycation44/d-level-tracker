"""
LEVEL FIT: D Level fit, from your plays
- the plays included
- D Level history
- Session tab "what moved D Level" and Step up details
- Spreadsheet info about D Level

D Level is fitted to every chart played (same fit across EMHX levels), based on chart D score
Low D plays drop out as level rises

CH/YARG: plays less than 1.00x speed don't count
CH/YARG: plays above 1.00x speed count as a harder chart, D x speed ** 0.8 (capped at 1000%)
YARG: every chart's best play counts regardless of engine preset

ALL FCs
An all-FC record (every counted result 100%/FC) has no ceiling, its D level is a floor:
Set by the hardest FC D score (d_model.fit), or the last D level the fit placed if that's higher, so a completely FCed library can't drop d-level

BELOW EXPERT
Step up (pre-Expert): the next EMHX level is signaled once D Level minus margin of error clears official.STEP_UP

Threshold: D Level covers the easiest 10% of the next level's official charts (98%)
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.columns import D_LEVEL, MOVED_D_LEVEL
from d_level.progress import d_model, official, plays, session
from d_level.levels import LEVELS, level_above

READY_AT = official.READY_AT                        # Step up counts next-level charts whose Expected % is 95+
MARGIN = 0.5                                        # std errors taken off D level before it's compared with STEP_UP

FLOOR_MIN_PLAYS = 10                                # an all-FC record shows a D level (Expert) or fires Step Up @ 10 plays

# D level history, ordered + all-FC record rules
def walk(tables, levels=None, each=None):
    out, last_placed = [], None
    pairs = list(zip(tables, levels or [LEVELS[-1]] * len(tables)))
    for t, lvl in (each(pairs, "D Level history") if each else pairs):
        f = d_model.fit(t)
        if f['floor']:
            if last_placed is not None and last_placed > f['value']:
                f = {**f, 'value': last_placed}
            if f['n'] < FLOOR_MIN_PLAYS:
                f = {**f, 'value': float('nan')}
            elif lvl != LEVELS[-1]:
                f = {**f, 'floor_value': f['value'], 'value': float('nan'), 'step': True}
        elif not math.isnan(f['value']):
            last_placed = f['value']
        out.append(f)
    return out

# a fit shown with "≥": an all-FC floor or a lower bound at d_model.MIN_COUNTED
def at_least(f):
    return bool(f['floor'] or f.get('bound'))

# pre-expert data
@dataclasses.dataclass(frozen=True)
class StepUp:
    level: str                  # the next level
    threshold: float            # The D level that signals step to next level
    basis: float                # D level minus MARGIN std errors
    ready: bool
    covers: int = None          # next-level charts whose Expected is READY_AT%+ (a lower bound when all_fc)
    all_fc: bool = False        # an all-FC record: fired by FLOOR_MIN_PLAYS FCs, not by the threshold
    floor: float = float('nan') # all_fc: the floor D level (hardest FC D) covers and the playlist are read from
    fcs: int = None             # all_fc: the FCs counted (FLOOR_MIN_PLAYS needed)
    since: float = None         # change since the previous snapshot: basis, or fcs when all_fc (None: nothing to compare)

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
    step_up: StepUp             # None at Expert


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

# next-level charts whose Expected at D level v is READY_AT%+
def _covers(charts, v):
    if not charts or math.isnan(v):
        return 0
    covers = 0
    for c in charts:
        n = c['notes']
        e = d_model.expected(c['D'], v, None if n is None or pd.isna(n) else n)
        covers += e is not None and (e.fc or e.pct >= READY_AT)
    return covers

# D level minus MARGIN - what Step up compares with the threshold
def _basis(fitted):
    v, se = fitted['value'], fitted['se']
    return v * math.exp(-MARGIN * se) if not (math.isnan(v) or math.isnan(se)) else float('nan')

# pre-expert signal to move up EMHX levels, none at expert
def step_up(working, fitted, charts, previous=None):
    if working not in official.STEP_UP:
        return None
    nxt = level_above(working)
    threshold = official.STEP_UP[working]
    if fitted['floor']:
        fv = fitted.get('floor_value', float('nan'))
        covers = None if math.isnan(fv) else _covers(charts.get(nxt), fv)
        since = fitted['n'] - previous['n'] if previous is not None and previous['floor'] else None
        return StepUp(nxt, threshold, float('nan'), bool(fitted.get('step')), covers, all_fc=True, floor=fv,
                      fcs=fitted['n'], since=since)
    basis = _basis(fitted)
    before = _basis(previous) if previous is not None and not previous['floor'] else float('nan')
    since = basis - before if not (math.isnan(basis) or math.isnan(before)) else None
    covers = _covers(charts.get(nxt), fitted['value'])
    return StepUp(nxt, threshold, basis, not math.isnan(basis) and basis >= threshold, covers, since=since)

# history point EMHX
def point_levels(files):
    return session.history(files, list(LEVELS))


TREND_COLUMNS = ['Snapshot', 'Level', D_LEVEL, 'Change', 'Plays counted']

# each play's current contribution to D level
def _contributions(table, now):
    if now['floor'] and len(table) and now['value'] > table['D'].max() * (1 + 1e-9):
        return pd.Series(0.0, index=table.index)
    return d_model.contributions(table)

# spreadsheet d level info
def report_parts(joins, working, points, left_out, each=None):
    tables = [p[3] for p in points]
    levels = point_levels([p[1] for p in points])
    fits = walk(tables, levels[:-1] + [working], each)
    table, now = tables[-1], fits[-1]
    level_now = now['value']
    rows, last = [], None
    for (taken, *_rest), t, f, lvl in zip(points, tables, fits, levels):
        v = f['value']
        rows.append({'Snapshot': taken, 'Level': lvl.title() if len(t) else None, D_LEVEL: v,
                     'Change': (v - last) if last is not None and not math.isnan(last) else None,
                     'Plays counted': len(t),
                     'Bound': '≥' if at_least(f) and not math.isnan(v) else None})
        last = v
    trend = pd.DataFrame(rows, columns=TREND_COLUMNS + ['Bound'])
    if not trend['Bound'].notna().any():
        trend = trend.drop(columns='Bound')
    # prior snapshot fit: D Level and Step up delta
    before_now = [f for p, f in zip(points[:-1], fits[:-1]) if p[2] != plays.DAY]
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
                  table=table, by_level=by_level, trend=trend, session=moved_session,
                  step_up=step_up(working, now, plays.charts_with_d(joins), previous))


# the line a list shows when there's no D Level to place it
def no_level_line(yd):
    if yd.floor:
        return "No D Level: everything is an FC!" + (
            "" if (yd.table is not None and len(yd.table) >= FLOOR_MIN_PLAYS)
            else f" (it needs {FLOOR_MIN_PLAYS}+ plays)")
    return "No D Level yet: play a few more songs (at 100% speed or faster)"