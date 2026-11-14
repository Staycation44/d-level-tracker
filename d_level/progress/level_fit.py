"""
LEVEL FIT: D Level fit, from your plays:
- the plays included
- D Level history
- Session tab "what moved D Level" and Step up details
- Spreadsheet info about D Level

D Level is fitted to every chart played (same fit across EMHX levels), based on chart D score
Low D plays drop out as level rises

CH/YARG: plays less than 1.00x speed don't count
YARG: only plays on the profile's main engine preset count (report_parts' preset).

ALL FCs
An all-FC record (every counted result 100%/FC) has no ceiling, its D level is a floor:
Set by the hardest FC D score (d_model.fit), or the last D level the fit placed if that's higher, so a completely FCed library can't drop d-level

BELOW EXPERT
Step up (pre-Expert): the next EMHX level is signalled once D level minus std error clears official.STEP_UP (or 10 FCs in an all-FC record below X)

Threshold: the D level at which D level expects 95%+ on a third of the next level's official charts
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.progress import d_model, join, official, session
from d_level.levels import LEVELS, level_above
from d_level.yarg import scores_yarg

MOVED_ROWS = 15                                     # Session: plays listed under "moved"
READY_AT = official.READY_AT                        # Step up counts next-level charts whose Expected % is 95+

FLOOR_MIN_PLAYS = 10                                # an all-FC record shows a D level (Expert) or fires Step Up @ 10 plays


# -----------
# Plays data
# -----------

# why a stored result isn't in the fit (<100% speed, engine preset other than main)
def left_out_text(entry, preset=None):
    speed = entry.get('speed')
    result = d_model.result_text(entry['pct'], bool(entry.get('fc')))
    if speed is not None and not pd.isna(speed) and not join.is_full_speed(entry):
        return f"{result} @{int(speed)}%"
    if preset and entry.get('preset') and entry['preset'] != preset:
        return f"{result}, {scores_yarg.preset_name(entry['preset'])} preset"
    return None

# a level's charts as plays() reads them: (path, D, notes, key, key_alt, title, artist, charter) for every chart
# with a D. Worked out once per report (chart_rows_all), since the history reads the same charts at every point
def chart_rows(live):
    n = len(live)

    def column(name, default):
        return live[name].tolist() if name in live else [default] * n

    return [row for row in zip(
        column('song_path', None), column('D', None), column('note_count', None), column('key', ''),
        column('key_alt', ''), column('title', ''), column('artist', ''), column('charter', ''))
        if not (row[1] is None or pd.isna(row[1]) or row[1] <= 0)]


# every level's chart_rows, to pass to plays_all in place of the level frames
def chart_rows_all(lives):
    return {lvl: chart_rows(live) for lvl, live in lives.items() if live is not None and not live.empty}


# plays used for D Level - one per chart from the score file (df with metadata, scoring data, D data)
# duplicate charts only counted once. live: a level's frame, or its chart_rows
def plays(live, score_file, level, preset=None, left_out=None):
    by_key = join.scope_scores(score_file, level)
    rows, seen = [], set()
    for path, d, notes, k, alt, title, artist, charter in (live if isinstance(live, list) else chart_rows(live)):
        entry, key = join.pick(by_key, k, alt)
        if entry is None or entry.get('pct') is None or key in seen:
            continue
        why = left_out_text(entry, preset)
        if why is not None:
            if left_out is not None:
                left_out.setdefault(path, why)
            continue
        seen.add(key)
        fc = bool(entry.get('fc'))
        exact = entry.get('pct_exact')
        rows.append({'song_path': path, 'title': title, 'artist': artist, 'charter': charter,
                     'key': key, 'D': float(d), 'notes': float(notes) if notes is not None and not pd.isna(notes)
                     else np.nan, 'pct': int(entry['pct']), 'fc': fc,
                     'exact': float(exact) if exact is not None and not pd.isna(exact) else np.nan,
                     'result': d_model.result_text(entry['pct'], fc), 'level': level})
    cols = ['song_path', 'title', 'artist', 'charter', 'key', 'D', 'notes', 'pct', 'fc', 'exact', 'result', 'level']
    return pd.DataFrame(rows, columns=cols).set_index('song_path')

# all EMHX level plays, for uniform fit. lives: {level: frame}, or chart_rows_all of it
def plays_all(lives, score_file, preset=None, left_out=None):
    frames = []
    for lvl in LEVELS:
        live = lives.get(lvl)
        if live is None or (not live if isinstance(live, list) else live.empty):
            continue
        mine = {} if left_out is not None else None
        t = plays(live, score_file, lvl, preset, mine)
        if mine:
            left_out.update({f"{lvl}|{path}": why for path, why in mine.items()})
        if len(t):
            t = t.reset_index()
            t.index = t['level'] + '|' + t['song_path']
            frames.append(t)
    if not frames:
        cols = ['song_path', 'title', 'artist', 'charter', 'key', 'D', 'notes', 'pct', 'fc', 'exact', 'result',
                'level']
        return pd.DataFrame(columns=cols)
    return pd.concat(frames)

# D level history, ordered + all-FC record rules
def walk(tables, levels=None):
    out, last_placed = [], None
    for t, lvl in zip(tables, levels or ['expert'] * len(tables)):
        f = d_model.fit(t)
        if f['floor']:
            if last_placed is not None and last_placed > f['value']:
                f = {**f, 'value': last_placed}
            if f['n'] < FLOOR_MIN_PLAYS:
                f = {**f, 'value': float('nan')}
            elif lvl != 'expert':
                # no D level shown below Expert, but the floor is kept for Step up's counts and playlist
                f = {**f, 'floor_value': f['value'], 'value': float('nan'), 'step': True}
        elif not math.isnan(f['value']):
            last_placed = f['value']
        out.append(f)
    return out

# pre-expert data
@dataclasses.dataclass(frozen=True)
class StepUp:
    level: str                  # the next level
    threshold: float            # The D level that signals step to next level
    basis: float                # D level minus std error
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
    floor: bool                 # all-FC floor
    rows: pd.DataFrame          # plays that moved level, largest effect first
    n: int

# everything the spreadsheet can show about D level
@dataclasses.dataclass(frozen=True)
class DLevel:
    value: float
    floor: bool                 # all-FC floor
    change: float               # level delta since previous snapshot
    previous: float             # D level at previous snapshot
    table: pd.DataFrame         # the plays level is fitted to (plays_all)
    by_level: dict              # each played chart's next step and level impact
    trend: pd.DataFrame         # level history, oldest first
    session: DLevelSession      # None for <2 snapshots
    step_up: StepUp             # None at Expert
    se: float = float('nan')    # the std error of ln(D level) / margin of error
    converged: bool = True      # False: the fit was still moving when it stopped (d_model.ROUNDS), so the value is
                                # the last one reached


MOVED_COLUMNS = ['Moved D level', 'Level', 'Title', 'Artist', 'Charter', 'D', 'Expected', 'Before', 'After']

# plays that impacted D level between 2 plays (largest first)
def moved(before, after, limit=MOVED_ROWS, left_out=None):
    now = d_model.value(after)
    weight = (d_model.weights(np.log(after['D'].to_numpy(dtype=float)), math.log(now)) if len(after) and now > 0
              else np.ones(len(after)))
    rows = []
    for (path, a), w in zip(after.iterrows(), weight):
        b = before.loc[path] if path in before.index else None
        if b is not None and b['result'] == a['result']:
            continue
        if w <= 0:
            continue    # too far below D level to count
        reverted = after.drop(path)
        if b is not None:
            reverted = pd.concat([reverted, before.loc[[path]]])
        rows.append({'Moved D level': now - d_model.value(reverted),
                     'Level': str(a.get('level', '')).title() or None,
                     'Title': a['title'], 'Artist': a['artist'],
                     'Charter': a['charter'], 'D': a['D'],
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

# D level minus its std error: what Step up compares with the threshold (NaN without a fitted level and margin)
def _basis(fitted):
    v, se = fitted['value'], fitted['se']
    return v * math.exp(-se) if not (math.isnan(v) or math.isnan(se)) else float('nan')

# pre-expert signal to move up EMHX levls, none at expert, or 10 fcs on all fc at EMH
# previous: the fit at the previous snapshot, for Step up's "This session"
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
    cols = ['pct', 'fc', 'exact']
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

# spreadsheet d level info
def report_parts(lives, score_file, working, snaps=(), files=(), preset=None, days=()):
    points, tables = [], []
    charts = chart_rows_all(lives)                 # the same charts at every point of the history
    for label, sf, kind, at_file in history_points(snaps, files, score_file, days):
        t = plays_all(charts, sf, preset)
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
    fits = walk(tables, levels or [working] * len(tables))
    table, now = tables[-1], fits[-1]
    level_now = now['value']
    rows, last = [], None
    for (taken, _sf, _k, _i), t, f, lvl in zip(points, tables, fits, levels or [None] * len(points)):
        v = f['value']
        rows.append({'Snapshot': taken, 'Level': lvl.title() if lvl and len(t) else None, 'D level': v,
                     'Change': (v - last) if last is not None and not math.isnan(last) else None,
                     'Plays counted': len(t),
                     'Bound': '≥' if f['floor'] and not math.isnan(v) else None})
        last = v
    trend = pd.DataFrame(rows, columns=TREND_COLUMNS + ['Bound'])
    if not trend['Bound'].notna().any():
        trend = trend.drop(columns='Bound')
    snap_at = [i for i, p in enumerate(points[:-1]) if p[2] == 'snapshot']
    previous = fits[snap_at[-1]]['value'] if snap_at else float('nan')
    change = (level_now - previous) if snap_at and not math.isnan(previous) else None

    adds = d_model.adds_if_improved(table)
    session = None
    if len(files) >= 2:
        left_out = {}
        before, after = plays_all(charts, files[-2], preset, left_out), plays_all(charts, files[-1], preset)
        moved_rows, n = moved(before, after, left_out=left_out)
        at = {i: point for point, p in enumerate(points) if (i := p[3]) is not None}   # file index -> history point
        newest, earlier = len(files) - 1, len(files) - 2
        if newest in at and earlier in at and at[newest] == len(points) - 1:
            b_fit, a_fit = fits[at[earlier]], fits[-1]
        else:
            b_fit, a_fit = walk([before, after], [working, working])
        session = DLevelSession(b_fit['value'], a_fit['value'], a_fit['floor'], moved_rows, n)

    by_level = {}
    for lvl in LEVELS:
        part = table[table['level'] == lvl] if len(table) else table
        per_chart = pd.DataFrame({'adds': adds.reindex(part.index),
                                  'next_step': [d_model.next_step_text(p, f) for p, f in zip(part['pct'], part['fc'])]},
                                 index=part.index)
        per_chart.index = part['song_path'] if len(part) else per_chart.index
        per_key = per_chart.set_axis(part['key'] if len(part) else per_chart.index) \
            .loc[lambda df: ~df.index.duplicated()]
        by_level[lvl] = {'per_chart': per_chart, 'per_key': per_key}
    return DLevel(value=level_now, floor=now['floor'],
                  change=None if change is None or pd.isna(change) else float(change), previous=previous,
                  table=table, by_level=by_level, trend=trend, session=session,
                  step_up=step_up(working, now, lives, fits[snap_at[-1]] if snap_at else None),
                  se=now['se'], converged=bool(now.get('converged', True)))