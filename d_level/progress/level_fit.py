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

Threshold: the median D of the current level's official charts (98%)
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.columns import D_LEVEL, MOVED_D_LEVEL
from d_level.progress import d_model, join, official, session
from d_level.levels import LEVELS, level_above

READY_AT = official.READY_AT                        # Step up counts next-level charts whose Expected % is 95+
MARGIN = 0.5                                        # std errors taken off D level before it's compared with STEP_UP

FLOOR_MIN_PLAYS = 10                                # an all-FC record shows a D level (Expert) or fires Step Up @ 10 plays

# the plays table's columns
PLAY_COLUMNS = ['song_path', 'title', 'artist', 'charter', 'key', 'D', 'chart_D', 'speed', 'notes', 'pct', 'fc',
                'exact', 'result', 'level']


# -----------
# Plays data
# -----------

# why a stored result isn't in the fit (<100% speed)
def left_out_text(entry):
    speed = entry.get('speed')
    result = d_model.result_text(entry['pct'], bool(entry.get('fc')))
    if speed is not None and not pd.isna(speed) and not join.is_full_speed(entry):
        return f"{result} @{int(speed)}%"
    return None

# a counted result as text, with its speed when above 100%
def play_text(pct, fc, speed=None):
    result = d_model.result_text(pct, fc)
    if speed is not None and not pd.isna(speed) and speed > join.FULL_SPEED:
        return f"{result} @{int(speed)}%"
    return result

def _has_d(chart):
    d = chart['D']
    return not (d is None or pd.isna(d) or d <= 0)

# every level's charts with a D
def charts_with_d(joins):
    return {lvl: [c for c in j.charts if _has_d(c)] for lvl, j in joins.items()}


# plays used for D Level
def plays(charts, score_file, level, left_out=None):
    by_key = join.scope_scores(score_file, level)
    rows, seen = [], set()
    for c in charts:
        entry, key = join.result(by_key, c)
        path, d, notes = c['song_path'], c['D'], c['notes']
        if entry is None or entry.get('pct') is None or key in seen:
            continue
        why = left_out_text(entry)
        if why is not None:
            if left_out is not None:
                left_out.setdefault(path, why)
            continue
        seen.add(key)
        fc = bool(entry.get('fc'))
        exact = entry.get('pct_exact')
        speed = entry.get('speed')
        rows.append({'song_path': path, 'title': c['title'], 'artist': c['artist'], 'charter': c['charter'],
                     'key': key, 'D': d_model.effective_d(d, speed), 'chart_D': float(d),
                     'speed': float(speed) if speed is not None and not pd.isna(speed) else np.nan,
                     'notes': float(notes) if notes is not None and not pd.isna(notes) else np.nan,
                     'pct': int(entry['pct']), 'fc': fc,
                     'exact': float(exact) if exact is not None and not pd.isna(exact) else np.nan,
                     'result': play_text(entry['pct'], fc, speed), 'level': level})
    return pd.DataFrame(rows, columns=PLAY_COLUMNS).set_index('song_path')

# all EMHX level plays, for uniform fit
def plays_all(charts, score_file, left_out=None):
    frames = []
    for lvl in LEVELS:
        if not charts.get(lvl):
            continue
        mine = {} if left_out is not None else None
        t = plays(charts[lvl], score_file, lvl, mine)
        if mine:
            left_out.update({f"{lvl}|{path}": why for path, why in mine.items()})
        if len(t):
            t = t.reset_index()
            t.index = t['level'] + '|' + t['song_path']
            frames.append(t)
    if not frames:
        return pd.DataFrame(columns=PLAY_COLUMNS)
    return pd.concat(frames)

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

# define working level
def point_levels(files, working):
    levels = session.history(files, list(LEVELS)) if files else []
    if levels and levels[-1] != working:
        levels = [working] * len(levels)
    return levels


TREND_COLUMNS = ['Snapshot', 'Level', D_LEVEL, 'Change', 'Plays counted']

# no change
def _same_plays(a, b):
    if len(a) != len(b) or set(a.index) != set(b.index):
        return False
    cols = ['pct', 'fc', 'exact', 'speed']
    return a[cols].sort_index().fillna(-1).equals(b[cols].sort_index().fillna(-1))

SESSION, CURRENT, DAY = 'session', 'current', 'day'

# D level history points
def history_points(history, score_file):
    points = [(when, sf, SESSION) for when, sf in history.sessions]
    if not points or points[-1][1] != score_file:
        points.append((None, score_file, CURRENT))
    points += [(when, sf, DAY) for when, sf in history.days]
    last = max((p[0] for p in points if p[0] is not None), default=None)
    points.sort(key=lambda p: (p[0] is None, p[0] or last, p[2] != DAY))   # a snapshot after a day at a tie
    return points

# each play's current contribution to D level
def _contributions(table, now):
    if now['floor'] and len(table) and now['value'] > table['D'].max() * (1 + 1e-9):
        return pd.Series(0.0, index=table.index)
    return d_model.contributions(table)

# spreadsheet d level info
def report_parts(joins, score_file, working, history, each=None):
    points, tables = [], []
    charts = charts_with_d(joins)
    for when, sf, kind in history_points(history, score_file):
        t = plays_all(charts, sf)
        if kind == DAY and not tables and not len(t):
            continue
        if tables and _same_plays(t, tables[-1]):
            if points[-1][2] == DAY:
                points.pop()
                tables.pop()
            elif kind == DAY:
                continue
        points.append((when, sf, kind))
        tables.append(t)
    levels = point_levels([p[1] for p in points], working)
    fits = walk(tables, levels or [working] * len(tables), each)
    table, now = tables[-1], fits[-1]
    level_now = now['value']
    rows, last = [], None
    for (taken, _sf, _k), t, f, lvl in zip(points, tables, fits, levels or [None] * len(points)):
        v = f['value']
        rows.append({'Snapshot': taken, 'Level': lvl.title() if lvl and len(t) else None, D_LEVEL: v,
                     'Change': (v - last) if last is not None and not math.isnan(last) else None,
                     'Plays counted': len(t),
                     'Bound': '≥' if at_least(f) and not math.isnan(v) else None})
        last = v
    trend = pd.DataFrame(rows, columns=TREND_COLUMNS + ['Bound'])
    if not trend['Bound'].notna().any():
        trend = trend.drop(columns='Bound')
    # prior snapshot fit: D Level and Step up delta
    before_now = [f for p, f in zip(points[:-1], fits[:-1]) if p[2] != DAY]
    previous = before_now[-1] if before_now else None
    change = level_now - previous['value'] if previous and not math.isnan(previous['value']) else None

    contrib = _contributions(table, now)
    moved_session = None
    sessions = [(t, f) for p, t, f in zip(points, tables, fits) if p[2] == SESSION]   # never left out above
    if len(sessions) >= 2:
        left_out = {}
        before = plays_all(charts, history.sessions[-2][1], left_out)
        (_, b_fit), (after, a_fit) = sessions[-2:]
        moved_session = DLevelSession(b_fit['value'], a_fit['value'], at_least(a_fit),
                                      moved(before, after, left_out=left_out))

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
                  step_up=step_up(working, now, charts, previous))


# the line a list shows when there's no D Level to place it
def no_level_line(yd):
    if yd.floor:
        return "No D Level: everything is an FC!" + (
            "" if (yd.table is not None and len(yd.table) >= FLOOR_MIN_PLAYS)
            else f" (it needs {FLOOR_MIN_PLAYS}+ plays)")
    return "No D Level yet: play a few more songs (at 100% speed or faster)"