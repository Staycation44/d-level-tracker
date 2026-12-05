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
YARG: every chart's best play counts regardless of engine preset (Summary caption names the profile's main preset)

ALL FCs
An all-FC record (every counted result 100%/FC) has no ceiling, its D level is a floor:
Set by the hardest FC D score (d_model.fit), or the last D level the fit placed if that's higher, so a completely FCed library can't drop d-level

BELOW EXPERT
Step up (pre-Expert): the next EMHX level is signalled once D Level minus margin of error clears official.STEP_UP

Threshold: the median D of the current level's official charts (98%)
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.progress import d_model, join, official, session
from d_level.levels import LEVELS, level_above

MOVED_ROWS = None                                   # Session: plays listed under "moved" (uncapped)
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

# a level's charts per plays()
def chart_rows(live):
    n = len(live)

    def column(name, default):
        return live[name].tolist() if name in live else [default] * n

    return [row for row in zip(
        column('song_path', None), column('D', None), column('note_count', None), column('key', ''),
        column('key_alt', ''), column('title', ''), column('artist', ''), column('charter', ''),
        column('copy_keys', ()))
        if not (row[1] is None or pd.isna(row[1]) or row[1] <= 0)]


# every level's chart_rows for later dfs
def chart_rows_all(lives):
    return {lvl: chart_rows(live) for lvl, live in lives.items() if live is not None and not live.empty}


# plays used for D Level
def plays(live, score_file, level, left_out=None):
    by_key = join.scope_scores(score_file, level)
    rows, seen = [], set()
    for path, d, notes, k, alt, title, artist, charter, copies in (live if isinstance(live, list)
                                                                    else chart_rows(live)):
        entry, key = join.pick(by_key, k, alt, copies)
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
        rows.append({'song_path': path, 'title': title, 'artist': artist, 'charter': charter,
                     'key': key, 'D': d_model.effective_d(d, speed), 'chart_D': float(d),
                     'speed': float(speed) if speed is not None and not pd.isna(speed) else np.nan,
                     'notes': float(notes) if notes is not None and not pd.isna(notes) else np.nan,
                     'pct': int(entry['pct']), 'fc': fc,
                     'exact': float(exact) if exact is not None and not pd.isna(exact) else np.nan,
                     'result': play_text(entry['pct'], fc, speed), 'level': level})
    return pd.DataFrame(rows, columns=PLAY_COLUMNS).set_index('song_path')

# all EMHX level plays, for uniform fit
def plays_all(lives, score_file, left_out=None):
    frames = []
    for lvl in LEVELS:
        live = lives.get(lvl)
        if live is None or (not live if isinstance(live, list) else live.empty):
            continue
        mine = {} if left_out is not None else None
        t = plays(live, score_file, lvl, mine)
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
    for t, lvl in (each(pairs, "D level history") if each else pairs):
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
    n: int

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


MOVED_COLUMNS = ['Moved D level', 'Level', 'Title', 'Artist', 'Charter', 'D', 'Expected', 'Before', 'After']

# plays that impacted D level between 2 snapshots (largest first)
# a play is listed if it counted at either D level
def moved(before, after, limit=MOVED_ROWS, left_out=None):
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
        rows.append({'Moved D level': now - d_model.value(reverted),
                     'Level': str(a.get('level', '')).title() or None,
                     'Title': a['title'], 'Artist': a['artist'],
                     'Charter': a['charter'], 'D': a['chart_D'],
                     'Expected': d_model.expected_text(d_model.expected(a['D'], now, a['notes'])),
                     'Before': b['result'] if b is not None else (left_out or {}).get(path, 'unplayed'),
                     'After': a['result']})
    df = pd.DataFrame(rows, columns=MOVED_COLUMNS)
    if not df.empty:
        df = df.sort_values('Moved D level', ascending=False, key=lambda s: s.abs())
    return df.head(limit) if limit else df, len(df)


# -------------
# Report data
# -------------

# next-level charts whose Expected at D level v is READY_AT%+
def _covers(live, v):
    if live is None or live.empty or math.isnan(v):
        return 0
    notes = live['note_count'] if 'note_count' in live else pd.Series(np.nan, index=live.index)
    covers = 0
    for d, n in zip(live['D'], notes):
        if d is None or pd.isna(d) or d <= 0:
            continue
        e = d_model.expected(d, v, None if pd.isna(n) else n)
        covers += e is not None and (e.fc or e.pct >= READY_AT)
    return covers

# D level minus MARGIN - what Step up compares with the threshold
def _basis(fitted):
    v, se = fitted['value'], fitted['se']
    return v * math.exp(-MARGIN * se) if not (math.isnan(v) or math.isnan(se)) else float('nan')

# pre-expert signal to move up EMHX levels, none at expert
# previous: the fit at the previous snapshot, for Step Up
def step_up(working, fitted, lives, previous=None):
    if working not in official.STEP_UP:
        return None
    nxt = level_above(working)
    threshold = official.STEP_UP[working]
    if fitted['floor']:
        fv = fitted.get('floor_value', float('nan'))
        covers = None if math.isnan(fv) else _covers(lives.get(nxt), fv)
        since = fitted['n'] - previous['n'] if previous is not None and previous['floor'] else None
        return StepUp(nxt, threshold, float('nan'), bool(fitted.get('step')), covers, all_fc=True, floor=fv,
                      fcs=fitted['n'], since=since)
    basis = _basis(fitted)
    before = _basis(previous) if previous is not None and not previous['floor'] else float('nan')
    since = basis - before if not (math.isnan(basis) or math.isnan(before)) else None
    covers = _covers(lives.get(nxt), fitted['value'])
    return StepUp(nxt, threshold, basis, not math.isnan(basis) and basis >= threshold, covers, since=since)

# define working level
def point_levels(files, working):
    levels = session.history(files, list(LEVELS)) if files else []
    if levels and levels[-1] != working:
        levels = [working] * len(levels)
    return levels


TREND_COLUMNS = ['Snapshot', 'Level', 'D level', 'Change', 'Plays counted']

# no change
def _same_plays(a, b):
    if len(a) != len(b) or set(a.index) != set(b.index):
        return False
    cols = ['pct', 'fc', 'exact', 'speed']
    return a[cols].sort_index().fillna(-1).equals(b[cols].sort_index().fillna(-1))

# D level history points (snapshot for CH, day for YARG) -> (label, score file, kind, index in files or None)
def history_points(snaps, files, score_file, days=()):
    points = [(s.taken, f, 'snapshot', i) for i, (s, f) in enumerate(zip(snaps, files))]
    if not files or files[-1] != score_file:
        points.append((None, score_file, 'snapshot', None))
    points += [(when, sf, 'day', None) for when, sf in days]
    last = max((p[0] for p in points if p[0] is not None), default=None)
    points.sort(key=lambda p: (p[0] is None, p[0] or last, p[2] == 'snapshot'))   # a snapshot after a day at a tie
    return [(f"{t:%Y-%m-%d %H:%M}" if t is not None else "this score file", f, k, i) for t, f, k, i in points]

# each play's current contribution to D level
def _contributions(table, now):
    if now['floor'] and len(table) and now['value'] > table['D'].max() * (1 + 1e-9):
        return pd.Series(0.0, index=table.index)
    return d_model.contributions(table)

# spreadsheet d level info
def report_parts(lives, score_file, working, snaps=(), files=(), days=(), each=None):
    points, tables = [], []
    charts = chart_rows_all(lives)                 # the same charts at every point of the history
    for label, sf, kind, at_file in history_points(snaps, files, score_file, days):
        t = plays_all(charts, sf)
        if kind == 'day' and not tables and not len(t):
            continue
        if tables and _same_plays(t, tables[-1]):
            if points[-1][2] == 'day':
                points.pop()
                tables.pop()
            elif kind == 'day':
                continue
        points.append((label, sf, kind, at_file))
        tables.append(t)
    levels = point_levels([p[1] for p in points], working)
    fits = walk(tables, levels or [working] * len(tables), each)
    table, now = tables[-1], fits[-1]
    level_now = now['value']
    rows, last = [], None
    for (taken, _sf, _k, _i), t, f, lvl in zip(points, tables, fits, levels or [None] * len(points)):
        v = f['value']
        rows.append({'Snapshot': taken, 'Level': lvl.title() if lvl and len(t) else None, 'D level': v,
                     'Change': (v - last) if last is not None and not math.isnan(last) else None,
                     'Plays counted': len(t),
                     'Bound': '≥' if at_least(f) and not math.isnan(v) else None})
        last = v
    trend = pd.DataFrame(rows, columns=TREND_COLUMNS + ['Bound'])
    if not trend['Bound'].notna().any():
        trend = trend.drop(columns='Bound')
    snap_at = [i for i, p in enumerate(points[:-1]) if p[2] == 'snapshot']
    previous = fits[snap_at[-1]]['value'] if snap_at else float('nan')
    change = (level_now - previous) if snap_at and not math.isnan(previous) else None

    contrib = _contributions(table, now)
    moved_session = None
    if len(files) >= 2:
        left_out = {}
        before, after = plays_all(charts, files[-2], left_out), plays_all(charts, files[-1])
        moved_rows, n = moved(before, after, left_out=left_out)
        at = {i: point for point, p in enumerate(points) if (i := p[3]) is not None}   # file index -> history point
        newest, earlier = len(files) - 1, len(files) - 2
        if newest in at and earlier in at and at[newest] == len(points) - 1:
            b_fit, a_fit = fits[at[earlier]], fits[-1]
        else:
            b_fit, a_fit = walk([before, after], [working, working])
        moved_session = DLevelSession(b_fit['value'], a_fit['value'], at_least(a_fit), moved_rows, n)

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
                  step_up=step_up(working, now, lives, fits[snap_at[-1]] if snap_at else None))